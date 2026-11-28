"""Offline integration simulation: real AstrBot not required.

Mocks reproduce the documented BiliBot memory API and Mnemosyne's tool return.
"""
import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from test_bridge_core import BASE


class _Logger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _register_astrbot_stubs():
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = _Logger()
    event = types.ModuleType("astrbot.api.event")
    event.AstrMessageEvent = object

    class _Filter:
        @staticmethod
        def command_group(_name):
            def decorate(func):
                func.command = lambda _sub: (lambda method: method)
                return func
            return decorate

        @staticmethod
        def on_llm_request():
            return lambda method: method

    event.filter = _Filter
    star = types.ModuleType("astrbot.api.star")
    star.Context = object
    star.Star = type("Star", (), {"__init__": lambda self, ctx: None})
    star.StarTools = type("StarTools", (), {"get_data_dir": staticmethod(lambda: _TEST_DIR)})
    sys.modules.update({
        "astrbot": astrbot,
        "astrbot.api": api,
        "astrbot.api.event": event,
        "astrbot.api.star": star,
    })


_TEST_DIR = Path(tempfile.mkdtemp(prefix="bilimemo-tests-"))
_register_astrbot_stubs()
package = types.ModuleType("astrbot_plugin_bilimemo_bridge")
package.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[package.__name__] = package
bridge = importlib.import_module("astrbot_plugin_bilimemo_bridge.main")


class _Event:
    unified_msg_origin = "default_42:FriendMessage:owner"
    message_str = "今天看了什么视频？"

    def is_admin(self):
        return True

    def plain_result(self, text):
        return text


class _MemoryAPI:
    def get_recent_memories(self, **kwargs):
        assert kwargs["user_id"] == "self"
        assert kwargs["memory_types"] == {"video"}
        return [BASE]


class _BiliBot:
    memory_api = _MemoryAPI()


class _Mnemosyne:
    config = {"enable_llm_memory_tool": True}

    def __init__(self):
        self.saved = []

    async def remember_memory_tool(self, event, content):
        self.saved.append((event.unified_msg_origin, content))
        return "已写入长期记忆。"


class _Context:
    def __init__(self):
        self.memo = _Mnemosyne()
        self.bili = _BiliBot()

    def get_registered_star(self, name):
        instance = {bridge.BILIBOT: self.bili, bridge.MNEMOSYNE: self.memo}.get(name)
        return types.SimpleNamespace(star_cls=instance, activated=True) if instance else None


class OfflineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        global _TEST_DIR
        self.tmp = tempfile.TemporaryDirectory()
        _TEST_DIR = Path(self.tmp.name)
        self.context = _Context()
        self.config = {
            "owner_qq_umo": _Event.unified_msg_origin, "dry_run": True,
            "lookback_hours": 168, "min_score": 7, "max_per_sync": 2,
        }
        # The test record is dated 2026-11-25; freeze only candidate selection.
        self.original_select = bridge.choose_candidates
        from datetime import datetime
        bridge.choose_candidates = lambda records, **kwargs: self.original_select(records, **{**kwargs, "now": datetime(2026, 11, 25, 17, 0)})
        self.instance = bridge.BiliMemoBridge(self.context, self.config)

    def tearDown(self):
        bridge.choose_candidates = self.original_select
        self.tmp.cleanup()

    async def test_preview_no_write_then_sync_then_dedupe_and_persist(self):
        event = _Event()
        response = await self.instance._sync(event)
        self.assertIn("预览", response)
        self.assertEqual(self.context.memo.saved, [])
        self.config["dry_run"] = False
        response = await self.instance._sync(event)
        self.assertIn("成功 1 条", response)
        self.assertEqual(len(self.context.memo.saved), 1)
        self.assertTrue(self.instance._state_file.exists())
        response = await self.instance._sync(event)
        self.assertIn("没有新增记忆", response)
        self.assertEqual(len(self.context.memo.saved), 1)
        new_instance = bridge.BiliMemoBridge(self.context, self.config)
        response = await new_instance._sync(event)
        self.assertIn("没有新增记忆", response)

    async def test_refuses_group_or_wrong_owner(self):
        event = _Event()
        event.unified_msg_origin = "default_42:GroupMessage:owner"
        response = await self.instance._sync(event)
        self.assertIn("权限不足", response)
        self.config["owner_qq_umo"] = ""
        response = await self.instance._sync(_Event())
        self.assertIn("权限不足", response)

    async def test_disabled_plugin_is_not_called(self):
        self.context.get_registered_star = lambda name: types.SimpleNamespace(
            star_cls=self.context.bili, activated=False)
        with self.assertRaisesRegex(RuntimeError, "启用"):
            await self.instance._sync(_Event())
        self.assertEqual(self.context.memo.saved, [])

    async def test_non_admin_is_refused(self):
        event = _Event()
        event.is_admin = lambda: False
        self.config["dry_run"] = False
        self.assertIn("权限不足", await self.instance._sync(event))
        self.assertEqual(self.context.memo.saved, [])

    async def test_auto_sync_first_chat_then_interval_then_dedupe(self):
        self.config["dry_run"] = False
        with patch.object(bridge.time, "monotonic", return_value=10):
            await self.instance.automatic_sync(_Event(), None)
        self.assertEqual(len(self.context.memo.saved), 1)
        with patch.object(bridge.time, "monotonic", return_value=11), patch.object(
            self.instance, "_sync", new_callable=AsyncMock
        ) as sync:
            await self.instance.automatic_sync(_Event(), None)
            sync.assert_not_awaited()
        with patch.object(bridge.time, "monotonic", return_value=3610):
            await self.instance.automatic_sync(_Event(), None)
        self.assertEqual(len(self.context.memo.saved), 1)

    async def test_auto_sync_skips_commands_disabled_and_preview_does_not_write(self):
        event = _Event()
        event.message_str = "/bilimemo sync"
        with patch.object(self.instance, "_sync", new_callable=AsyncMock) as sync:
            await self.instance.automatic_sync(event, None)
            self.config["auto_on_chat"] = False
            await self.instance.automatic_sync(_Event(), None)
            sync.assert_not_awaited()
        self.config["auto_on_chat"] = True
        await self.instance.automatic_sync(_Event(), None)
        self.assertEqual(self.context.memo.saved, [])

    async def test_unknown_and_exception_stay_uncertain_after_restart(self):
        self.config["dry_run"] = False
        for reply in ("未知返回", RuntimeError("connection lost")):
            with self.subTest(reply=reply):
                self.instance._state = {"version": 1, "records": {}}
                writer = AsyncMock(return_value=reply) if isinstance(reply, str) else AsyncMock(side_effect=reply)
                self.context.memo.remember_memory_tool = writer
                await self.instance._sync(_Event())
                self.assertEqual(next(iter(self.instance._state["records"].values()))["status"], "uncertain")
                restarted = bridge.BiliMemoBridge(self.context, self.config)
                await restarted._sync(_Event())
                self.assertEqual(writer.await_count, 1)

    async def test_explicit_failure_can_retry(self):
        self.config["dry_run"] = False
        self.context.memo.remember_memory_tool = AsyncMock(
            side_effect=["长期记忆写入失败，请检查插件日志。", "已写入长期记忆。"])
        await self.instance._sync(_Event())
        self.assertEqual(next(iter(self.instance._state["records"].values()))["status"], "failed")
        await self.instance._sync(_Event())
        self.assertEqual(next(iter(self.instance._state["records"].values()))["status"], "done")

    async def test_malformed_state_blocks_writes(self):
        for records in ({"key": {}}, {"key": "bad"}, {"key": {"status": "other"}}, {"key": {"status": []}}):
            with self.subTest(records=records):
                self.instance._state_file.write_text(bridge.json.dumps({"version": 1, "records": records}))
                restarted = bridge.BiliMemoBridge(self.context, self.config)
                self.assertIn("安全暂停", await restarted._sync(_Event()))
        self.assertEqual(self.context.memo.saved, [])

    async def test_no_write_when_prewrite_state_cannot_persist(self):
        self.config["dry_run"] = False
        with patch.object(self.instance, "_save_state", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                await self.instance._sync(_Event())
        self.assertEqual(self.context.memo.saved, [])

    async def test_auto_writes_one_record_per_interval(self):
        self.config["dry_run"] = False
        second = {**BASE, "text": BASE["text"].replace("英国乡村Vlog", "另一部视频")}
        self.context.bili.memory_api = types.SimpleNamespace(get_recent_memories=lambda **kwargs: [BASE, second])
        with patch.object(bridge.time, "monotonic", return_value=10):
            await self.instance.automatic_sync(_Event(), None)
        self.assertEqual(len(self.context.memo.saved), 1)
        with patch.object(bridge.time, "monotonic", return_value=3610):
            await self.instance.automatic_sync(_Event(), None)
        self.assertEqual(len(self.context.memo.saved), 2)

    async def test_concurrent_sync_does_not_duplicate_and_premarks_on_disk(self):
        self.config["dry_run"] = False
        started, finish = asyncio.Event(), asyncio.Event()

        async def writer(event, content):
            state = bridge.json.loads(self.instance._state_file.read_text())
            self.assertEqual(next(iter(state["records"].values()))["status"], "uncertain")
            started.set()
            await finish.wait()
            return "已写入长期记忆。"

        self.context.memo.remember_memory_tool = AsyncMock(side_effect=writer)
        first = asyncio.create_task(self.instance._sync(_Event()))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            self.assertIn("正在运行", await self.instance._sync(_Event()))
        finally:
            finish.set()
            await first
        self.assertEqual(self.context.memo.remember_memory_tool.await_count, 1)

    async def test_uncertain_requires_explicit_retry(self):
        self.config["dry_run"] = False
        writer = AsyncMock(side_effect=["未知结果", "已写入长期记忆。"])
        self.context.memo.remember_memory_tool = writer
        await self.instance._sync(_Event())
        key = next(iter(self.instance._state["records"]))
        await self.instance._sync(_Event())
        self.assertEqual(writer.await_count, 1)
        replies = [text async for text in self.instance.retry(_Event(), key)]
        self.assertIn("已允许", replies[0])
        await self.instance._sync(_Event())
        self.assertEqual(writer.await_count, 2)

    async def test_missing_plugin_instance_blocks_sync(self):
        self.context.get_registered_star = lambda name: types.SimpleNamespace(star_cls=None, activated=True)
        with self.assertRaisesRegex(RuntimeError, "启用"):
            await self.instance._sync(_Event())


if __name__ == "__main__":
    unittest.main()
