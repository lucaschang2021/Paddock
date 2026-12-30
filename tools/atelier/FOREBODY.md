# 2026 车鼻和座舱前缘复核

本次改动延续 Track 的坐标、悬架、轮轴与零件标识。实拍只约束可见轮廓。遮挡、光源、镜头和不同测试场次会影响判断，不能由这些资料推出车队私有 CAD 或合规认证。

## 三台展车的鼻锥

用本机的 `Grid/Forebody/Noses.html` 并排查看实拍、赛道基线和展车修订。滑动分界线可直接比对模型，打开描线可分别看固定机位和对齐鼻尖后的误差。截面图与实体共用同一组车身坐标，横截面等比绘制。来自私人照片的裁图和 Blender 相机背景仅留在本机。

| 车型 | 变动范围 | 参考限制 |
|---|---|---|
| R26 | 收圆鼻尖、增厚下颌、放宽肩部，重切前翼支座 | 照片 1 约束宽度和前端，保留赛道车的小进气口 |
| MAC-26 | 收紧端面两角，白色顶面过渡到更深的黑色下壳 | 照片 2 转正后读线，暗部不推断内构 |
| A526 | 调整鼻脊和鼻底，前轴上方收肩，重新配合两根支座、作动器外壳和锁扣 | 照片 3 的侧面只读上缘，5 和 6 分别复查俯角、低机位。4 仅拍到车尾，7 标有 A525 |

`车型-Planform.blend` 默认打开展车版。相邻的奇数、偶数场景分别是原件和修订件。对照图使用相同灯光、相机、采样和曝光，彩色校样添加同一对漫射补光灯。斑马纹和线框在原网格上覆盖检查材质。`车型-Planform.step` 是局部装配，在 `Build-STEP.cmd` 选择相应车型和版本可生成整车。整车只占用一个滚动导出位。

`NoseFilm.blend` 链接三台修订车，10 个场景分别对应照片 1、2、5、6 和三台车的侧面、斜侧面。每辆车的不同视角共用一套材质。节点组沿新截面调整四环、盾标、蓝粉交界和露碳下缘。保留原车号、赞助贴图和漆面底层。对照页的“只看结构”固定原印刷，“只看漆线”固定修订网格。两种切换都沿用原机位和灯光。

A526 局部套件含 20 个零件，装入整车时另用两只护套的原始毛坯配合新支架重切内孔。外部曲面不变，内孔以新支架为工具体。展车的完整验证包括 23 组局部配合和这 2 组新增接口。赛道车仍使用原护套，两个版本不可混装。

`forebody_planform_review.py` 的 `lofts` 阶段直接交换曲面控制点的宽度轴和高度轴，独立计算俯视包络，逐站检查它与侧面读出的坐标和截面尺寸一致。网页可直接在两种视图上拖动。使用 `publish` 生成核验后的本地页面，`verify` 重算后按字节比对。运行 `forebody-noses-check.cjs <Noses.html> --print` 检查三辆车共 19 组同机位对照，加入模拟器截图后改用 `--metal` 检查 22 组。

实时视图默认选择赛道版。R26 的另一套侧箱和展车鼻锥分别连接原车，两个选项不能叠加。三个 `-Nose.fit` 文件分别以 105、109、110 标识 A526、R26、MAC-26。安装时先检查 6 个原始数据流，再核对解包后的网格和光照数据。未经更换的顶点坐标、法线和材质与原版逐项相同。为保留旧网格拓扑，A526 尾翼上的两个原始采样点沿用原来的量化位置。

### 复查顺序

