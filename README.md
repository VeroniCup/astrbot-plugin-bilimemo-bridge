# BiliMemo Bridge v0.1.1（AstrBot Desktop）

将 **BiliBot 2.3.3** 已经记录的高质量**公开视频观看体验**，在**主人的真实 QQ 私聊**中写入 **Mnemosyne v2.6.0**，无需直接访问两个插件的 SQLite / 向量数据库，也无需修改任何原插件。

> 首版为谨慎的可测试集成，已通过 19 项离线测试，并对照本机 AstrBot Desktop 4.29.4 源码核验插件解析接口；尚未在真实 QQ 私聊中进行端到端实测。首次运行务必保持 dry_run=true。

## 安装

1. 确认已启用 `astrbot_plugin_bilibili_ai_bot`（能正常看视频）与 `astrbot_plugin_mnemosyne`（QQ 私聊中能调用 `mnemosyne_remember_memory`）。BiliBot 配置中必须启用“保存视频长期记忆”。
2. 在 AstrBot Desktop 的插件管理界面，通过本 ZIP 安装；如果 ZIP 上传器要求根目录为插件代码，请解压后手动放置 `astrbot_plugin_bilimemo_bridge` 整个目录到 `~/.astrbot/data/plugins/`，退出并重新打开 AstrBot Desktop。不要误动 `data/plugin_data/`。
3. 在插件配置中，将 `owner_qq_umo` 填为你之前 `/biliUMO` 返回的**完整**三段式 QQ 私聊 UMO。保留 `dry_run=true`。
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

本插件不请求任何新 API Key；数据只在本地两个插件之间流动。请只在合法授权的账号上使用，并定期检查记忆中的第三方隐私内容。

## v0.1.1 修复

- 正确从 AstrBot `StarMetadata.star_cls` 取得两端插件实例；停用或未完成加载时拒绝写入。v0.1.0 的离线模拟错误地直接返回实例，未发现这个接入缺陷。
- 首次合格聊天立即检查候选，不再因系统刚启动、单调时钟不足一个同步间隔而被跳过；后续默认间隔仍为 60 分钟，每次最多一条。
- 状态记录缺失或包含非法状态时停止写入，并在 status 中显示暂停原因。
- 不改变 v1 状态文件格式、去重键或配置字段，升级时保留原有 `sync_state.json`。

## 仓库与发布

公开仓库：[VeroniCup/astrbot-plugin-bilimemo-bridge](https://github.com/VeroniCup/astrbot-plugin-bilimemo-bridge)。

本地 Git 的 `v0.1.0` 保留原 ZIP 源码；`v0.1.1` 对应修复版。后续变更通过提交、CHANGELOG 和版本标签记录。v0.1.0 有上述接入缺陷，保留用于溯源，不建议部署。

首次 GitHub Release 使用 v0.1.1 草稿，附插件 ZIP 和 SHA256；真实 QQ 验证通过后再正式发布。可通过仓库地址安装；首次部署建议使用已核对的 ZIP，并保持预览模式。

## 真实 QQ 验收（待执行）

1. 备份已有桥接插件及它的 `plugin_data`，安装 v0.1.1，保持 `dry_run=true`。
2. 在配置的主人私聊发送 `/bilimemo status` 和 `/bilimemo preview`，确认两端插件可访问且预览正确。
3. 关闭 `dry_run`，手动同步一条，在 Mnemosyne 管理界面确认记录、日期和会话归属。
4. 再次同步、重启后再同步，确认同一记录没有重复。
5. 让 BiliBot 保存另一条合格视频经历，在主人正常聊天时触发自动同步，随后验证记忆可召回。自动检查受间隔限制；测试时可设为最短 5 分钟，结束后恢复 60 分钟。

离线测试使用模拟事件和写入接口；它们无法证明真实 Embedding、向量数据库、QQ 路由和记忆召回已经成功。

## 许可证

本项目采用 [MIT License](LICENSE)。
