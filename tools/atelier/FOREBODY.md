# 2026 车鼻和座舱前缘复核

本次改动延续 Track 的坐标、悬架、轮轴与零件标识。实拍只约束可见轮廓。遮挡、光源、镜头和不同测试场次会影响判断，不能由这些资料推出车队私有 CAD 或合规认证。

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

## 输出与验收

重用工作目录的 `shared` 和 `latest/{profile,checks,audit,frames,preview}`。每轮只在固定位置暂存一个 Blender 网格包、一个机位或一台车的扫光序列。通过编码、帧数与图像校验后清理该序列。渲染所需设备、环境和参数由工作区设置，不随应用发布。

`forebody_media.py` 逐个检查移动端资源的来源和编码。离线展厅构建后用 `forebody-viewer-check.cjs` 检查实时视图，校样页用 `forebody-desk-check.cjs` 检查。WebGL、Metal 模拟器和真机属于不同验证环境，记录各自的结果。