1. 先在 `forebody_planform_fit.py` 中运行 `test`，再用 `publish`、`verify` 处理三车的独立组件。脚本接收工程目录、动作、车型代码。A526 的左右锁扣按各自曲面法线定位，座孔、套环和螺钉承面独立切配。
2. 用 `forebody_planform_proof.py` 对比参考照片，在动作与车型列表之间传入本机照片目录。固定机位用前后轮、Halo、车顶相机和前翼拟合。局部误差只允许轮廓在纵向平移至鼻尖对齐。侧照按鼻尖和轮心定位，再以后三处读点校准高度。
3. `forebody_planform_packet.py` 生成临时网格。`forebody_planform_studio.py` 在 Blender 中绑定、保存并重开检查。`forebody_planform_join.py` 以 `audit` 逐车装配和回读整车。赛道基线独立保留。
4. `forebody_planform_study.py` 接收工程目录、固定工作目录、图像级别、设备、机位组和车型列表。每对图复用两个临时帧，核对签名后转为并排 WebP。`forebody_planform_review.py` 用 `lofts`、`publish`、`verify` 生成和核对本机审图页。
5. `forebody_planform_coat.py` 用 `probe CPU first MAC-26 A526 R26` 查材质和场景引用，`publish` 与 `verify` 负责装配和重开，`print OPTIX all MAC-26 A526 R26` 逐张对照基础曝光。图像只另存新涂层的一幅。三种渲染器由 `forebody_planform_lacquer.py` 共用一组车身坐标。实时着色器用车队行号加 0.125 选择展车，车队行号加 0.25 仅供 R26 的巴林侧箱使用，二者不叠加。
6. `forebody_planform_drive.py` 的 `publish` 和 `verify` 检查手机与离线 WebGL 共用的车辆差分数据。用 `forebody_planform_phone.py` 核对模拟器截图，用 `forebody-noses-check.cjs` 核对审图页。照片投影误差、网格压缩误差、STEP 回读误差分别报告。

## 当前交付

- 在 `Grid/Forebody` 打开 `车型-Surface.blend`。四个涂装场景与一套白模共用校验过的修订件。早期的 Assembly、Studio、Finish 工程和基础 GLB 分别记录各自阶段。单独载入基础 GLB 会缺少后续的局部精修。
- `Checks/车型-Complete.json` 列出整车的实际装配顺序与源文件。运行 `Build-STEP.cmd` 选择车型，在共享目录中生成一个毫米制的 `exchange/Installed.step`。每次只轮换一份合装件。若使用者编辑过现有文件，导出程序会保护该版本。
- 使用同一组外形参数和已签收的零件，分别检查 CAD、显示网格与移动渲染。A526 的 `-Datum.step` 包含 27 项修订。`-Fairing.step` 记录各车弓梁前罩的过渡。核实摄影版本须读取 Surface 的最新记录。
- 原始照片、可编辑场景、CAD 实体与检测图留在本地。仓库包含参数化代码、应用资源和对应检验程序。

### 三种查看方式

1. 在 `Lineup.blend` 中选车。A 为隐藏前轮和悬架遮挡件的鼻锥与 Halo，B 是完整白模，C 是赛道涂装。各场景链接原件，装车检查以完整模型为准。
2. 在 `Detail.html` 里先看同机位实拍，再看白模、反射条纹与线框。`Eleven` 给出整车比例，`ArcStudy` 区分轮心与轮胎外缘两种标定，`Terminal` 补看鼻尖开口，`Crest` 检查 Halo 上方的空气间隙，`Inlets` 配对 22 个实拍机位。
3. 在手机资源上用 `forebody_installed_bridge.py` 检查前部可见轮廓。对照 `InstalledSections.json` 中的 CAD 截面。`InstalledHeads.json` 记录横梁、天线尖、镜窗和根部入座。`forebody_camera_identity.py` 将相机识别色的摄影场次与展厅车号分开检查，并核对 WebGL 和 Metal 的选色。

## 早期阶段文件

- `Grid/Forebody/*-Assembly.blend` 是独立可编辑白模。场景单位为米，界面按毫米显示。第 1 至 25 帧检查翼片运动。
- `Grid/Forebody/Interfaces.blend` 链接 11 台白模，用于局部配合检查。第 26 帧显示切配部位，装配前后的实体可单独检查。
- 同目录下的 `*-Studio.blend` 引用 Grid 原有场景并存放精修网格、局部材质和仪器。保留 Grid 的目录关系与相对链接。侧照和斜前照各按对应试车场次匹配 T-Cam 色带，旋转展车沿用主涂装。
- `*.step` 使用毫米和 Z 向上，保留装配树与配合面。GLB 使用米和 Y 向上，含五种涂装。内部切配以 STEP 和 Interfaces 为准。GLB、原生模型与独立白模采用外观展示所需网格。
- `audit_report.md`、`Iterations.md` 与 `Checks/` 记录实拍偏差、修订、装配和曲面检查。原始照片、Blender 场景库、校样、STEP 与 GLB 在本地工作区单独保存。仓库提供参数模型和原生展厅资源。

