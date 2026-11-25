# BiliMemo Bridge v0.1.1

发布状态：草稿，等待真实 QQ 私聊端到端验证。

将 BiliBot 公开视频观看经历同步到 Mnemosyne，保留主人真实会话与默认预览模式。

本版修复 AstrBot 插件元数据解析、首次聊天检查间隔和非法状态记录处理。19 项离线测试在系统 Python 3.9 与 AstrBot 自带 Python 3.12 通过；另使用本机 AstrBot 4.29.4 的真实 StarMetadata / get_registered_star 源码执行了 14 项集成模拟测试。语法检查及安装包完整性检查通过。GitHub Actions 尚未运行。

目标组合：AstrBot Desktop 4.29.4、QQ 官方机器人、BiliBot 2.3.3、Mnemosyne 2.6.0。尚未验证真实 QQ 消息、Embedding、向量数据库写入与召回。

安装附件 ZIP 后先保持 dry_run=true，配置完整 owner_qq_umo，执行 /bilimemo status 与 /bilimemo preview；确认后关闭 dry_run，再执行 /bilimemo sync。升级时保留配置和 plugin_data 中的 sync_state.json。

自动同步依赖主人正常聊天触发，不在后台伪造 QQ 事件或主动发送消息。默认间隔 60 分钟，每次最多一条。

Mnemosyne 的 remember_memory_tool 目前不是稳定跨插件 API；升级依赖版本后需要重新验证。v0.1.0 仅保留为历史标签，不建议部署。
