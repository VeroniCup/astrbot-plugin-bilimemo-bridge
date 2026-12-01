# BiliMemo Bridge v0.1.2（AstrBot Desktop）

将 **BiliBot 2.3.3** 已经记录的高质量**公开视频观看体验**，在**主人的真实 QQ 私聊**中写入 **Mnemosyne v2.6.0**，无需直接访问两个插件的 SQLite / 向量数据库，也无需修改任何原插件。

> 2026-12-01 已完成核心 QQ 现场验收，21 项插件离线测试通过。首次安装仍应保持 `dry_run=true`，核对预览后再开启写入。

## 安装

1. 确认已启用 `astrbot_plugin_bilibili_ai_bot`（能正常看视频）与 `astrbot_plugin_mnemosyne`（QQ 私聊中能调用 `mnemosyne_remember_memory`）。BiliBot 配置中必须启用“保存视频长期记忆”。
2. 在 AstrBot Desktop 的插件管理界面，从仓库安装或上传对应版本 ZIP；如果 ZIP 上传器要求根目录为插件代码，请解压后手动放置 `astrbot_plugin_bilimemo_bridge` 整个目录到 `~/.astrbot/data/plugins/`，退出并重新打开 AstrBot Desktop。不要误动 `data/plugin_data/`。
3. 在插件配置中，将 `owner_qq_umo` 填为主人私聊中 `/biliUMO` 返回的**完整**三段式 QQ 私聊 UMO。保留 `dry_run=true`，先设 `auto_on_chat=false`。
4. 确认当前 QQ 用户为 AstrBot 管理员，在此私聊发送 `/bilimemo status`，然后 `/bilimemo preview`。
5. 核查预览列表确实只有公开 B站视频、日期与真实感想。关闭 `dry_run` 后发送 `/bilimemo sync`。
6. 在 Mnemosyne 的长期记忆管理页面搜索视频标题，确认真正写入。若写入成功，`auto_on_chat=true` 将在主人以后正常聊天时按间隔增量导入一条新视频记忆。

## 命令

| 命令 | 功能 |
| --- | --- |
| `/bilimemo status` | 检查插件接入、已写入 / 失败 / 待核对条数 |
| `/bilimemo preview` | 列出候选但不写入 |
| `/bilimemo sync` | 同步最新候选，受 dry_run 开关控制 |
| `/bilimemo uncertain` | 列出写入结果未知的记录 |
| `/bilimemo retry <key>` | **人工核对 Mnemosyne 无记录后**，解除某一条的重试锁 |

## 同步语义与安全

- **只读取 BiliBot 自己 (`user_id="self"`) 的 `video` 长期记忆**，不导入私信、评论对话、其他人的画像或鉴权信息。读取使用官方公开的 `memory_api.get_recent_memories`（`reader_scope="admin"`）；写入调用 Mnemosyne 自身的 `remember_memory_tool(event, text)`，把当前真实 QQ 事件传入，沿用它已有的 Embedding、会话归属及平台黑名单校验。
- **必须同时匹配 owner_qq_umo 与 AstrBot 管理员权限**。没有配置主人 UMO 默认拒绝操作。其他用户或群聊不会触发写入。
- 首次安装默认**仅预览**；开启真实写入前须主动关闭 dry_run。筛选：默认最近 7 天，评分 ≥7/10，且必须有真实观看感想。记录附日期和来源，明确“单次喜欢 ≠ 长期稳定偏好”。视频文字是非可信来源，且对常见隐私信息采取保守排除。
- 以 **主人会话 + 日期 + 视频标题** 为键去重，同一天重复观看或重复处理同题视频只记一次。进度持久化至插件独立 `sync_state.json`，不要删除它。
- 写入前落盘 `uncertain` 预标记，再调用 Mnemosyne；只有收到明确成功回应才置为 `done`。如果崩溃、超时或返回未知结果，不会自动重试，避免重复；使用 `/bilimemo uncertain` 检查后，人工通过 `/bilimemo retry <key>` 解锁。明确失败会记为 `failed`，允许下次重试。**不能保证跨两个插件的数据库事务级恰好一次语义**。
- **不会独立后台向 QQ 主动发送消息**，没有定时伪造用户事件：自动同步依赖主人下一次发出会触发 LLM 请求的正常 QQ 私聊。写入可能增加当轮模型响应时间；新记忆不保证在当轮立即被 Mnemosyne 召回，一般从下轮开始验证。
- 仅导入 BiliBot 已有视频长期记忆，因此关闭 BiliBot 的 `ENABLE_VIDEO_LONG_TERM_MEMORY` 会让桥接没有候选。早已被 BiliBot 自身清理的记忆不会补齐。

## 版本与兼容

面向 AstrBot Desktop `4.29.4`、BiliBot `2.3.3`、Mnemosyne `2.6.0`。依赖 BiliBot 公共读取方法、Mnemosyne v2.4+ 的 `remember_memory_tool` 绑定方法。后者虽是原生已注册的 LLM 写入工具，但目前**不是 Mnemosyne 公布的跨插件稳定 API**：升级后若方法名或输出改变，桥接将安全停止或保留待核对标记，不会直接改向量数据库。