## 外形与装配

`ATELIER_SERIES=track` 调用 `forebody_mould.py`。当前选择为 `ATELIER_FOREBODY=equipped`、`ATELIER_SECTION_PASS=fitted`、`ATELIER_RETURN=fitted`。仅对比回折片时将最后一项改为 `original`。对比局部调整前的截面使用 `ATELIER_SECTION_PASS=first`。保留上一版白模与有涂装工程的原始快照。任何场景换版前先留同盘快照，复查后清掉被替代的临时版本。

在仓库根目录使用已有 OCP 环境。以下命令依赖本地完整的 `$fore` 目录、当前生成的原生资源与检验记录。先核对工程分支和文件路径，再执行相应阶段。

```powershell
$env:ATELIER_SERIES = 'track'
$env:ATELIER_FOREBODY = 'equipped'
$env:ATELIER_SECTION_PASS = 'fitted'
$env:ATELIER_RETURN = 'fitted'
python -B tools/atelier/forebody_splines.py "$fore" W17
python -B tools/atelier/forebody_delivery.py "$fore" Dimensions --only W17
python -B tools/atelier/forebody_observations.py "$fore" W17
python -B tools/atelier/build.py --check-metal
```

`forebody_splines.py` 在读回的 STEP 中定位单体壳、Halo 和前支柱的真实 B 样条曲面，逐测站投影 128 个点，并用 1024 点复测外轮廓宽高和面积。全部 11 台一起运行会更新 `Checks/Splines.json`。这些数值衡量交付文件之间的一致性。对照实车时另查侧照、斜前照、稳定测线以及误差变大的位置。

`forebody_seats.py` 按装配标签切配固定件并复查配对间距。端板下缘调整额外核对未染色碳件、静态接触、25 个翼片位置和纹理流。重算遮蔽前以 `forebody_freeze.py` 记录保护区域，更新后核对位置、法线、材质和三角形索引。

## 本轮局部复核

1. `forebody_wheel_survey.py` 复测轮圈与轴心，胎面单独复查。保留原镜头，以便辨认相机偏差。限定车鼻和弓梁测点的脚本为 `forebody_side_trace.py`。
2. `forebody_fairing_pass.py` 校验圆角前后的五个场景。A526 再经 `forebody_datum_pass.py` 匹配鼻背、弓梁、支座和光学组件。各阶段均保留原场景和记录的同盘硬链接。脚本在暂存件重开核验后替换当前版本。
3. `forebody_datum_transfer.py` 复查贴花的展开误差与实拍落点。`forebody_datum_delta.py` 按零件清单对照更新前后的移动网格。位置、法线、材质及三角形索引逐项核对，遮蔽通道允许根据新外壳重算。
4. `forebody_secondary.py` 测量第二视角的 53 个车鼻点和 44 个弓梁点。镜头目标只用轮胎和能辨识的轮心，另试八组相机初值。可见轮廓与单独零件的最近点分开记录。报告内部使用宽 512 或 640 像素的坐标系，审图页还原为各自照片的原始像素。阿尔派与双机位复核共用铃鹿照片。
5. `forebody_step_join.py` 组装和回读实际 STEP 实体。使用 `--audit` 时只保留检查结果，避免同一整车多份落盘。读取正式清单时同时核对各输入文件摘要。

## 如何读最新校样

从 `latest/audit/Detail.html` 选车。先对照同一机位的实拍、原件、修订件，再用白模和反射纹分辨几何与材质。入口 `Grid/Forebody` 保留可编辑的装车工程，`Iterations.md` 记录撤销顺序，`audit_report.md` 按可见缺陷说明取舍。相机照片的像素误差仅在原图及其标定下有意义。

