# BiliMemo Bridge v0.1.2

本次整理并推送源码，不正式发布 Release，也不提交插件市场。功能冻结，进入日常运行观察。

修复视频标题含嵌套书名号时被截断的问题，统一 metadata、状态命令及文档版本号。21 项插件离线测试通过；语法检查、安装包检查和远端 CI 状态以对应提交的检查结果为准。

核心现场验收环境为 AstrBot Desktop 4.29.4、QQ 官方机器人、BiliBot 2.3.3、带人格兼容补丁的 Mnemosyne 2.6.0、Chroma、Resource Awareness 0.2.2。手动写入、聊天自动增量、人格/会话归属、关键词搜索、QQ 回答及重启/重载去重已验证。详细结果与限制见 README。

故障、并发和权限边界为隔离模拟；未做生产破坏性测试。Embedding token/费用和 Resource Awareness 双写并发未实测，其他平台也未完成同等现场验收。

升级仅替换源码，保留配置、真实记忆及 plugin_data 中的 sync_state.json。首次安装保持 dry_run=true，确认预览后再实写；已有验收配置不被安装默认值覆盖。历史版本标签保持不变。
