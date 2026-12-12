# Paddock 全栈独立审计与升级计划

2026-12-12 · 台北时间 · 范围为 Paddock、FlowTracer 的有关分支和公开 API。线上只读，本轮没有生产回填、改表、重启任务、合并、付费服务或对外派单。

## 交付判断

**可以继续本地产品验证。暂缓对外宣称实时发现和正式发卡已打通。** 线上有可读接口，检查时只有一个启用来源，最近一次接收成功距晚间复核已超过五天，公开活动为零。Muse 日报显示 12 月 11 日仍在抓取，2 场活动等待投递。应先统一接收契约，打通投递与回执。现在增加队列、第二套事件主库或升级生产契约，均不能解释丢失的心跳。

| 阶段 | 当前证据 | 仍缺什么 |
|---|---|---|
| 社交发现 | 只读查看 Muse 的 Paddock 监控会话、每日生产报告、生产者契约及真实活动文件 | 读取生产 outbox 的实际投递结果，独立核实受限的原帖内容 |
| 投递与归并 | 在本机由真实 Muse 发送代码通过 HTTP 写入隔离的 PostgreSQL 16.16，得到 applied 和 UUID，重复扫描没有重复发布 | 线上同一条非测试 observation 的回执，待审记录须等复核 |
| 已发布 | 本机列表、详情、来源和版本一致，条件 GET 返回 304。第二个测试库 8 条来源记录形成 7 场活动 | 生产列表和详情同时存在目标活动，来源、原帖和版本一致 |
| iOS 与收藏 | 以本机导出的同一 JSON 做 Swift 和模拟器的 HTTPS 回放，沿用现有客户端与个人记录路径 | 使用真实 Muse UUID 验收线上读回，真机旋转、耗电、弱网和签名安装 |
| 纪念卡 | 新增 4 场样例、1 场历史活动和 1 场 Muse 活动独立原画、排版与反光版。已发行记录优先读冻结稿 | 未登记的新活动仍用程序版。正式逐场设计需要素材、版号和审稿，见下文 |

### 审计边界与分支

盘点本地工作树、Git 引用和历史、远端分支、架构文档、运行脚本与测试结果。按源代码、契约、配置和文档类型扫描目录并聚焦阅读发布、采集、数据、测试和客户端路径。文件数含资源，不把清点文件算作逐行复审。未进入私有云控制台，未读生产数据库、密钥或个人相册，未重新验收 FlowTracer 的无关业务。