|区域|交付零件或脚本|检查方法|
|---|---|---|
|鼻尖与弓梁|`forebody_mounted_outline.py`、`forebody_installed_sections.py`|用已装配网格寻找视线碰到的第一个零件。成对量取鼻背与下缘、弓梁外缘与内缘，分别报告厚度偏差和中线偏差。遮挡、交界和不稳定列单列。另在实体上截取垂直剖面。|
|阿尔派鼻尖和前翼|新增 `Chin`、`Web`、`Spoon`、`Studs` 四套件|主翼仍靠原有脚位定位。用两处实拍复查鼻尖下缘、两支撑间的负空间、前缘伸出量及快拆座。锁座与头部在 STEP 和 Blender 上为真实几何，手机通过着色表示。|
|阿尔派日照校样|`forebody_solar_fit.py`、`forebody_solar_camera.py`、`forebody_solar_chart.py`|按实拍估计太阳方向，留两块独立的地面阴影作验证。两版使用同一车轮定位、太阳、补光和快门。试车轮圈和路面仅在成片时启用，日照估计不改写车漆。|
|Halo 截面|`forebody_crest_sections.py`、`forebody_reference_atlas.py`|在有上缘小翼的七车上沿弦向 11.5%、50%、88% 取截面。垂直间隙从安装后的实体求交。核对弓梁时同时看照片遮挡和贴花截断。|
|车顶与防滚架|威廉姆斯和法拉利 `Vanes`、法拉利 `Span`、阿斯顿马丁 `Flags`、小红牛 `Radius`|固定可复用的支承面，比较入口肩部与下沿、上下横件、翻折和纵向外伸。正前视应同时检查以车轮与车顶相机为基准的两组差异。|
|相机与光学件|奔驰 `Aerials`、奥迪 `Radio` 和 `Pickup`|逐根检查天线落座、入射视线和外露高度。机位遮挡时不能用同车另一场次的侧面代替。|
|场次选配|威廉姆斯 `Outrigger`、小红牛 `Casings`、哈斯与红牛 `SakhirStudy`|单侧、双侧外伸件和不同试车配置分别保存。两个外伸套件仅作为实拍对照选件，手机主车沿用常规装配。|
|迈凯伦与小红牛前翼|`MCL40-Bridge.step`、`VCARB-03-Struts.step`|迈凯伦核对两张照片的透空区。小红牛以鼻尖的椭圆孔配准两组相片，测双支腿之间的开口。两车均复查 25 个活动姿态与 101 个行程采样。|
|阿尔派车顶|`A526-Tower.step`、`forebody_tcam_finish.py`|保留鞍座，分别调整横梁、镜壳、上部天线。镜头周围是碳黑色，驾驶员识别色保留在端盖和横梁中央。|
|小红牛肩板|`VCARB-03-Service.step`、`forebody_service_pass.py`|在两块已切好 Halo 安装孔的肩板上加工接缝和快拆座。Blender 从 STEP 直接读取十个实体，保留原肩板的印刷坐标。手机显示封条、锁座、锁头和孔底的轻量网格，完整切口见 STEP 与白模。|
|哈斯与红牛侧箱|`VF-26-Inlet.step`、`RB22-Inlet.step`、`forebody_rb_register.py`|测进气口壁厚与扣件配合。在带漆成片上单独复查开口和红牛侧面的印刷边界，避免外壳对齐但图案变形。|
|奔驰机盖、两侧导流板|`W17-Mantle.step`、`forebody_step_join.py`|用奔驰俯视图核对机盖与银漆位置。各车轮后导流板的自由端、支架和紧固件随整车装回。|

`forebody_installed_bridge.py` 输出当前手机网格的投影复核，保留 `forebody_bridge_sight.py` 已签收的迈凯伦阶段测量。工作区会把原始版本及被替换的局部件保留在同盘 `shared/v1_baseline`。需要撤销时先核实当前版本、上一版本和记录的 SHA-256，再使用相应阶段的 `restore`。撤销几何后须重新生成安装清单、移动网格和受影响的媒体。