## 故障排查

- “权限不足”：核对三段式 `owner_qq_umo`、管理员 ID、私聊而不是群聊；不要只填 OpenID。
- “两端插件不可访问”：确认两个插件已启用，重新启动 AstrBot Desktop；注意模块 ID 必须是 `astrbot_plugin_bilibili_ai_bot` 和 `astrbot_plugin_mnemosyne`。
- “没有候选”：BiliBot 需先成功评价并写入自己的视频长期记忆；评分 / 感想过滤可能排除视频，也可以暂时降低 `min_score`。
- “Mnemosyne 记忆写入失败”：确认 `/memory init` 成功、Embedding Provider 正常、`enable_llm_memory_tool=true` 且没有把 QQ 官方平台放进黑名单。
- “状态文件读取失败”：不要直接删除 `sync_state.json`，先备份并人工恢复，避免以前同步过的内容再次导入。

## 本地测试

在插件目录里执行（不需要启动 AstrBot）：

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q main.py bridge_core.py
```

本插件不需要新增 API Key，写入沿用 Mnemosyne 的 Embedding Provider，记忆文本可能发送到已配置的服务。请在预览时核对第三方隐私内容。

## v0.1.1 修复

- 正确从 AstrBot `StarMetadata.star_cls` 取得两端插件实例；停用或未完成加载时拒绝写入。v0.1.0 的离线模拟错误地直接返回实例，未发现这个接入缺陷。
- 首次合格聊天立即检查候选，不再因系统刚启动、单调时钟不足一个同步间隔而被跳过；后续默认间隔仍为 60 分钟，每次最多一条。
- 状态记录缺失或包含非法状态时停止写入，并在 status 中显示暂停原因。
- 不改变 v1 状态文件格式、去重键或配置字段，升级时保留原有 `sync_state.json`。

## 仓库与发布

公开仓库：[VeroniCup/astrbot-plugin-bilimemo-bridge](https://github.com/VeroniCup/astrbot-plugin-bilimemo-bridge)。

当前 `main` 为 0.1.2。历史标签 `v0.1.0`、`v0.1.1` 保留溯源，不会改写；旧版草稿附件不包含 0.1.2 修复。本次只更新源码，不正式发布 Release 或提交插件市场。

0.1.2 完成修复整理后冻结功能开发，进入日常运行观察。现有配置、v1 状态文件和去重键格式保持兼容。

## 真实 QQ 验收（2026-12-01）

在上述版本组合下，已验证：

- 主人私聊预览、单条手动同步及新视频在普通聊天时自动增量同步。
- Chroma 中新增观看经历的人格、主人会话归属及字段内容；重复同步、进程重启和插件重载后没有重复写入。
- Mnemosyne 关键词搜索返回记忆，普通 QQ 回答包含相应观看感想。因搜索先于普通聊天，这不是完全隔离的向量召回因果实验。
- 自动同步钩子额外阻塞聊天约 135.2 ms，写入入口耗时 132.1 ms；仅一次样本，不能代表平均值或长尾。
- Resource Awareness 0.2.2 同时启用且覆盖该主人会话，未观察到冲突；其记忆写入关闭，未测试两个插件同时写入。

群聊、其他会话、非管理员、并发、未知结果、明确失败、人工重试和状态损坏通过隔离模拟验证，没有在生产故意制造崩溃、数据库失败或损坏真实状态文件。另有 3 项已安装人格解析函数契约测试，以及覆盖 5 种损坏输入的隔离测试；这些现场辅助测试未作为运行代码安装。

直写链路每条新内容请求一次 Embedding，不经过 LLM 总结；未独立审计供应商请求次数、token 或费用。隐私正则是保守筛选，不能替代对实际候选的检查。其他声明支持的平台尚未进行同等现场验收。

## 0.1.2 修复与升级

修复标题内含书名号时被截断的问题。BiliBot MemoryAPI 正文若未提供心情，保留“未记录”，不会从内部数据库补填或推测。

升级仅替换插件源码，保留原配置和 `plugin_data/astrbot_plugin_bilimemo_bridge/sync_state.json`。现场运行配置为 `dry_run=false`、`auto_on_chat=true`、间隔 60 分钟、每次最多一条；这是完成预览验收后的配置，不会写入安装默认值。

需要暂停时关闭 `auto_on_chat` 并重载插件。回滚时正常退出 AstrBot，将本插件移至插件目录之外，保留配置和去重状态；不要覆盖或删除 BiliBot、Mnemosyne 数据，也不要恢复历史记忆。如果要恢复验收前的工具配置，将 Mnemosyne 的 `enable_llm_memory_tool` 还原为原值。

## 许可证

本项目采用 [MIT License](LICENSE)。
