# iOS 验证记录 · Sprint 001

## Windows 本地执行

| 检查 | 结果 |
| --- | --- |
| 枚举 PBX source build phase 并解析 build file 与 file reference | 9 份应用 Swift 文件、1 份 UI 测试文件全部登记，路径均存在。 |
| 解析 Info.plist、共享 scheme 和资源目录 | 运动使用说明存在，scheme 包含 PaddockUITests，资源清单引用的文件均存在。 |
| git diff --check | 通过。Git 提示本机检出设置会转换行尾。 |

Windows 本地完成工程与资源检查。原生编译和 XCTest 在下面的 GitHub macOS runner 上执行。仓库原有 Simulator 目录的旧截图和安装包属于先前版本。

## 模拟器

2026-12-01，提交 `b4dd796eea3addb57b805361ef132d61276c978f` 在 Xcode 26.5（17F42）上通过 build-for-testing。iPhone 17 Pro 模拟器运行共享 scheme 的五项 UI 测试，5 通过、0 失败，XCTest 总计 87.257 秒。工作流导出了原始录屏与截图。可用 Xcode 26+ 打开工程，通过 ⌘R 启动、⌘U 复测。[模拟器运行日志与产物](https://github.com/lucaschang2021/Paddock/actions/runs/46588536208)

下载的模拟器 ZIP 通过完整性校验，大小 8,343,168 字节，SHA-256 为 `1e8caa79f88baa4e775425903faa952a2e711adcfc6e3a5c0bcf7bf327335a26`。包内标识为 `app.paddock.ios`，最低系统 26.0，SDK 为 `iphonesimulator26.5`。

复核了这次导出的发现页浅色、深色及 Silver Arrows 详情截图。两种发现页均可见红色 F1 标识、示例标签、横向精选、双列目录、全局迷你条和四栏导航。详情截图可见调光滑块、放号倒计时和底部操作按钮。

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
