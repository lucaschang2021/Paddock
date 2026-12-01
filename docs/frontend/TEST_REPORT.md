# iOS 验证记录 · Sprint 001

## Windows 本地执行

| 检查 | 结果 |
| --- | --- |
| 枚举 PBX source build phase 并解析 build file 与 file reference | 9 份应用 Swift 文件、1 份 UI 测试文件全部登记，路径均存在。 |
| 解析 Info.plist、共享 scheme 和资源目录 | 运动使用说明存在，scheme 包含 PaddockUITests，资源清单引用的文件均存在。 |
| git diff --check | 通过。Git 提示本机检出设置会转换行尾。 |

当前 Windows 环境缺少 Xcode、iOS SDK 和模拟器。下列测试仍待在新版工程上运行；工作区既有 Simulator 截图、视频和二进制对应先前版本。

## 模拟器

用 Xcode 26+ 打开 Paddock.xcodeproj，选择 Paddock scheme 与 iOS 26 iPhone，⌘R 运行，⌘U 运行以下五个 UI 测试。仓库的 iOS 26 simulator 工作流也会执行相同 scheme 并保存录屏与截图。

| 用例 | 验证路径 |
| --- | --- |
| testAppearanceMenuSwitchesBetweenSystemLightAndDark | 跟随系统、浅色、深色，读取当前选择。 |
| testFeaturedAndGlobalMiniBarOpenTheSameDrop | 精选进入详情，加入行程，全局迷你条从行程进入相同活动。 |
| testMerchAndMonzaOpenWithTheirOwnPoster | 从目录分别打开服饰与蒙扎海报。 |
| testUndatedGridDropCannotCreateCalendarEvent | 待公布活动的日历按钮禁用，渠道可复制。 |
| testWallCollectionAndManualLight | 强制滑块模式、调节角度、收藏海报、从墙上回访详情并进入个人页。 |

用常规启动模式测试持久性：选择车队、分别收藏海报与活动，终止进程后重新打开并复核三项。将旧版已收藏行程的容器升级后复核原记录与空海报墙。UI 测试使用独立内存数据库，无法覆盖磁盘迁移。

## 真机与辅助功能

用 iOS 26 iPhone 打开精选详情后倾斜手机，检查照片、字面与反光之间的相对位移。依次返回、锁屏、恢复前台，检查采样释放与重新定中。打开「减少动态效果」后重复，检查静态封面和详情导航；用 VoiceOver、大号字体、横屏和小屏复核四栏、迷你条与按钮读序。真机传感器、性能、系统日历写入及上述视觉验收均待执行。