| 工作树 | 基线与作用 |
|---|---|
| D:/Paddock | codex/sprint-002-ios @ 0b8474c，74 个已跟踪文件。这里有原有未提交工作。main @ f3a4052 也不代表最新客户端 |
| D:/Paddock/.worktrees/live-experience | codex/live-experience-phase1 @ 285bbc3 → [codex/memory-slab-editions @ 606141c](https://github.com/lucaschang2021/Paddock/commit/606141c160bfb56d4fc84f0c955851be04fd2fa8)，经 7327bd1 和 87661d0 两轮回归。只推此 iOS 独立分支 |
| D:/Paddock/.worktrees/sprint-003-1-muse | f9f94d2 → 56a2083 → 8980ca6 → b575803 → bcac958，148 个基线文件。新分支 codex/muse-readback 仅留本地，后端代码为 e490b9f |
| D:/Paddock/.worktrees/sprint-003a-receiver | 同一基点 bcac958，有其他 Agent 在改 intelligence、模型、schema、通知和 0004 等。没有修改这棵工作树或接手这些文件 |
| D:/FlowTracer | feat/vercel-zero-card @ 7c5c043，2181 个文件。CURRENT-GATE 的其他交付状态不等于 Paddock 验收 |
| D:/FlowTracer-wt/paddock-sprint-001 | feat/paddock-event-radar-v1 @ 7e6acf6，2176 个文件。相对 origin/main 分叉点只增加领域映射及其测试。未改 FlowTracer |

### 线上快照

2026-12-12 12:29 台北时间，只读 GET。19:40 再次以匿名 GET 核对，仍为 0003、24 小时 0 次、公开 0 场、同一过期心跳且健康标记未变。接口内容可能在报告后改变。

- [Paddock readiness](https://paddock-api.vercel.app/health/ready) 返回 200、1.2.0、数据库正常、迁移 0003_producer_tokens。[部署契约](https://paddock-api.vercel.app/openapi.json) 有 observations 与 producer-runs，无 producer/events 系列。003a 工作树的 v1.3 文档及 0004 暂作提案，未见对应的三条路由在该接收端实现。
- [活动首页](https://paddock-api.vercel.app/v1/events?limit=100) 是空列表，next_cursor 为 null。[来源](https://paddock-api.vercel.app/v1/sources) 只见 muse-instagram-cloud 启用。[调度健康](https://paddock-api.vercel.app/v1/scheduler/health) 显示 healthy，last_success_at 为 12 月 7 日 16:11:26 台北时间，预定下一次 17:11，轮询周期 3600 秒，过去 24 小时运行 0 次、发现计数 0、告警为空。可判定心跳缺失，无法由此区分任务停用、鉴权错误、来源受限或上报失败。
- [FlowTracer readiness](https://flowtracer-beta.vercel.app/api/v1/health/ready) 返回 200，数据库与 Redis 可用。未见向 Paddock 持续送达的外部证据。[历史 Muse 指南](muse-cloud-integration-guide.md) 提到已清理的合成测试，不能用来证明真实活动留存。

### Muse 的新证据改变了故障定位

[项目监控会话](https://muse.ai/thread/c06fa741-3d50-4548-aa22-b8a74b65b62b) 的 12 月 11 日 UTC 日报记载，两个账号有 24 次轮询、1 次唤醒、86 条新帖、2 个候选和 2 场待投递活动。日报属于生产者自报，已看到独立的活动文件，未访问生产 SQLite 或触发任何任务。两端的观测并不矛盾，采集可以继续，接收方同时收不到心跳。不能把这次故障归因于抓取任务停摆。

[Paddock 的 Muse 侧契约](https://muse.ai/library/files?file=%2Fworkspace%2Fpaddock%2Fpaddock-producer-contract-v1.md) 标注接收端待定。它与 Antigravity 正在开发的 003a 均写 paddock-event/1，却无法互相解码。用脱敏的 PETRONAS 字段、草案信封和临时生成的校验值在本机调用 003a 的 ProducerEventEnvelope.model_validate，出现 11 项校验错误。此次没有调用远端 API，也没有假冒 Muse 生成生产签名。

| Muse 实际格式 | 003a 接收端或现有 v1.2 | 决策建议 |
|---|---|---|
| event_id 跨帖子稳定，revision 为 fresh 或 revision | 草案要求整数。内容哈希判等，无法确定先后 | 用生产方稳定 ID 作为别名。保留交付顺序与核验时间，禁止把 revision 字符串硬转序号或按重试时间排序 |
| event_name、source_account、post_url、post_published_at | 草案要求 title、source_url，拒绝未声明字段 | 用一层显式映射并保留原始证据。授权来源从 token 绑定，不能接受用户自选 source_id |
| start_datetime、end_datetime、timezone，实际带时区偏移 | starts_at、ends_at、time_zone。缺少日级范围，某些时间只是场次 | 先识别整场与子场，再按当地日期核对。缺少时刻时用日期，无法判定则待审 |
| confidence 为 medium、verification_status 为 verified 或 unverified | 草案 confidence 要求浮点。v1.2 不表达这个级别 | 保留标签，不造小数。缺乏复核时停止自动发布，Stories 证据需补持久链接或官方佐证 |
| 草案期望 200，交付成功才推进队列 | v1.2 observations 和 producer-runs 返回 202，前者还可能 needs_review | 在发送适配器持久化 observation_id 与 review_task_id。确认已收与确认已公开分开，核实回执后再推进对应水位 |

**推荐先在隔离环境将 Muse 侧快照映射到现有 v1.2**，成本是一处可测试的适配和一个独立的按周期心跳。若必须支持第三方批处理、跨来源撤销和生产方单调序号，再为新接口另定版本。未迁移 0004，未改 003a。不能直接把现有 outbox 指向线上 observations。

## 问题优先级和处理

| 级别 | 证据和影响 | 已做或建议 |
|---|---|---|
| P0 | 接收端唯一生产来源的心跳过期仍报健康，客户端空页亦能通过既有测试 | 本地按来源周期重新计算状态，超过两周期或从未成功则降级，暂停、退避或跳过不冒充正常。另设指定 UUID 的生产验收，尚未上线 |
| P0 | 原测试配置可继承业务 DSN，夹具运行 TRUNCATE CASCADE 及迁移降级 | 已移除回退，只接受显式、无参数、库名以 _test 结尾的 PostgreSQL 测试连接。HTTP 回放还限定 127.0.0.1/paddock_staging_test。仍须用独立角色隔离权限。[PostgreSQL 的 CASCADE 范围](https://www.postgresql.org/docs/16/sql-truncate.html) |
| P0 | 调度器读取可由生产方写入的 checkpoint 作为抓取地址并跟随重定向，外部推送源还可被本地轮询 | 已保护地址和缓存校验字段，精确校验已登记 HTTPS 主机和端口，关闭重定向，排除 Muse 推送源。出网 DNS、响应大小、网络出口限制仍应由采集层统一执行。[OWASP 对重定向与允许列表的建议](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html) |
| P0 | 同一帖子按 10 点开放、12 点售罄、11 点开放的到达顺序，修复前错误回到开放第 3 版 | 已按来源及别名锁住投递，检查含未升版证据在内的更新时间。回归保留售罄第 2 版且只有创建与售罄两次通知。跨别名同刻冲突仍需策略 |
| P0 上线前 | intelligence.resolve_observation 默认 authoritative_first_party 为真，调用链没有按来源传信任等级。第五级来源遇到无候选项也能直接发布，提取层 requires_review 未形成强制门槛 | 回放保留现状以重现行为。建议社交单源先待审，官方背书或人工批准再发布，阻止低可信证据直接取消活动。与 003a 共同决策后实施 |
| P1 | Muse 的包级导入在只有标准库的环境会因抓取依赖失败。HTTP 202 可能只是进入审核。超时重启后时间变化会破坏重试一致性 | 已按需加载依赖，校验回执状态及对应 UUID，待审与已发布分开。SQLite 持久化投递尝试，重试复用原字段，同一状态在另一个版本后再次出现会拿到新键。未据此推断云故障根因 |
| P1 | 默认 run_scheduler 只建 DefaultHttpSourceHandler，缺少验证脚本中的事件解析接线。Vercel 配置提供 API，未见常驻抓取。FlowTracer 同名领域文件只定义函数 | 保留一个官方站采集执行者。先用已有 SafeFetcher 接入一个允许来源，完整证明转发和续跑，再扩源。Muse 专注社交 |
| P1 | 同城市、类别、相邻三天等条件可以产生单个候选，没有明确的主办方或主题相似度下限。系列巡展、同店多场、中文别名容易错并 | 保留强别名。跨源加入场次、场馆、主办与原始链接证据，弱匹配进审核。已将三天候选窗口提前到 SQL，同时保留无日期记录和精确别名改期 |
| P1 | 任务时间混用真实时钟，迟来的心跳覆盖新检查点，空扫描被算成 HTTP 304 | 已以单调耗时完成本轮时间计算，按源串行更新，拒绝超前超过五分钟的活动观测或报告，迟到只留审计。304 指标按实际有命中的运行占比计算，非请求级命中率 |
| P1 | 默认冷启动迁移与共享数据库耦合。restore_postgres 使用清理选项，校验和可选，版本表未明确 paddock schema | 生产迁移、恢复或分库须单独审议。先在全新隔离库演练并验证 UUID、修订数、外键、来源、通知及旁路 schema 未动 |
| P2 | 旧报告把来源快照、耗时与离线准确率并列。样本 7/7 和瞬时六个探针都不支持七天在线承诺 | 将发现延迟定义为来源首次公开至入库可见，缺发布时刻单列。独立记录轮询耗时、HTTP 可用率、逐来源新鲜度及人工标注的召回和误合并率 |

主要证据路径均相对上述工作树。后端见 [service](../../backend/paddock_service/service.py)、[intelligence](../../backend/paddock_service/intelligence.py)、[scheduler](../../backend/paddock_service/scheduler.py)、[Muse 客户端](../../backend/acquirers/instagram/muse_cloud_client.py)、[测试隔离](../../backend/tests/conftest.py)、[Day-0 原报告](seven-day-validation-report.md)。FlowTracer 见 backend/app/domains/paddock_event_radar.py、backend/app/tasks/acquisition.py、backend/app/services/safe_fetcher.py。iOS 见 Paddock/Domain/HTTPFlowTracerClient.swift、KeepsakePrint.swift、Paddock/UI/StudioPrint.swift、StudioFace.swift、PosterFoil.metal 及 MemoryArchive.swift。

## 如何复核这次联调

### 证据分层

1. [原 Phase 1 工作流](https://github.com/lucaschang2021/Paddock/actions/runs/48559402008) 的提交是 285bbc3143b3e176f2f928e860ec21927bfdecd1。日志中 Swift 22 项、UI 15 项，均零失败。日志也写明 `Canonical pages: 1, published events: 0`。旧 PublishedReaderTests 对空集合使用 allSatisfy，只有存在第一条时才读详情，UI 也接受空页面。37 项确实通过，其覆盖范围允许没有活动。
2. 本地采用 [留存证据](sources/sprint-002-non-race-captures.json) 中 12 月 1 日采集的 [McLaren Racing Club Member Day 来源](https://www.mclaren.com/racing/mclaren-racing-club/2026/mclaren-hq-events/)。片段有标题、11 月 15 日、售罄及嘉宾文字。去除缺乏证据的 10 点至 17 点、公告时间和坐标。Woking 地点与类别沿用历史提取器，未独立确认。回放仅转发选定字段，不拿活动介绍页充当可购买链接。其他来源中的硬编码也需逐字段复核。
3. [回放测试](../../backend/tests/test_muse_readback.py) 以 muse-local-replay 标识调用 MuseCloudClient.sync_cycle → 本机 Uvicorn → PostgreSQL → applied → 再启动发送方复扫 → 心跳、列表、详情和缓存校验。交给 iOS 的那一次 event_id 为 `e07b30cd-0dd7-48f1-b09f-594e29eef39b`，revision 1。导出文件与 iOS 测试夹具 SHA-256 相同，为 `01c52445256dbb614b600d1ce17670279129aa91833ca5d3b06e66e1dfefc96c`。每次从新库导出时 UUID 会重新生成。
4. macOS 工作流以本地 HTTPS 服务器提供上述 JSON 和等值详情。HTTPFlowTracerClient 使用真实网络解码，UI 测试进入详情、在测试中标记参加、保存、进入收藏墙并检查卡面。Windows 与 GitHub 运行器之间传递的是测试数据文件，未搭建跨网直连。该测试不代表用户本人参加了活动。
5. [第一轮 iOS 工作流](https://github.com/lucaschang2021/Paddock/actions/runs/48932303684) 对应 7327bd1039beb259528a1d342b723c5aa2607389。24 项逻辑和 16 项界面测试通过。截图暴露出 11 月活动会默认保存到 12 月的补录错误。已按举办地日期生成可编辑的建议时间，不修改已有记录。只有日期时取当地中午作为编辑初值，进行中的活动取现在，不对外声称具体开场时间。[第二轮回归](https://github.com/lucaschang2021/Paddock/actions/runs/48935091556) 对应 87661d0，25 项逻辑与 16 项 UI 全部通过，新增 11 月归档和界面日期断言。[最新候选版](https://github.com/lucaschang2021/Paddock/actions/runs/48969455472) 对应 606141c。Xcode 26.5 完成 26 项逻辑和 17 项 UI 测试，合计 43 项零失败。包含吉隆坡与 Woking 发卡、本机样例隔离、月度回顾和年度年鉴。运行中的公开探针仍为 1 页 0 场。构建包压缩校验通过，Bundle ID 为 app.paddock.ios，最低 iOS 26.0，含 Assets.car 及 default.metallib。最新版 IPA 为 27,833,210 字节，SHA-256 为 `6281e13a02c1546c1883d33d4392e3c6bc9885e56255e96c27f4b1a1f194e922`。IPA 需自行签名，未在实体设备运行。
6. Windows 本机 PostgreSQL 16.16、Python 3.13。后端主套件 **93 通过**，另库 [HTTP 回放](../../backend/scripts/run_local_readback.py) **5 通过**，FlowTracer 的 test_paddock_event_radar.py **9 通过**。17 个改动的 Python 源文件通过 Ruff 和 mypy strict。137 条第三方弃用警告来自 Starlette TestClient 及 lxml。最初有本地服务缺失、时钟混用、测试数据库连接数不足和压测波动。终测使用独立服务、100 个可用数据库连接和回环测试服务器 64 的监听队列，未放宽 3 倍断言。30 源、模拟 250 ms 延时的回环测试不能证明公网性能或百倍提升。

### 截图复核

Woking 补录后保存页为 2026-11-15，吉隆坡卡显示 12 月 11–13 日、个人到场日为 12 月 12 日。吉隆坡保存弹层上方露出的底层详情文字在截图中与系统状态栏重叠，卡面和操作未被遮挡。下一次界面迭代要复查详情滚动到不同位置时的安全区和遮罩，及真机大字号下的呈现。图册来自模拟器截图，光照切换并不代表实际陀螺仪已经验证。

### 真实 Muse 候选与本地发布

本轮只读提取了两份 Muse 文件的项目字段，未复制私有分析文字和已认证会话。项目原始文件在 Muse 的 workspace/paddock 下。采集端没有收到实际的远端投递确认，也没有将队列改为 sent。

- [吉隆坡修订](https://muse.ai/library/files?file=%2Fworkspace%2Fpaddock%2Flive-event-18135530206876129.json) 标记为 verified、medium。Instagram 原文未能独立重读。[主办方活动页](https://www.mymesra.com.my/promotions/fromtracktoyou/) 确认 2026 年 12 月 11 至 13 日、Plaza PETRONAS，部分环节需通行证。将 10 点视为其中一个场次，整场保留当地日期和 Asia/Kuala_Lumpur，starts_at、ends_at、购票按钮留空。不把历史兑换信息转换成当前可订状态。
- 经 [离线映射](../../backend/scripts/prepare_muse_replay.py) 和本机真实 HTTP 投递，获得 applied 回执，UUID 为 **13322306-4be4-470f-8317-c79e59a38888**、第 1 版。详情等于列表行，来源原帖和 UUID 匹配，重启复扫、心跳、ETag 已验证。对比 iOS 的 klcc.json，只有 sources 和 last_verified_at 替换成公开官网及本次核对时间。活动事实与本地事件 UUID 保持一致。GitHub 只运行脱敏后的公开读取测试。
- [Derry 修订](https://muse.ai/library/files?file=%2Fworkspace%2Fpaddock%2Flive-event-18170997442422298.json) 标记为 unverified，来源为短时 Story，booking_status 也有 v1.2 不认识的 not_applicable。预处理返回 needs_review 和退出码 2，没有生成投递文件，也没有创建线上或本地数据库审核任务。不能为提升活动数量直接上线。
- 这是经人工审阅的文件回放。输入是从实际字段整理出的独立快照，未接收真正的网络信封，未验证生产哈希和发送端的持久化水位。v1.2 本体的低可信自动发布风险仍在。

### 本地复现

[后端 README](../../backend/README.md) 给出两套独立数据库及命令。测试库会重置数据，不能使用开发共享库。以 backend 为工作目录。未提供候选时，导出入口的回归使用明确标记的合成数据。

- 复核官网历史样本时运行 `python -m pytest tests/test_muse_readback.py::test_muse_to_public_reader`。可将 PADDOCK_EXPORT_REPLAY 指向一个不存在的文件。
- 处理 Muse 文件先执行 `python -m scripts.prepare_muse_replay snapshot.json --review review.json --output candidate.json`。snapshot 仅收脱敏活动字段，需有跨帖稳定 event_id。review 包含 event_id、post_url、announcement、first_day、last_day、time_scope 和可选 booking_status。time_scope 使用 session_only 或 whole_event。字段定义和反例见 [回归测试](../../backend/tests/test_prepare_muse_replay.py)。不支持或缺乏核验的输入不可交由下一步。
- 复核后续真实候选时，使用 PADDOCK_REDACTED_CANDIDATE 指向工作树外一份不超过 64 KiB 的脱敏 JSON。字段为 post_id、account_handle、permalink、observed_at 与 facts。时间须含时区，原帖须为无跟踪参数的 HTTPS Instagram 帖子链接。facts 采用 FactsIn 与 MuseEventPayload 共有字段，至少包含 kind、activity_category、title，未知时间和价格留空。严禁包含令牌、Cookie、个人私信或原始抓取包。
- 设 PADDOCK_EXPORT_CANDIDATE 指向另一个尚不存在的文件，运行 `python -m pytest tests/test_muse_readback.py::test_local_muse_export`。发送地址固定为系统分配的回环端口，输出用于人工核对。来源事实不能由测试程序为其真实性背书。
- 在已授权的线上周期中保留 source_id、run_id、observation_id、state、event_id 或 review_task_id 及时间，不记录 Authorization。若 needs_review，先处理冲突并取得最终 event_id。待审、来源请求成功、空扫描和重复命中都不能计作新发布。
- 取得 applied 回执后，运行仅发 GET 的 [公开检查](../../backend/scripts/check_muse_publication.py) `python scripts/check_muse_publication.py --event-id <event_uuid> --source-url <permalink>`。脚本检查两周期内成功、最多 100 页、列表及详情的 UUID、来源与链接、版次、状态、标题、日期和时区。它不会请求 Instagram，需另外对照受信回执。
- 在 macOS 以 PADDOCK_READONLY_SMOKE_URL 指向 Paddock 根地址并设置 PADDOCK_EXPECTED_MUSE_UUID，再执行 `swift test --filter PublishedReaderTests`。必须是有 Muse 来源、非赛事、非样例的同一活动，并登记专属卡版。现有工作流只传根地址，不能替代这个指定 UUID 的发布检查。随后在目标设备核对已结束、已参加、可发卡、离线再开、归入正确月份和年度。未来活动仅先验证阅读与计划，不能提前代用户确认参加。

## 产品和技术取舍

**保留** SwiftUI、Observation、SwiftData、原生玻璃与缩放、FlowTracerClient 协议、按来源隔离的缓存、分页及 ETag。服务端保留 FastAPI、PostgreSQL、原始 observation、稳定 canonical UUID、别名、不可变修订和通知。生产先沿用 1.2。FlowTracer 只负责获准的官方站点或订阅源，Muse 负责社交候选，Paddock 独占发布决策。

**优化** 批量加载候选与归因、只在检视时开启反光、相册缩略图按需解码、活动原时区分章。给已发布记录显示来源与最后核验时间，过期缓存显式提示，空数据保留真实空态和单独样例入口。按来源统计扫描、合格候选、待审、去重、应用、可读与最终制卡，分别记录成本和失败原因。

**重构** 将采集、审阅和发布分离。每条事实保留证据、解析器版本、发布时间、观察时间和时区。多模态结果缺少关键字段时进入复核。选择确定性规则处理强标识和冲突，疑难样本再用模型。保留审阅决定与可重放历史，避免仅凭最高观测时间推导人工核验。为推送来源增加显式执行模式，替代目前按 Muse 来源名排除的临时做法。

**计划移除** 第二套可写归并逻辑、未经证实的默认时间和售票地址、长期宽权限旧摘要认证、由 Web 请求触发的生产 DDL。先清点调用方并跑兼容回归，再逐步退役。保留旧卡、旧修订和 v1.1 读取兼容，未删任何线上对象。

### Memory Slab 作为长期收藏品

| 版别 | 视觉与排版方向 | 绑定证据 |
|---|---|---|
| Silver Arrows | 冷银与薄荷绿，斜体大字，留出车身流线 | 样例 UUID、海报与样例标识 |
| Team Issue | 队服纺织细节与右对齐的重黑体，像服装目录 | 同上，独立的服饰原画 |
| Pit Stop Café | 暖纸色、咖啡与衬线斜体，保留左侧菜单式留白 | 同上，独立的咖啡原画 |
| Monza | 暖红夜场、右上角 TIFOSI 与看台氛围 | 同上，独立的观赛原画 |
| Woking | 木瓜橙、总部建筑与湖面，左侧会员日标题和当地日期 | 官网链接、车队、活动类别、标题和当地日同时匹配 |
| Kuala Lumpur | 双塔、热带棕叶、日轮与街道赛车，右侧斜体字，反光沿塔尖与日轮扫过 | 车迷活动类别、主办方、标题、KLCC 场地、三天日期、官网声明与非空来源 |

每张新版独立使用图片、布局、字体、颜色与 Metal 反光参数。发行时随个人记录保存设计与编号，旧版沿用原构图，样张不进入真实收藏。资产名只追加版本，不覆写既有母版。没有原画的活动使用七类主题及 UUID 轮廓生成临时构图，避免错套其他活动图。**程序构图不计入逐场原创覆盖率**。正式精选收录目标为每场都有审过的独立稿。本次专门设计 6 张，不包含另一路多来源技术验收中的其余活动。

建议让未完稿的活动先保留参加记录，待审批后由用户确认领取专属版本。该变更影响领卡时机，本轮保留现有即时领卡。后续按活动提交主题证据、主视觉及授权信息、裁切安全区、文字层、独立反光遮罩、不可变版号和校验摘要。首批六张源图片约 15.6 MB。若长期增加，先测包体、内存和照片解码负担，再考虑有签名且可离线保留的分版资源。不能让远端下架导致旧卡无法显示。

月度回顾与年度年鉴以同一份本地参加记录为依据。现有按月、跨年、样例隔离、重开离线和撤销路径保留。下一步月刊按个人选片与短记编排，年鉴以十二个月的索引进入当月，空月份不虚构故事。封面只复用已拥有卡的母版，照片和文字默认保留在设备。验收覆盖跨时区午夜、跨年、撤销后重建、低存储、旧版卡冻结、超大字体、减少动态效果及无传感器。

## 实施顺序与 Antigravity 独立工作包

先完成现有 v1.2 读写链路，然后恢复来源，再决定是否引入新契约。下列均为建议，未向其他 Agent 发送任务，也没有改动其进行中的文件。

| 顺序与责任 | 输入和可独立交付的范围 | 可测验收条件 |
|---|---|---|
| A · Antigravity 运维配合 Muse | 找到已授权的任务、最后一次执行及错误类型，核对运行环境、持久化目录与 token 到期状态。仅交脱敏记录。一个来源、一个环境、一个写者各自使用独立 SQLite 文件 | 在隔离环境连续两个周期成功，含一次零新增、一次真实候选，模拟确认丢失后只生成一个事件。没有有效许可时停留在离线导出 |
| B · Antigravity 数据质量 | 先独立交付多语种标注集和决策表，覆盖同城多场、改期、跨年、帖子修改、OCR 缺年、取消冲突和场地别名。标注与代码分离 | 所有已标注强负例不得误合并，弱来源不得独立取消或创建未核实的正式活动。输出误判明细，审阅员能追溯字段 |
| C · Antigravity / FlowTracer | 在产品分支实现一条官方来源适配器，复用 SafeFetcher 与已有抓取证据，仅向隔离端投递 v1.2。无数据库直写，不同时运行两套定时任务 | 同一来源相同内容重放、429、超时、进程重启、乱序时保留相同逻辑事件。记录 snapshot_id、raw_item_id、observation_id 和 event_id |
| D · Antigravity 可靠性 | 独立测试库模拟两 worker、租约过期、旧任务晚到和恢复中断。为租约结束写入加持有者及版本判断，失败计数用结构化结果，替代解析 decision_note 文本 | 旧持有者不能覆盖新检查点。断网恢复不重复通知。连续七天按来源留存周期、真实 304、积压和失败原因。恢复演练结果含实际 RPO 与 RTO |
| E · Antigravity 契约 | 在 003a 自有分支提交 OpenAPI、真实路由与 Swift 兼容差异表，以及 0004 升降级和回退演练报告。先不与本轮本地分支混合 | v1.2 生产者与旧客户端回归全绿。单条及批次部分失败幂等、权限隔离、UUID 和历史修订保持，明确为何需要 v1.3 后再决定 |
| F · iOS 与视觉 | 以真实回执建立每场活动的设计任务。对六个首批版号拍正面、斜面、背面和收藏缩略图，再以真实设备测功耗、色彩和动态字体 | 正式精选活动的逐场审稿率达到 100%，原画和样例不会串卡，离线重开和撤销符合预期。以 1、100、1000 条本地记录测滚动与内存 |

### 发布及回退条件

- **现在** 保持线上原状。两条独立分支分别验证。iOS 需保留当前冻结稿解码与资源，先用内部设备验收。回退时保留读新版记录的能力，不能把存量用户的照片和纪念卡清库重置。
- **下一个真实周期** 执行 A、B、C 的隔离验证。拿到一个可核查的真实来源和已复核证据后，依次看生产回执、列表、详情、指定 UUID 的 iOS 检查、原帖和卡稿。出现过期心跳、来源不符、错误合并或审核积压时暂停扩源，保持已有活动可读。
- **首周** 跟踪每个来源的计划周期、成功率、发布时间可用率、发现到发布延迟、重复率、待审年龄、每条有效发布成本以及 API p95。区分无新增与无运行。优先条件 GET、去重和按活跃期调整频率。小时轮询无法保证 15 分钟发现，关键开票窗口按来源预算单独加密轮询。
- **稳定后** 先评审 D、E 的验证结果，再决定生产迁移、鉴权收口、共享数据库隔离、资源远程化或新增基础设施。没有真实容量、延迟和成本数据前，不新增付费队列、搜索集群或逐条大模型调用。