## 原生渲染与离线校验

- `build.py --metal-only` 由同一份曲面与漆面代码生成 Metal 库。`--check-metal` 核对源码。展厅以车队行号和版本作为着色器函数常量。换灯、旋转和换漆不需要重新编译。奥迪侧箱的 9.25 标记仍由每帧参数传入，使用 9 号画稿行。
- `AssemblyLoader` 在界面线程以外准备贴图、光线数据与着色器。模拟器和 iPhone 都使用原生绘制尺寸，支持时启用四重多重采样。模拟器一次只提交一帧，iPhone 最多允许两帧在途。XCTest 从 Metal 帧完成回调读取车型变更。
- `ATELIER_FIT_PY` 指向带 Pillow 的图片处理解释器。若 Blender 模块和 Pillow 分属两个既有环境，另设 `ATELIER_CAD_PY` 指向可导入 `bpy` 的解释器。后者运行同一套 `surface_deck` 和 `installed` 校验，仅返回装配和文件摘要。两者同环境时可省略第二项。

## 按照片分别核对车顶

- `forebody_photo_marks.py` 记录 22 个实拍窗口。以照片格子左上角为坐标原点，在横杆或端盖内取 42 × 16 像素，避开进气口、镜筒和背景。这些位置只用于核验颜色。几何比较沿用按车轮标定的机位。
- 基础 `RoofStudy` 齐备后，用 Blender 调用 `forebody_identity_exposure.py -- <Forebody> <latest> probe CPU` 核对新旧两组场景，再用 `print OPTIX` 更新第二组实拍识别色不同的八台车。脚本只改动内存中的横杆材料，镜筒和上方天线保持原样。重新生成基础对比图后也要重新做这一步。
- 检查 `forebody_camera_identity.py <latest> --final`，再运行 `forebody_reference_atlas.py roof <Forebody> <latest>` 更新车顶对照图。加 `--final --check` 核对存档。

## 可编辑的实拍叠图与内壁试件

1. 在有 Open CASCADE、Embree、NumPy、SciPy 和 Pillow 的既有环境运行 `forebody_ports.py <Forebody> <latest> probe`。新排样用 `publish`，已有排样用 `verify`，保留原装配。十个支座按 360 mm 间隔排列，装车时减去 `Checks/Ports.json` 中对应的 `offsetMM`。VCARB-03 缺少可靠的贯通孔依据，未增加试件。
2. 用 Blender 的无头模式执行 `forebody_matched.py -- <Forebody> <latest> test` 检查相对路径、图像、镜头、面选择及几何。只在首次建索引时使用 `publish`，随后用 `verify` 重新打开。原有文件存在时拒绝覆盖。保留本地参考图的使用范围，工程和其中的照片不进入应用包与仓库。
3. 选择车队和场景末尾的部位。A、B、C 是鼻尖、鼻根和 Halo 正侧，D 是车顶，E 至 G 是另一机位的鼻锥、Halo 和车顶。H 至 J 用于 FW48 单侧横件和 VCARB-03 双侧装配。K、L 用于 FW48 的两种日照。M 为原通道，N 为局部内壁试件。O、P 检查法拉利进气口左右两侧，各自采用原片的识别色。车手识别色由实拍当日决定，选装件的固定曝光使用 `forebody_identity_options.py`。
4. 在相机数据的背景图像中切换可见性或调整 36% 的默认不透明度。切换场景可直接回到对照机位。相片只在相机视图中叠加，F12 只渲染车模。镜头复投误差衡量取景裁切是否一致，不能作为车辆与实拍的轮廓误差。
5. 用 `forebody_port_study.py -- <Forebody> <latest> print OPTIX` 在固定目录核对涂装、白模、反射线和三角网格。FW48 包边先用 `forebody_williams_light.py` 拍摄两对试片，再用 `forebody_williams_plate.py <latest> check` 比较，确定后才执行 `publish`。相机保持固定，保留不利的量测结果。试件可在叠图工程中选择，原有手机资产使用原装支座。
6. SF-26 两侧字标使用 `forebody_sf_register.py -- <Forebody> <latest> print OPTIX` 拍摄。再运行 `forebody_sf_letters_plate.py <latest> check`。对每侧的 14 个定位点求原片和模型的二维投影距离，从镜头向装车模型发射射线判断遮挡，并核对实际渲染中笔画附近的明暗差。定位点用于调节贴花，不能据此推断整车精度。确认成片后用 `publish` 保存。K、L、O、P 仅在叠图工程中覆盖指定材质，原有涂装供回看。

