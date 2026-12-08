# Paddock · Sprint 003-C

iOS 产品分支为 `codex/sprint-003-c-ios`，基线为 Sprint 002 的 `0b8474c`。发现页默认读取线上服务，收藏墙提供 Card Studio 与到场发卡。2026-12-07 线上投影及分页索引均为空，真实非赛事活动的用户闭环待发布记录。独立分支保留此前工作记录。

[Card Studio 架构与原画](docs/frontend/CARD_STUDIO.md) · [Sprint 003-C 前端验收报告](docs/frontend/SPRINT_003_C.md)

## Sprint 001

**2026-12-01 · 七项 Sprint 验收条件已满足。** iOS 原型在 iPhone 17 Pro 模拟器上编译、启动并通过五项 UI 测试。真实 FIA 采集已留证。事件服务处于契约设计阶段，原生应用继续使用明确标注的四条本机样例。

| 验收条件 | 结果与证据 |
| --- | --- |
| 双方检查共享工作区 | 前端与后端均检查了 Paddock 的工程、README、AGENTS 和 Git 状态。沿用 `1b777fa` 上的 SwiftUI/SwiftData 工程、海报和测试工作流，在 `codex/sprint-001` 开发。FlowTracer 仅作审计。 |
| 前后端边界 | 原生应用经 `FlowTracerClient` 读取活动。授权生产者提交来源观察，Paddock 服务负责消歧与发布。定义了读取、提交、幂等重试和回执。 [边界与架构决策](contracts/README.md) |
| 初版设计系统 | 四栏导航、原生玻璃、海报排版、全屏转场、全局迷你条及可复用全息卡已有实现。真机使用 Core Motion，模拟器有手动光照控件。 [设计系统](docs/frontend/DESIGN_SYSTEM.md) |
| 双方确认事件契约 | 前端和后端评审了稳定 UUID、修订号、来源归属、场次和放号时间。OpenAPI 校验通过，PostgreSQL 16.16 实际执行建表与约束测试。 [OpenAPI](contracts/openapi.yaml) · [SQL](contracts/paddock.sql) |
| 核实动态采集状态 | 产品路由实际拒绝动态采集。两套受检工作树的环境装有 Scrapling 0.4.15，控制检出的环境缺少该包。历史浏览器实验存在，WP-3 当前 R3 失败、R4/R5 阻塞。 [FlowTracer 审计](docs/backend/flowtracer-audit.md) · [重启计划与风险](docs/backend/wp3-plan-and-risks.md) |
| 首次真实 F1 采集 | FIA 日历返回 HTTP 200。保留的表格行可离线重放，确认 2026 年 12 月 4–6 日阿布扎比比赛周末，地点 Yas Marina。注册表列出七个来源及各自核验状态。 [来源与实验](docs/backend/sources/README.md) · [原始片段与哈希](docs/backend/sources/fia-2026-abu-dhabi.json) |
| 交付文件无冲突 | 前端负责工程、应用和 UI 测试。后端负责来源与审计。协调人负责数据库、接口及状态报告。Git 索引无未合并条目，交付文本无冲突标记。预先存在的 Windows 预览与模拟器目录仍在本地。 |

## 运行与剩余依赖

- 原生代码提交 `b4dd796` 已通过 Xcode 26.5 模拟器构建和 5/5 XCTest。测试实际操作了手动调光、加入海报墙、从海报墙回到详情，以及进入个人页。物理传感器手感、VoiceOver、大字号、旧版数据升级和真实系统日历写入仍需设备验证。 [iOS 测试报告](docs/frontend/TEST_REPORT.md) · [GitHub 工作流](https://github.com/lucaschang2021/Paddock/actions/runs/46588536208)
- 对外服务仍需实现和部署读写端点、生产者鉴权、来源适配器、实体消歧与修订事务。Sprint 中的 SQL 在隔离测试库运行。 [数据与生命周期设计](contracts/README.md)
- 激活 Browser Worker 前仍需解决应用策略覆盖、进程限额和队列隔离。首次真实采集使用普通 HTTPS，此项验收没有依赖 WP-3。 [部署评估](docs/backend/wp3-plan-and-risks.md)

前端由指定的 Astra 6.2 子代理执行。后端审计与采集由本次 Codex 会话内的两个子代理按 Agent B 分工执行。外部 Antigravity Swarm 未被调用。
