# Paddock 围场

在 macOS 的 Xcode 26 或更高版本中打开 `Paddock.xcodeproj`，选中 **Paddock** scheme 和 iOS 26 或更高版本的 iPhone 模拟器，按 **⌘R** 运行。也可在 `PaddockApp.swift` 的 Preview 中浏览内存版特辑。工程仅依赖系统框架。

## Sprint 002 在线活动

首次启动时，在「活动来源」输入后端提供的 HTTPS 服务根地址。也可以在 Xcode 通过 `PADDOCK_API_BASE_URL` 构建设置预配置，或在运行 scheme 中设置同名环境变量。应用读取 `GET /v1/events` 的全部分页，进入详情时按 UUID 读取最新修订。「我的 → 活动来源」可切换服务或访问原有的本机示例收藏。下拉刷新可重新核验列表。在已有完整缓存时，网络失败会显示缓存及上次更新时间。

真实预约入口来自后端的 `booking_channel`。只有该字段本身为完整 HTTPS 链接、且活动状态为按计划举行时才提供「前往预约」。[Sprint 002 验收与 Windows 真机安装](docs/frontend/SPRINT_002.md)

## 体验路径

1. 从「发现」横向滑动精选海报，或点开活动目录中的正方形封面。返回时缩放到相应入口。
2. 点底部迷你条查看最近一次放号、当地时间、倒计时进度和预约渠道。切换底部栏目后依然可用。
3. 在详情页点书签加入行程，点「复制预约信息」复制渠道，或点「写入日历」创建一条带有「围场示例」标识的放号事件。日历采用系统仅写权限。未公布时间的活动可收藏、复制渠道。
4. 在活动详情点「记录我已到场」。活动结束后，点收藏墙上的纪念卡，拖动可 360° 查阅正面、卡边和背面，双指可扭转，轻晃 iPhone 可改变反光。点「活动详情」可查看原活动。若想单独保存静态封面，轻点「收藏海报」。在本机示例特辑中，展开「收藏墙 → 预览示例纪念卡」即可试用四款卡。
5. 在「我的」选择支持的车队，在这里或发现页右上角选择跟随系统（默认）、浅色或深色。活动详情按海报配色。「减少动态效果」会静止弥散背景与海报，导航采用系统默认转场。

## 内置特辑

四条活动及海报均为离线演示内容。首次打开时基于当时的时间生成放号日期，之后从 SwiftData 恢复同一份特辑，重启不会重置倒计时。所有已知放号时间都过去后，不再显示即将放号的迷你条。行程收藏、日历写入标记、外观设置也保存在本机。

「行程」保存想参加的活动，「收藏墙」保存海报与明确记录的到场活动，「我的」显示本机偏好。在线版通过 `HTTPFlowTracerClient` 读取活动。本机示例通过 `MockFlowTracerClient` 读取原有特辑。[Sprint 001 记录](PROJECT_STATUS.md) · [事件接口契约](contracts/README.md)

## 验证

在 macOS 的仓库根目录运行 `swift test`，可检查网络映射、分页、离线缓存与旧数据库升级。共享 scheme 保留五项 Sprint 001 UI 测试，并加入 HTTPS 活动和取消场景。GitHub 工作流为新增测试启动隔离的 TLS 测试服务。[Sprint 001 测试报告](docs/frontend/TEST_REPORT.md) · [Sprint 002 测试说明](docs/frontend/SPRINT_002.md)

Windows 端可使用云端 iOS 模拟器。手动运行 GitHub Actions 的 `iOS 26 simulator` 工作流后，从 `Paddock-ios26-simulator` 产物中取出同名 ZIP 上传到 Appetize，选择 iPhone 与 iOS 26。另一个产物 `Paddock-native-preview` 提供模拟器原始录屏与截图。

工程设计约束见 [AGENTS.md](AGENTS.md)。