## 模拟器与实拍对照

`forebody_ios_gallery.py <latest> <run> <commit>` 从固定的 `preview/Metal/screens` 读取中文 iPhone 17 Pro 模拟器附件。程序核对车顶识别色，在镜头不动的条件下检查两侧短翼、百叶和侧箱的局部差异，并在原位生成 `Native.webp`、`NativeKits.webp` 和检查记录。相册旧图不参与实时帧验收。

在同一命令后加 `--review-input <Detail.html> --output-file <Grid/Forebody/Mobile.html>`，用正式审图页中标定过的裁切范围生成独立入口。输入页始终只读。成品复检用 `--check` 和 `node tools/atelier/forebody-ios-check.cjs <Mobile.html>`。通过后可清理导出的临时截图。

## A526 进气口肩翼的独立复核

原肩翼靠近相机鞍座，从仰角看会和支架重叠。按三张照片的外缘修订左右两片后掠翼，用原车 STEP 进气口作工具面切合翼根。两个零件保留独立材质和可编辑网格。原车的 `Surface`、`Matched`、全车 STEP 和手机资源保持原装配。展示用局部方案可直接切回原件。

1. 在现有工程环境从仓库根目录运行 `forebody_alpine_fit.py <Forebody> <latest> verify` 核对独立 `A526-Horns.step`。首次建立时用 `probe` 检查切合，再用 `publish`。后者只写入新目标。
2. 在本地 Blender 的后台运行 `forebody_alpine_studio.py -- <Forebody> <latest> verify`。初次装配依次用 `test` 和 `publish`。六个场景按正面、仰视和俯视分成三对。奇数场景保留原件，偶数场景链接同一对新翼。单独隐藏新翼时需一并停用碳纤部件末端的替换节点才能恢复原件。
3. 用 `forebody_alpine_study.py -- <Forebody> <latest> print OPTIX` 输出三组同机位对照及仰视的白模、反射线、网格。检测页只索引已验证的拼图。临时帧在拼图与记录一致后删除。

测量用固定摄像机的姿态和焦距。局部定位只按原相机外壳、镜头和支座求平移。报告分别列出沿用整车机位的偏差和局部对齐后的偏差。照片均参与拟合，正面仍有整车构图误差。

## 本机高清影集

在 110 张静帧均通过核对之后，运行 `forebody_album.py <Forebody>`。程序逐张核对尺寸、摘要和车队，从车模目录的 `Photos.html` 直接引用相对路径。影集和实拍对照可以按车队、部位互相跳转，须先建好两个入口再做浏览器验收。

11 段扫光重新核验后给生成命令加 `--motion`，再分别用 `--motion --check` 和 `node tools/atelier/forebody-album-check.cjs <Photos.html> --motion` 核对文件和交互。只保留一版索引，不为缩略图复制照片。

## 输出与验收

重用工作目录的 `shared` 和 `latest/{profile,checks,audit,frames,preview}`。每轮只在固定位置暂存一个 Blender 网格包、一个机位或一台车的扫光序列。通过编码、帧数与图像校验后清理该序列。渲染所需设备、环境和参数由工作区设置，不随应用发布。

`forebody_media.py` 逐个检查移动端资源的来源和编码。离线展厅构建后用 `forebody-viewer-check.cjs` 检查实时视图，校样页用 `forebody-desk-check.cjs` 检查。WebGL、Metal 模拟器和真机属于不同验证环境，记录各自的结果。
