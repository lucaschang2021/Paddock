# Paddock 原生设计约定

本文件据项目发起人在对话中提供的规格整理。当前首期交付为围场、全局悬浮迷你条与全屏活动详情。

- 使用 SwiftUI，最低部署目标 iOS 26。视觉参照 Apple Music（iOS 18）的杂志排版，使用大标题、充足留白、横向吸附的精选海报与两列正方形封面。
- 自定义悬浮导航、迷你条、胶囊按钮及玻璃浮层使用系统 `.glassEffect()` 与 `GlassEffectContainer`。禁止手绘透明白框、使用 `ultraThinMaterial` 仿造玻璃、赛博朋克边框与装饰性阴影。
- 全局氛围与详情使用原生 `MeshGradient`，跟随主队或海报主色缓慢流动。通过 `matchedTransitionSource` 与 `.navigationTransition(.zoom)` 从实际点击的卡片或迷你条进入全屏详情。
- 默认梅赛德斯马石油青 `#00D2BE`、银箭灰 `#C0C4C8`。支持法拉利红 `#DC0000`、迈凯伦木瓜橙 `#FF8000`、红牛深蓝 `#3671C6`。深色基底为纯黑或炭灰 `#141417`，浅色为珠光白 `#F5F5F7`。
- 倒计时、日期、坐标与价格同时使用 `.fontDesign(.monospaced)` 和 `.monospacedDigit()`。遵循系统动态字体、减少动态效果和安全区域设置。
- 使用内置 Mock 数据，明确样例身份。架构为 SwiftUI、Observation 与 SwiftData，网络边界保留 `FlowTracerClient` 协议。助手、真实源接入、灵动岛与分享扩展按后续阶段实现。
