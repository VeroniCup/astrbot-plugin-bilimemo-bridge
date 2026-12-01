"""BiliMemo Bridge for AstrBot 4.29.

Read BiliBot public MemoryAPI; write through Mnemosyne's existing LLM tool
method with a REAL, verified owner QQ event. Never fabricate a session event
or access either plugin's vector DB / BiliBot SQLite directly.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools

from .bridge_core import Candidate, choose_candidates

PLUGIN = "astrbot_plugin_bilimemo_bridge"
BILIBOT = "astrbot_plugin_bilibili_ai_bot"
MNEMOSYNE = "astrbot_plugin_mnemosyne"


class BiliMemoBridge(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.context = context
        self.config = config
        self._lock = asyncio.Lock()
        self._last_auto_check = None
        try:
            base = Path(StarTools.get_data_dir())
        except Exception:
            base = Path.home() / ".astrbot" / "data" / "plugin_data" / PLUGIN
        base.mkdir(parents=True, exist_ok=True)
        self._state_file = base / "sync_state.json"
        self._state = self._load_state()

    def _load_state(self) -> dict:
        if not self._state_file.exists():
            return {"version": 1, "records": {}}
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
            if (data.get("version") == 1 and isinstance(data.get("records"), dict)
                    and all(isinstance(row, dict) and row.get("status") in ("done", "failed", "uncertain")
                            for row in data["records"].values())):
                return data
        except (OSError, ValueError, AttributeError) as exc:
            logger.error(f"[BiliMemo] 状态文件读取失败，已停止自动写入以防重复：{exc}")
        # Fail closed: corrupt/unknown state must never silently reset dedupe history.
        return {"version": 1, "records": {}, "blocked": True}

    def _save_state(self) -> None:
        temp = self._state_file.with_suffix(".tmp")
        try:
            with temp.open("w", encoding="utf-8") as file:
                json.dump(self._state, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self._state_file)
        finally:
            if temp.exists():
                temp.unlink(missing_ok=True)

    def _int(self, key: str, default: int, low: int, high: int) -> int:
        try:
            return max(low, min(high, int(self.config.get(key, default))))
        except (ValueError, TypeError):
            return default

    def _owner_umo(self) -> str:
        return str(self.config.get("owner_qq_umo", "") or "").strip()

    def _authorized(self, event: AstrMessageEvent) -> bool:
        owner = self._owner_umo()
        if not owner or owner.count(":") != 2 or ":FriendMessage:" not in owner:
            return False
        if str(getattr(event, "unified_msg_origin", "") or "") != owner:
            return False
        try:
            return bool(event.is_admin())
        except Exception:
            return False

    def _stars(self):
        get = getattr(self.context, "get_registered_star", None)
        if not callable(get):
            raise RuntimeError("AstrBot 未提供 get_registered_star，桥接不能访问已安装插件")
        bili_meta = get(BILIBOT)
        memo_meta = get(MNEMOSYNE)
        if (bili_meta is None or memo_meta is None
                or not bili_meta.activated or not memo_meta.activated):
            raise RuntimeError("请确保 BiliBot 与 Mnemosyne 已启用并正常加载")
        bili = bili_meta.star_cls
        memo = memo_meta.star_cls
        if bili is None or memo is None:
            raise RuntimeError("请确保 BiliBot 与 Mnemosyne 已启用并正常加载")
        api = getattr(bili, "memory_api", None)
        writer = getattr(memo, "remember_memory_tool", None)
        if api is None or not callable(getattr(api, "get_recent_memories", None)):
            raise RuntimeError("BiliBot 未暴露 memory_api.get_recent_memories；请检查版本及运行状态")
        if not callable(writer):
            raise RuntimeError("Mnemosyne 未暴露 remember_memory_tool；需要 Mnemosyne ≥2.4")
        return api, memo, writer

    def _preview_candidates(self, api) -> list[Candidate]:
        hours = self._int("lookback_hours", 168, 1, 720)
        raw = api.get_recent_memories(
            user_id="self", source="bilibili", memory_types={"video"},
            hours=hours, limit=300, reader_scope="admin",
        )
        if not isinstance(raw, list):
            raise RuntimeError("BiliBot 记忆接口未返回记录列表")
        return choose_candidates(
            raw, owner_umo=self._owner_umo(),
            min_score=self._int("min_score", 7, 0, 10),
            lookback_hours=hours, now=datetime.now(),
        )

    async def _sync(self, event: AstrMessageEvent, *, is_auto: bool = False,
                    preview_only: bool = False) -> str:
        if not self._authorized(event):
            return "权限不足：请在已配置的主人 QQ 官方机器人私聊中，以 AstrBot 管理员身份操作。"
        if self._state.get("blocked"):
            return "同步已安全暂停：sync_state.json 损坏或版本未知。请先备份并人工修复状态文件，勿直接删除。"
        if self._lock.locked():
            return "已有一轮同步正在运行，请稍后再试。"
        async with self._lock:
            api, memo, writer = self._stars()
            candidates = self._preview_candidates(api)
            stored = self._state["records"]
            fresh = [x for x in candidates if x.key not in stored or stored[x.key]["status"] == "failed"]
            uncertain = sum(1 for v in stored.values() if v.get("status") == "uncertain")
            if preview_only or bool(self.config.get("dry_run", True)):
                examples = "\n".join(f"· {x.date}《{x.title}》{x.score:g}分：{x.review[:50]}" for x in fresh[:5])
                return (f"[预览，不写入] 候选 {len(candidates)}，未同步 {len(fresh)}，状态待核对 {uncertain}。"
                        + ("\n" + examples if examples else "\n没有符合条件的新视频记忆。")
                        + "\n确认后关闭 dry_run，再用 /bilimemo sync 进行真实写入。")
            if not bool(getattr(memo, "config", {}).get("enable_llm_memory_tool", True)):
                return "Mnemosyne 的 enable_llm_memory_tool 未启用，未执行写入。"
            if not fresh:
                return f"已经是最新：候选 {len(candidates)} 条，没有新增记忆。待核对 {uncertain} 条。"
            count = 0
            failed = 0
            limit = 1 if is_auto else self._int("max_per_sync", 2, 1, 10)
            for item in fresh[:limit]:
                # Crash-safe at-most-once attempt: uncertain writes require manual review.
                stored[item.key] = {"status": "uncertain", "title": item.title,
                                    "date": item.date, "updated": datetime.now().isoformat(timespec="seconds")}
                self._save_state()
                try:
                    reply = str(await writer(event, item.content))
                except Exception:
                    logger.exception("[BiliMemo] Mnemosyne 记忆写入结果未知，保留 uncertain 标记以防重复")
                    failed += 1
                    continue
                if reply.startswith("已写入长期记忆") or reply.startswith("该内容已写入当前轮次的长期记忆"):
                    stored[item.key]["status"] = "done"
                    count += 1
                elif reply.startswith("长期记忆写入失败") or reply.startswith("记忆内容为空") or reply.startswith("长期记忆工具已禁用") or reply.startswith("当前平台已禁用"):
                    stored[item.key]["status"] = "failed"
                    logger.warning(f"[BiliMemo] 明确写入失败：{reply[:110]}")
                    failed += 1
                else:
                    # Unexpected response: could be a success, so never retry blindly.
                    logger.warning(f"[BiliMemo] 写入返回未知状态，保留 uncertain：{reply[:110]}")
                    failed += 1
                self._save_state()
            return (f"本轮写入成功 {count} 条，失败或结果待核对 {failed} 条；"
                    f"候选总数 {len(candidates)}。" +
                    ("其余将在后续聊天时增量同步。" if is_auto else "可以再次 /bilimemo sync 导入剩余记录。"))

    @filter.command_group("bilimemo")
    def bilimemo(self):
        """BiliBot → Mnemosyne 桥接命令。"""
        pass

    @bilimemo.command("status")
    async def status(self, event: AstrMessageEvent):
        if not self._authorized(event):
            yield event.plain_result("仅允许配置的主人 QQ 私聊管理员访问。请先配置 owner_qq_umo。")
            return
        records = self._state.get("records", {})
        counts = {name: sum(v.get("status") == name for v in records.values())
                  for name in ("done", "failed", "uncertain")}
        try:
            self._stars()
            integration = "两端插件均可访问"
        except Exception as exc:
            integration = str(exc)
        yield event.plain_result(
            f"BiliMemo v0.1.2｜{integration}\n"
            f"状态文件：{'损坏或版本未知，同步已暂停' if self._state.get('blocked') else '正常'}\n"
            f"预览模式：{'是' if self.config.get('dry_run', True) else '否'}；"
            f"聊天自动同步：{'开启' if self.config.get('auto_on_chat', True) else '关闭'}\n"
            f"已同步：{counts['done']}；失败可重试：{counts['failed']}；"
            f"结果待核对：{counts['uncertain']}"
        )

    @bilimemo.command("preview")
    async def preview(self, event: AstrMessageEvent):
        try:
            result = await self._sync(event, preview_only=True)
        except Exception as exc:
            logger.exception("[BiliMemo] 预览失败")
            result = f"预览失败：{exc}"
        yield event.plain_result(result)

    @bilimemo.command("sync")
    async def sync(self, event: AstrMessageEvent):
        try:
            result = await self._sync(event)
        except Exception as exc:
            logger.exception("[BiliMemo] 同步失败")
            result = f"同步失败：{exc}"
        yield event.plain_result(result)

    @bilimemo.command("uncertain")
    async def uncertain(self, event: AstrMessageEvent):
        if not self._authorized(event):
            yield event.plain_result("权限不足。")
            return
        items = [(k, v) for k, v in self._state.get("records", {}).items() if v.get("status") == "uncertain"]
        if not items:
            yield event.plain_result("没有结果待核对的记录。")
            return
        lines = [f"{k}  {v.get('date', '')}《{v.get('title', '')}》" for k, v in items[:10]]
        yield event.plain_result("以下记录可能已写入；先在 Mnemosyne 确认，不会自动重试：\n" + "\n".join(lines))

    @bilimemo.command("retry")
    async def retry(self, event: AstrMessageEvent, record_key: str):
        if not self._authorized(event):
            yield event.plain_result("权限不足。")
            return
        async with self._lock:
            row = self._state["records"].get(record_key)
            if not row or row.get("status") != "uncertain":
                yield event.plain_result("未找到该条待核对记录。")
                return
            row["status"] = "failed"
            self._save_state()
            yield event.plain_result("已允许此条重新尝试。请先确认 Mnemosyne 中不存在同一记录，以免重复。")

    @filter.on_llm_request()
    async def automatic_sync(self, event: AstrMessageEvent, req):
        if not self.config.get("auto_on_chat", True) or not self._authorized(event):
            return
        if str(getattr(event, "message_str", "") or "").lstrip().startswith("/"):
            return
        now = time.monotonic()
        min_wait = 60 * self._int("auto_interval_minutes", 60, 5, 1440)
        if self._last_auto_check is not None and now - self._last_auto_check < min_wait:
            return
        # Consume interval before starting to avoid busy loops from several LLM hooks.
        self._last_auto_check = now
        try:
            outcome = await self._sync(event, is_auto=True)
            logger.info(f"[BiliMemo] 自动增量检查：{outcome.splitlines()[0][:140]}")
        except Exception:
            logger.exception("[BiliMemo] 聊天自动同步失败")

    async def terminate(self):
        logger.info("[BiliMemo] 已停止。同步状态保存在插件数据目录。")
