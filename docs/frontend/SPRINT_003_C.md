# Sprint 003-C · 前端验收报告

## 交付范围

基线为原生 iOS 分支 `codex/sprint-002-ios@0b8474c`。在独立工作树与分支 `codex/sprint-003-c-ios` 完成客户端接入、Card Studio、收藏墙与回归测试。后端、OpenAPI 与数据库 Schema 由 Antigravity 管理。

| 项目 | 实现及证据 |
| --- | --- |
| 在线活动读取 | 发行包默认连接 Paddock HTTPS API；投影和规范分页按 UUID 与修订匹配，条件 GET 复用未变页面。保留独立缓存、前后台刷新，以及加载、无数据、失败和离线显示。 |
| 信息完整性 | 规范响应提供时间、时区、地点、预约状态、官方预约地址与字段核验时间。仅有来源观察时显示观察时间，缺失的举办时间或主办方显示待公布。 |
| Card Studio | 七种活动设计方向，三张独立首发样张。打开「收藏墙 → Card Studio」可浏览，样张不计入个人收藏。图像资产、设计指令、编号与渲染结构见[架构说明](CARD_STUDIO.md)。 |
| 到场与个人收藏 | 测试活动覆盖收藏、加入行程、记录到场与领取纪念卡；已发卡保留当时的活动快照与个人印次，移出海报收藏后继续保留。撤销到场会移除该次记录。 |
| 收藏墙与回顾 | 提供海报与到场数量，纪念卡按到场时间倒序排列，并可组合城市和类型筛选。区间查询可供月度、年度回顾使用。 |
| 动态与分享 | 可见卡接收倾斜及轻晃输入，查看器支持旋转与翻面，系统分享面板接收静态图片。已验证分享按钮存在；真实分享目标的接收行为与物理设备运动手感待真机验收。 |

![三张概念样张的 iPhone 模拟器实拍](SPRINT_003_C_CARDS.jpg)

## 线上数据与验收边界

2026-12-07，真实 `GET /v1/ios/drop-events?limit=100&preserve_null_team=true` 返回 HTTP 200、正文 `[]`、ETag `"ca10a0e99cef02621e32ff67f5005557"`。携带该 ETag 重读获得 HTTP 304。规范索引返回 1 个空页。2026-12-08 再次读取非赛事投影仍为 HTTP 200、0 条记录。[线上 iOS 投影](https://paddock-api.vercel.app/v1/ios/drop-events?limit=100&non_race_only=true&preserve_null_team=true)

当前仍缺一条已发布的真实非赛事活动。待有记录时，在 iPhone 上核对来源、官方预约页、时间地点，完成加入行程与到场领卡验证。模拟器的观赛夜使用独立的环回 HTTPS 测试服务；它没有写入线上服务或真实用户的到场历史。验收状态为客户端交付，真实活动端到端与真机体验待验。

## 构建与自动化

最终交付提交为 `dc72714`。2026-12-08 在新 macOS runner 上重跑相同代码，20 项数据测试、12 项 iOS 界面测试全部通过，整项工作流成功。09:05（台北时间）Safari 预约页收到 HTTP 200，测试服务同时留下请求回执。线上只读检查得到 1 个空分页与 0 条投影记录。[最终 CI 与产物](https://github.com/lucaschang2021/Paddock/actions/runs/47953589330/attempts/2)

最终 IPA 为 14,919,691 字节，已核验 ZIP 完整性、包标识 `app.paddock.ios` 和最低 iOS 26.0。SHA-256 为 `894c2c2c78f9b6bd86df0e8ec036217d0712820427dfb2f112559ba631c6a7d4`。该真机包需要个人签名。[最终 iPhone 安装包](https://github.com/lucaschang2021/Paddock/actions/runs/47953589330/artifacts/16121344642)

### 复验过程

在 `dc72714` 的首轮复验中，Safari 显示了测试页面正文，2026-12-08 08:42（台北时间）环回服务记录 `GET /booking/watch-party HTTP/1.1`、HTTP 200。三张样张测试通过。本轮 12 项 UI 测试中 11 项通过，旧精选卡回归在启动时因 XCTest 未能终止上一应用进程失败。[该次记录](https://github.com/lucaschang2021/Paddock/actions/runs/47953589330/attempts/1)

客户端实现提交为 `4e073dd`、`05c3f7e`。首次对 `05c3f7e` 执行的 20 项数据测试及 12 项 UI 测试全部通过。CI 的额外预约访问回执缺失，整次工作流标记失败。录像显示 Safari 打开后测试在页面加载前切回了 Paddock。提交 `dc72714` 增加页面正文等待，并要求截图时卡面底部完整进入可视区域。[首次运行](https://github.com/lucaschang2021/Paddock/actions/runs/47822918274)


