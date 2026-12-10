# Live Experience · Phase 1

## 交付基线

独立分支 `codex/live-experience-phase1` 基于 iOS 提交 `af6228c`。打开本工作树的 `Paddock.xcodeproj`，选择 Paddock scheme 和 iOS 26 iPhone。已有 Card Studio 保留为原型。Phase 2 等待 Phase 1 验收。

## 公共活动

`HTTPFlowTracerClient` 从 `GET /v1/events` 按 `next_cursor` 读取至末页，并按页使用 ETag。完成整批读取后才替换上次缓存。详情通过 `GET /v1/events/{event_id}` 获取最新修订，加入行程的条目在列表消失时保留最后已知版本。发现页筛除比赛周末，已保存条目仍可访问。旧版兼容投影缓存可离线打开，首次成功刷新会用规范字段替换。

`lifecycle` 控制活动状态，`booking_status` 单独描述预约。日期字符串保持当地日历日精度。没有可靠时区的绝对时刻以明确的 GMT 显示。保留官方入口、来源观测时间和服务端核验时间的各自含义。加入行程时保存安排与预约基线，后续刷新可在行程中标出变化。本地通知依赖 iOS 授权及已知的未来时刻，变更在读取服务后更新。

## 个人收藏

每个 HTTPS 来源和本机 SAMPLE 特辑各用独立的 SwiftData Garage。旧版收藏海报继续作为活动书签，既有行程与到场分别保留。到场使用活动 ID 防止重复，个人纪念编号使用独立 UUID。新快照保存生成时的 DropEvent、渲染及资源版本、排版参数和个人时间。旧版只有到场时间的记录从已知缓存补存，并标记来源。

照片经系统 PhotosPicker 主动选择，生成最长边 1600 像素的本地 JPEG。照片通过 SwiftData 外部存储保存，记录仅引用其 UUID。修改或删除照片与更新个人记录在同一 ModelContext 保存。预约留在外部渠道。

月度与年度按到场时区的当地日期分组。场地时区缺失时采用记录时的设备时区，并在记录表单中显示；旧记录缺失时区时使用 GMT。城市以离线目录中可消歧的完整地名匹配，可以由用户补充。没有到场的月份不会出现在回顾中。个人笔记与照片属于可编辑部分，公开活动修订不会重绘已发行的视觉快照。

## 现场证据与门禁

2026-12-10 只读取得线上 OpenAPI，`info.version` 为 `1.2.0`。`GET /v1/events?limit=100` 返回 HTTP 200，正文为 `{"items":[],"next_cursor":null}`。目前缺少可用于详情、修订和真实参加闭环的活动 UUID。

工作流 `.github/workflows/ios-simulator.yml` 运行 macOS SwiftData 测试、线上只读探测、iPhoneOS 编译、iOS 26 模拟器 UI 测试和录屏。回环 HTTPS 测试活动属于自动化夹具。Actions 的 iPhoneOS IPA 采用 `CODE_SIGNING_ALLOWED=NO`，需要有效设备签名后安装。模拟器包独立提供。
