# Paddock 车模馆

打开赛道版的 `Track/Track.html` 可查看 11 辆 2026 赛车、巴林侧拍、逐车复审和截面。使用方法及测量边界见[赛道版逐车指南](ATELIER_TRACK.md)。下文介绍创意版的调漆和制作工具。

在 iOS 的车模馆或独立文件 `Paddock-Atelier.html` 里选车。默认展示分站设计，也可切换赛季涂装。拖动旋转，双指捏合缩放，双指平移，双击复位。电脑上用滚轮缩放，按住 Shift 拖动平移。每台车分别保存漆色、涂装、漆种与光泽。相机按钮打开原漆全车、正面、座舱与车队特写，以及三张特调样片，双击或捏合可放大。关掉样片会回到原先的调漆状态。

`Index.html` 是离线图鉴，与 `Studio`、`Sweeps`、`STEP`、`DXF`、`GLB`、`Paints`、`Finishes`、`Renders` 和 `Checks` 放在同一个目录。照片可点开看原图，切换上方机位可以横向比较 11 台车。三维展厅本身是单个 HTML，含全部实时资源、44 张原漆样片、33 张特调样片、6 张车漆对照、11 段车队检漆和 W17 短片，可独立复制。启动期间可以直接切换车队、打开样片和试漆对照。实时三维需要 WebGL 2 和 DecompressionStream。没有 WebGL 2 时保留光追相册、视频和对照功能。全程无外部请求。浏览器限制 file URL 存储时，当前会话仍可调漆。可直接使用 `?team=mercedes&view=5` 查看正面，或用 `?team=mercedes&photo=cockpit` 打开座舱样片。`?team=audi&view=11` 对准 R26 的竖置进气口。图鉴使用 `Index.html?view=feature#collection` 可直接比较车队特写。

在 W17 相册的全车、正面或座舱样片选「光追短片」，可以观察棚灯在银漆、黑色清漆和碳纤维上的移动倒影。短片为 8 秒的无声 H.264 视频，分辨率 1920 × 1200，24 帧每秒。三个镜头依次是湿地正面、座舱掠过与整车侧前方。只在点按播放后启动。返回时保留原先选中的样片。iOS 切到后台时暂停播放。

在光追样片内打开「同色试漆」。六次独立渲染都采用 W17 的同一侧箱、同一组灯、79% 光泽和蓝灰色底漆 `#7294A7`。左、右选单可自由组合，拖动图中分界线即可比较。试漆时保留各队的调色设置。图鉴页另有各配方的 PNG 和 GLB 下载链接。「车漆的 Blender 工程」内的六个项目将每套清漆、底漆、织物与橡胶材质分开保存，可直接展开节点检查。回读时逐一检查内嵌的颜色和材质贴图与对应的 GLB 一致。

## 检漆灯

在 iOS 或离线展厅点灯泡图标，拖动滑块让拱形灯组沿车辆纵轴移动。范围为 −3.50 到 +3.50 米，零点为模型原点，朝车头为负。车队、机位、分站涂装和色值的切换都不改变灯位。浏览器的 `?team=mercedes&view=11&lamp=1.00` 可直接用原漆展示模型预览反光，不覆盖本地设置。单独传入 `lamp=0` 也会打开灯。关闭灯时，光追拍摄的 `camera.json` 不写入该参数。启用时，`framing.py` 在可编辑场景里依照同一数值放置三盏矩形面光源。

顶灯高 2.34 米，两侧灯距车辆中心面各 2.34 米。三盏灯都宽 84 毫米，顶灯长 4.60 米，两侧灯长 2.22 米。光源尺寸、朝向、颜色和功率来自 `lights.py`。实时画面用四点积分估算漫反射，分别计算漆膜与基底对有限灯面的反射，近场遮挡与间接光是近似值。干地反光包含车身到地面再到灯具的折线光路。视线超出空棚原图时，用灯光积分延伸混凝土地面。侧箱对导流板的反射使用和实体相同的截面控制点，两片式导流板会留下独立的暗线。

`Inspection.html` 播放 11 个车队特写和 6 种同色试漆。固定相机，每次移动灯架 5 厘米，在 7 米行程上逐帧渲染 141 个灯位。每秒 30 帧，每段 4.7 秒，共 2397 帧。灯位零点对应浏览器的第 70 帧（从 0 开始）和 Blender 的第 71 帧（从 1 开始）。俯视图用 Embree 对每台车的实际三维网格作正交投影。试漆模式可选任意两个漆种，两个播放器共用进度、灯位和分界线。可直接打开 `Inspection.html?left=satin&right=metal&frame=70`。iOS 与单文件展厅的相册在「特写」内提供相应车队的检漆片。实时灯位用于交互调色，影片保留拍摄时的原漆。

`sweep.py` 从 11 个特写和 6 个同色样片工程生成 17 个可编辑工程。每个工程保留完整灯组、材质、动画与环境。批量拍摄时，`light_groups.py` 将静止光源的辐射贡献缓存为 32 位浮点 EXR。Cycles 对移动灯组逐帧计算反射与间接光，两部分在线性场景空间相加，再经 AgX 输出。可用 `--base-samples 0` 改为整组灯一起计算。帧缓存记录输入工程摘要、灯具、渲染器与采样参数，续算时会核对一致性。更换渲染脚本后请新建帧目录。

## 车队特调

每支车队有六种专属色块和三套推荐配方。色块只改变主色。选择「漆面」菜单中的「车队特调」会同时设定主色、漆种和光泽，并保留当前的赛季或分站设计。继续微调参数时，预设名称只在三项都匹配时显示。配方与普通调色使用同一份保存记录。

`colourways.py` 定义 66 个独立色值与 33 套展示配方，由 `marks.py` 写入 `Atelier.json`。这些配方是虚拟车漆研究，没有对应的厂方漆号。`Paints.html`、`Team-Paints.png` 和 `Checks/Paints.csv` 分别提供光追与实时画面对照、光追总览和配方表。通过 `?team=mercedes&mix=0` 等链接临时试色使用常规涂装，直到再次调色才改写原有记录。

在相册内点调色盘图标或「车队特调」即可查看三张 2560 × 1600 成片，放大后切换配方会保留查看位置。再点一次可回到原先选中的原漆机位。赛季涂装和已选配方同时匹配时，相机按钮直接打开该配方。分站设计或自选色不会被标注成特调成片。

`mix_studies.py` 从每个 GLB 读取三套特调的材质映射，按展厅默认的 16∶10 机位和摄影棚参数逐张计算，使用 Cycles、96 采样上限与 8 次最大弹射。产物为 `Paints/车型-mix1.png` 至 `mix3.png` 和应用内相应的 JPEG。`Checks/Mixes.json` 记录机位、色号、光泽、贴图所属的 GLB 与成片摘要。若渲染中断，重跑时会校验先前的输入和输出，跳过已验证的图。

## 造型与涂装

以下为 2026 赛季的非官方造型研究。结构取自独立绘制的截面和控制网。照片用于判断比例、涂装位置和材质表现。车号、标志、分站设计与配色为展示用重绘与创作，未经车队认证。

| 车队 | 车型 | 观察位置 | 分站设计 | 初始漆种 |
| --- | --- | --- | --- | --- |
| Mercedes-AMG | W17 | 高腰悬浮侧箱，第二片翼面上的支柱 | 铃鹿 · 狼纹 | 金属银粉 |
| Ferrari | SF-26 | P 形进气口、阶梯背鳍和排气口小翼 | 蒙扎 · 金带 | 高光清漆 |
| McLaren | MCL40 | 较短轴距，延伸至后轮的下洗坡 | 摩纳哥 · 海湾 | 丝缎哑光 |
| Red Bull | RB22 | 紧收腰线与连续背鳍 | 斯皮尔伯格 · 日轮 | 金属银粉 |
| Aston Martin | AMR26 | 深下切侧箱与双角气道 | 银石 · 英伦绿 | 珍珠釉 |
| Alpine | A526 | 宽肩凹槽与前拉杆 | 迈阿密 · 落日 | 双色变色漆 |
| Williams | FW48 | 高侧壁与圆肩进气口 | 银石 · 冰蓝 | 金属银粉 |
| Racing Bulls | VCARB 03 | 水滴侧箱与宽顶进气口 | 铃鹿 · 空色 | 珍珠釉 |
| Haas | VF-26 | 矩形入口与陡降长侧箱 | 奥斯汀 · 红线 | 丝缎哑光 |
| Audi | R26 | 竖置进气口与外扩腹线 | 蒙扎 · 钛红 | 液态铬 |
| Cadillac | MAC-26 | 宽扁入口与前拉杆 | 拉斯维加斯 · 香槟 | 珍珠釉 |

每台车可选择 6 种漆面和 13 个观察角度。12 个通用机位便于在相同角度比较车队。第 12 个「特写」机位由 `closeups.py` 按车队选择构图，如 W17 的侧箱下切、SF-26 的背鳍、R26 的竖向进气口。第 13 个「侧箱」机位采用同色试漆相机。视点距焦平面 3.1493 米，该处横向取景宽度 1.43 米。选中检漆分屏的任意一侧，点「试用」即可把漆种、底色、光泽与灯位带入三维。链接如 `?team=mercedes&view=12&coat=metal&lamp=0.00`。打开链接不覆盖之前的试漆记录。座舱俯视便于检查安全带、开关、碳纤维和覆盖件边界。前翼视角可以核对 W17 两种涂装的差别。分解视角将前后翼、左右侧箱、轮组、底板等组件沿各自轴向移出，方便观察连接位置。

## 侧箱截面对照

`Sections.html` 允许选两台车，沿 X 轴选择同一切面。例如 `Sections.html?a=mercedes&b=mclaren&x=425`。主图中两轴比例一致，沿 Y 测量宽度、沿 Z 测量高度。下方外廓仅用于定位。选择图片可进入车队特写。表格显示毫米和平方毫米，面积为造型实体的截面积，不能用于估算冷却流量。

`sections.py` 用 Open CASCADE 重新打开各台车的 AP214 装配，按名称定位左侧箱实体 `Sidepod and radiator throat 01`。从 X = 25 到 1625 毫米每隔 25 毫米求一条等参线，并验证该线全部控制点的 X 坐标。由此生成的平面封面用于计算外包尺寸与面积。浏览器显示抽样折线，DXF 保留原位置和三次样条，按 X 位置分层。随后 ezdxf 独立回读每条曲线，与 STEP 的曲面在 97 处对照。校验衡量文件之间的一致性，厂方的车体尺寸与制造公差未知。

## 文件分工

- **STEP** 采用 Open CASCADE 写出的 AP214 装配体，毫米制，Z 向上。保留 12 组部件名、实体、曲面和基本颜色。按零件量取尺寸时以 STEP 为准。赛车图案、反光与织物纹理属于显示材质。
- **GLB** 采用 glTF 2.0，米制，Y 向上。每台展车嵌入五套 4096 像素见方的颜色和材质纹理，附清漆扩展。支持 [材质变体](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_variants/README.md) 的查看器可以切换分站、赛季和三套特调。自选拍摄与同色研究的 GLB 保留当前漆种下的分站和赛季两套涂装。珍珠釉与双色漆用 [薄膜干涉扩展](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_iridescence/README.md)，外部查看器的扩展支持和环境光会影响外观。
- **Studio** 存放原始 PNG 和可编辑的 Blender 5.0 场景。每个场景内嵌环境光和车漆贴图，已设好 Cycles 机位与实体灯光。工程可独立打开。投影、灯阵、相机和底漆可在工程中继续修改。
- **Checks** 存放曲面一致性检查、场景回读记录与离线界面截图。`Models.csv` 是从装配后的 STEP 外廓与四个轮胎中心读出的模型尺寸，`Parts.csv` 记录各实体的颜色、三轴范围和几何体积。带搭接的实体体积不应用来估算车重。各装配组的数量见 `STEP/Grid.json`。glTF 标准检查结果见 `GLB/Validation.json` 与 `Finishes/Validation.json`。

## 几何边界与渲染

`tools/atelier/grid.py` 定义逐车队截面、翼型、进气口、散热、轮辐和长度参数。控制网坐标采用毫米、Y 向上、负 X 向车头。车轮总成等适合复用的零件由 `assembly.py` 管理，前轴位置随车型调整。当前设计采用 3290 或 3390 mm 的轴距估值。车身壳体为周期 B 样条曲面，轮圈与轮胎由轮廓旋转构成，用实体闭合端部。STEP 输出与实时三角网格使用同一组控制点。

这是外观与装配展示模型。未取得厂方生产图纸、扫描数据、涂料反射光谱或结构公差。若干部件在连接处有意搭接。零件闭合、曲面取样和坐标量化检查只能验证模型自身的一致性。工程不覆盖完整动力系统、载荷、干涉公差、悬架动力学、碰撞、气动验证或生产加工。

- `running_gear.py` 生成座椅和六点式安全带。肩带与包边沿靠背曲线放样，调节扣和束带分为金属与织物。在显示网格与加密采样下测得的肩带相对座椅最高点的最小竖向间距记在 `Checks/Harness.json`。这项检查只排查肩带穿过靠背的显示问题，腰带和下固定带的锚点允许插入软垫。
- `sculpt.py` 生成含 1 组公用零件与 11 组差异零件的二进制网格。每顶点 16 字节，坐标步长 1/8 mm，法线和环境遮蔽随顶点存储。用 Embree 沿余弦加权半球发射 128 条采样射线。量化后删除退化面。
- `lights.py` 描述常规棚、湿地棚与顶灯棚的矩形灯位置、发光面积、方向、功率和颜色。Cycles、实时着色器和 `irradiance.py` 共用这些参数，包括轮胎、座椅等细节的补光灯。实时端将每个灯的功率换算为辐亮度，再根据入射角和曲面法线分别计算倒影在两条灯轴上的宽度。雾中的点光与体积散射仍以近似值表示。
- `irradiance.py` 按各车实际装配向每个矩形灯采样 32 次，逐顶点计算入射角、距离衰减和遮挡。再向半球发射 96 条射线，估算相邻漆面一次漫反射的贡献。每顶点另存 4 字节到 `Atelier.light`，前三个通道是三组灯的照度，末通道是涂装的间接光权重。换漆时近似更新溢色，镜面反射另行实时计算。分解时关闭装配的直接阴影和溢色。各队拥有独立的公用件照度。重建网格后须再次计算照度，生成器会校验网格指纹。
- `wings.glsl` 处理比距离场网格更窄的翼片间隙。用 `grid.py` 的前轴、弓高和后掠参数重建 `aero.py` 中的前翼三段、后翼两段截面，沿镜面方向估算相邻翼片的遮光，跳过发出射线的翼片自身。
- `floor_light.py` 以每台车完整三角网格的真实遮挡积分 4 面灯和近地半球光，输出 11 张 512 × 256 单通道光照损失图。静态装配可复用这组地面阴影，分解时关闭。另从地面下方绘制半分辨率镜像，按距离、入射角和地面粗糙度模糊倒影。
- `wet_floor.py` 用完整三角网格追踪两盏雾幕逆光和两盏轮侧窄灯到地面的可见性。每台车在纵向 8 米、横向 2.8 米的区域采 256 × 320 点，每个点对 24 个灯面分区各发出 36 条射线，结果保存在 `Atelier.wet`。横向步距为 8.75 毫米，避免低机位把侧向漏光拉宽。每次换车上传对应的 6 层 RGBA8 数据。`wet.glsl` 根据当前眼位、灯面距离、发光角和遮挡，计算表层水膜与下层混凝土的 GGX 反光。车影与灯光在显示空间近似合成，空舞台取自 Cycles。网页用单个灯组循环减少驱动编译开销，Metal 在构建时展开同一批灯。
- 湿地掠射角下的倒影沿观察方向展宽，轮胎接地处保持清晰。实时材质把向下的镜面射线延长到碳纤维底板或棚内地面，估计经第二次反射进入侧箱与前翼的灯光。底板相交和遮挡用简化几何近似。灯组按摄影棚选择，整台车与倒影使用同一组灯。
- 拖动或旋转时，`reflections.glsl` 在半分辨率 RGBA16F 中记录当前可见面的出射光和相对焦平面深度，再沿反射方向寻找交点。用四轮二分缩小范围，按深度跳变、视口边缘、距离与粗糙度淡出。分解展示或浮点目标不可用时跳过这一步。
- `distance_field.py` 在每台车的三角网格上用 Embree 沿三个坐标轴采样交点，生成 224 × 48 × 88 的距离场。每格 25 毫米，R8 数据表示 −63 到 +192 毫米的有符号距离。实时显示时仅上传当前车的一份。用反射方向上的最多 12 个采样点估计近处部件对棚灯的遮挡，包括画面以外的几何。距离场只给出近似遮挡，细杆和薄片仍可能漏光。遮挡物的反射颜色优先来自屏幕采样，其余用局部光照估计。分解状态停用这一层。
- `ray_tree.py` 给共用前桥、其余共用件和每台车的专属零件各建一棵包围盒层次树。13 棵树按前序存入 `Atelier.rays`，叶节点只保存原车三角面序号。WebGL 和 Metal 都用原顶点展开当前车的三个分组。可移动的前轮组件与车队独有的轮毂共用轴距偏移。
- 视角静止且支持浮点目标时，`ray.glsl` 在半分辨率上求镜面方向最近的三角面。跟踪距离为 1.65 米。超过 768 次访问的光线用距离场估计遮挡。两个 RGBA16F 目标分别记录距离与覆盖率、三角面地址与重心坐标。只要机位、车体和分辨率不变，移动灯架或换色时都可以复用这组交点。
- `secondary.glsl` 依重心坐标重建命中点位置、法线、材质编号、环境遮蔽和四个光照通道。以最初反光的表面为观察点，在命中的零件上重新求值对应的涂装、清漆和灯光。背朝镜头或处于画外的零件也能出现在倒影里。`cone.glsl` 分开滤出底漆和清漆能看到的部分。实时计算保留一次近场镜面反射，其余反弹和宽角散射仍是近似。多次反射和间接光的完整路径由 Cycles 积分。
- `coating.py` 在 Cycles 均匀白光下分别积分六种底漆、黑色树脂与转印层。每种材质采 64 个观察方向余弦、24 档线性反照率和 5 档光泽，另外在黑色吸收板上单独测两种清漆的反射。用原生 Glossy 与 Diffuse 分量重建最终辐亮度，检查二者之和。两类清漆下的树脂与转印层分别记录。`Atelier.coat` 是 64 × 257 × 5 的 RGBA16F 体纹理，RGB 记录基底镜面分量，A 记录漫反射，第 241 行保留两种清漆的独立角度响应。另取 32 种颜色、48 个角度和四档未用于生成纹理的光泽，每层 6,144 个样本，验证渲染器之间的插值误差。`Checks/Coating.json` 的数值以单位入射辐亮度计，仅用于和 Cycles 材质核对。
- 同一张体纹理的最后 16 行分别存放碳纤维、树脂、轮胎、刹车盘及裸露零件的角度响应。碳纤维按纱束起伏取样，光头胎按磨损造成的粗糙度变化取样，刹车盘按摩擦纹位置取样。轮毂、紧固件、内衬、后视镜、卡钳、木质底板、安全带使用各自材质。以独立的 48 个视角与 13 档截面参数交叉验证。这里测量的是各向同性基底，离线场景还计算纱束切向异性与织物微法线。
- `look.py` 由 Blender 的 AgX 变换和中高对比度外观生成 32³ 的三维查找表。WebGL 与 Metal 只在完成线性空间中的多层光照合成后应用一次。采样前按对数压缩亮度，避免窄灯高光过早裁白。
- `finishes.glsl`、`microsurface.glsl`、`liveries.glsl`、`surface.glsl`、`reflections.glsl`、`secondary.glsl` 与 `plate.glsl` 同时生成 WebGL 和 Metal 代码。色彩在线性空间中计算，包含 8 级 GGX 预滤波环境、有限尺寸矩形灯、底漆与清漆两层反射、斜纹碳布、粗糙橡胶与阳极氧化金属。珠光与双色漆按 Cycles 实测的角度响应插值。空棚底图是用相同灯组独立渲染的地面与雾，投射到场景坐标中。车身在每次交互时重新着色。修改这些模块后运行 `build.py`，请勿直接改生成的 `Atelier.metal`。
- 金属漆的底层随表面坐标变化。近看可分辨约 0.41 毫米间隔的颗粒簇，远处按像素在曲面覆盖的面积减小方向方差，把未解析的部分计入反射宽度。外层清漆的细微橘皮纹由连续高度场的解析导数给出。碳布按离线场景的斜纹方向和高度剖面计算起伏，缩小时逐渐积分到平均值。轮胎的宽反射按实际灯具上的采样点计算 GGX 光照。座舱头枕、扶垫与方向盘握把单独处理，不应用胎肩和胎面的磨损。
- `photography.py` 用 [Cycles Principled BSDF](https://docs.blender.org/manual/en/5.0/render/shader_nodes/shader/principled.html) 重建车漆和材料，计算多次弹射、遮挡、玻璃质清漆反射、碳纤维凹凸、胎面颗粒、湿地和体积雾。正面、座舱、全车使用各自灯位与机位。`feature.py` 打开全车工程，按专属机位重新计算各队 2160 × 1350 的细节照片和浅景深，另存独立工程。原漆样片固定保留这组光追结果。实时调漆使用物理近似，静帧不会随调漆变化。
- `microfinish.py` 在光追拍摄中为底漆和清漆分别提供表面法线。通过物体坐标上的 Voronoi 聚集区估计银粉、珠光与双色底漆的局部倾角，避免把清漆的长条倒影打碎。聚集区代表多片颜料的统计变化，尺寸不等于单片金属的直径。用金属度贴图排除印刷标记、黑漆与镜面铬，另为胎面磨损、碳布方向和安全带纤维设定响应。实时端通过投影面积近似颗粒和纤维的平均斜率，远处逐渐滤除细节。
- `optics.py` 从 W17 的正面、座舱工程另存两张 3840 × 2400 的材质研究图。湿地以窄灯勾出轮胎和翼面，顶视以侧光照出座舱织物。正面空棚、4K 正面与自选湿地机位共用一组限光设置，红灯集中在中轴，两侧用暖白背光。实时车身根据镜面方向和粗糙度，从空棚贴图的不同分辨率层级采样雾幕反光。图鉴的车队对比保留统一棚灯，便于在相同条件下比较各车队。
- 11 台整车的全部机位、W17 部件特写、4K 研究图、同色试漆和自选机位均使用精细表面。Blender 合成节点保留一部分本次光路积分的原始样本，减少降噪对小尺度细节的平滑，再对高亮灯芯做轻微光晕。W17 鼻锥标记在零件坐标中按圆环半径和三片辐条的直线边界求值。光追版从三角面的 UV 取得原漆并覆盖旧图案，换色后仍能正确还原底色。4K 图的材质和镜头设置保存在 `Studio/Optics` 的独立工程内。iOS 与单文件展厅的相册采用这两张 4K 图的 JPEG 版本。
- `motion.py` 从 W17 的三份标准工程读取精细表面，再使用 4K 正面和顶视的附加灯具。短片使用固定随机种子，每帧最多 56 次采样，直接输出 Cycles 降噪结果，避免重新叠加原始噪点。材质、灯具或网格变动后用新的帧目录，防止断点续算沿用旧素材。

## Windows 自选机位光追

本机配置版在图鉴旁放有 `Paddock-Cycles.cmd`。启动后调整涂装、漆种、颜色、光泽和构图，再点「光追拍摄」。正面预设使用有雾的湿地棚，旋转到雾幕后方时切回常规棚。俯视和座舱使用顶灯棚。拍底盘和分解图时移除地面并增加下方补光。相同的画面比例、旋转、平移、缩放、正交或透视投影，以及 12 组零件位移传给 Blender。输出会按整像素取整。

想直接在车模上看光追效果，在「光追拍摄」里点「停下后自动光追」。拖动、缩放或换漆时先看实时画面，停下后由本机 Cycles 计算同一视角，左上角显示绿色圆点时即可查看结果。点左上角的 × 关闭。自动预览不会往 `Renders` 相册写入作品，保存原图时请用「开始拍摄」。

`live.cjs` 只接受本机专用窗口主页面传入的相机参数，校验后通过标准输入交给同一台电脑上的 `live_cycles.py`。未开启自动光追时不启动额外进程。停下 720 毫秒后请求一次成片，长边 1280 像素，最高 28 次采样。画幅、镜头、底漆、灯位等任一项已变化，就丢弃过期结果。两个机位可共用同一场景时，保留 Cycles 加速结构，更新相机和灯的实际位置。两分钟无新请求时释放进程。

原漆、赛季漆和 33 个赛季特调优先从相应的 GLB 材质变体读取。自选色另行烘焙。会话只在临时目录中保存预览，关闭时清理。独立 HTML 与 iOS 上没有运行本机 Cycles 的入口，仍可使用实时视图、光追相册和检漆影片。

| 选项 | 长边像素 | 贴图边长 | Cycles 采样上限 |
| --- | ---: | ---: | ---: |
| 快速试拍 | 1280 | 4096 | 24 |
| 精细成片 | 2560 | 4096 | 80 |
| 4K 精修 | 3840 | 6144 | 128 |

每次拍摄单独写入 `Renders/车型-色号-随机后缀`，含 PNG、GLB、内嵌资源的 Blender 工程与 `camera.json`。可以继续调漆，出片前请保持窗口打开。点「查看成片」，在「实时预览」和「光追成片」之间切换，放大比例和观察位置会保留。调色记录在 `Renders/paint.json`。专用窗口通过 Playwright 在断网浏览器上下文中加载同一个本地 HTML，向本机进程传递经过校验的拍摄参数。它不监听网络端口。直接双击 HTML 或使用 iOS 时，可交互调漆、观看原漆样片和短片，重新计算照片需运行本机 Cycles。

在另一台 Windows 上重新启用拍摄功能，只需安装 Node.js、Edge 和 Python 3.11。从解压后的 `Source` 目录执行以下命令。安装依赖需要联网，以后可以离线拍摄。无需重新生成 CAD、字标或原漆样片。

```powershell
$work = Join-Path $env:LOCALAPPDATA "PaddockAtelier"
$out = Split-Path -Parent (Get-Location).Path
py -3.11 -m venv "$work/render"
$bpy = "$work/render/Scripts/python.exe"
& $bpy -m pip install bpy==5.0.1 numpy==1.26.4
npm install --prefix "$work/validation" playwright-core@1.62.1
$env:NODE_PATH = "$work/validation/node_modules"
$env:ATELIER_GEOMETRY = (Resolve-Path $bpy).Path
$env:ATELIER_CYCLES = (Resolve-Path $bpy).Path
$env:ATELIER_HDR = (Resolve-Path "./studio_small_03_1k.hdr").Path
node tools/atelier/desktop.cjs "$out"
```

后续启动时在同一目录复用这些路径和环境变量并执行最后一行。`pack.py --install` 用于本机已配置 `../Engine` 的目录，复制源码并生成适配该布局的启动器。迁移包只包含展厅、模型、样片、示例、校验文件和重建源码，第三方运行环境需单独安装。

## 生成顺序

在仓库根目录执行。已提交资源可直接构建 iOS，不依赖建模工具。以下为重建全套资源的 Windows PowerShell 示例。需要 Node.js、Edge、Python 3.12 和 3.11。字体图集使用 Windows 上的 Arial、Arial Narrow 和 Times New Roman 系列，若无这些字库可复用已提交的 `Insignia.png` 与 `Atelier.json`。两个虚拟环境分别安装建模工具和 Blender。

```powershell
$work = Join-Path $env:LOCALAPPDATA "PaddockAtelier"
$out = Join-Path $work "Grid"
$studio = Join-Path $out "Studio"
$stills = "Paddock/Resources/AtelierStills"
$hdr = Join-Path $work "studio_small_03_1k.hdr"
New-Item -ItemType Directory -Force -Path $work,$out,$studio | Out-Null
py -3.12 -m venv "$work/geometry"
py -3.11 -m venv "$work/render"
$py = "$work/geometry/Scripts/python.exe"
$bpy = "$work/render/Scripts/python.exe"
& $py -m pip install -r tools/atelier/requirements.txt
& $bpy -m pip install bpy==5.0.1 numpy==1.26.4
npm install --prefix "$work/validation" playwright-core@1.62.1 gltf-validator@2.0.0-dev.3.10
$env:NODE_PATH = "$work/validation/node_modules"
Invoke-WebRequest "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/studio_small_03_1k.hdr" -OutFile $hdr
node tools/atelier/studio.cjs $hdr
& $py tools/atelier/marks.py
& $py tools/atelier/sculpt.py --samples 128
& $py tools/atelier/irradiance.py --samples 32 --bounce 96
& $py tools/atelier/distance_field.py
& $py tools/atelier/ray_tree.py "Paddock/Resources/Atelier.rays" --report "$out/Checks/RayTree.json"
& $py tools/atelier/wet_floor.py
& $bpy tools/atelier/look.py
& $bpy tools/atelier/coating.py "Paddock/Resources/Atelier.coat" --report "$out/Checks/Coating.json"
& $py tools/atelier/floor_light.py
& $py tools/atelier/step.py "$out/STEP"
& $py tools/atelier/glb.py "$out/GLB" --size 4096 --paints
& $py tools/atelier/glb.py "$work/close" --team mercedes --size 6144
& $bpy tools/atelier/plate.py $stills --hdri $hdr
& $bpy tools/atelier/mix_studies.py $out --stills $stills --hdri $hdr
& $bpy tools/atelier/photography.py "$work/close/W17.glb" $studio --hdri $hdr --view front cockpit hero --width 2688 --samples 100 --save --microfinish --stills $stills
& $bpy tools/atelier/photography.py "$work/close/W17.glb" "$studio/Details" --hdri $hdr --view wing wheel side --width 2368 --samples 80 --save --microfinish
Get-ChildItem "$out/GLB" -Filter "*.glb" -File |
  Where-Object { $_.BaseName -ne "W17" } |
  ForEach-Object {
    & $bpy tools/atelier/photography.py $_.FullName $studio --hdri $hdr --view hero cockpit front --width 2080 --samples 64 --save-hero --microfinish --stills $stills
    if ($LASTEXITCODE -ne 0) { throw "Rendering failed for $($_.Name)" }
  }
& $bpy tools/atelier/feature.py $studio $studio --width 2160 --samples 80 --save --stills $stills
& $bpy tools/atelier/optics.py $studio "$studio/Optics" --width 3840 --samples 128 --save --stills $stills
& $bpy tools/atelier/motion.py $out "$work/film" --width 1920 --samples 56 --bundle $stills
& $py tools/atelier/build.py "$out/Paddock-Atelier.html"
```

生成视频需要带 libx264 的 FFmpeg 和 FFprobe。已生成的帧会保留以便续算，改变灯光、尺寸、采样或机位后请使用新的帧目录。加 `--test` 可试算各段的开头、中间与结束帧。完整生成时 `--bundle` 将成片同时写入 iOS 使用的 `AtelierStills`。在新目录重建时，完成下面的六组同色样片后再运行一次 `build.py` 和 `catalogue.py`。

单车试制时可在 `step.py`、`glb.py` 后加 `--team mercedes`。光追设备可指定 `--device CUDA`、`--device METAL` 或 `--device CPU`。指定 `--season` 渲染赛季涂装，或对带五套外观的 GLB 指定 `--mix 1`、`--mix 2`、`--mix 3` 选择车队特调。另支持 `--microfinish` 精细表面、`--view wing wheel side paint`、`--no-haze` 与仅生成工程的 `--save --no-render`。

## 调漆与同色样片

要把自选漆色交给 Cycles，记下车模馆的六位颜色、漆种和光泽百分比，使用单独的目录。漆种按展厅菜单从 0 到 5 依次为高光清漆、丝缎哑光、金属银粉、珍珠釉、双色变色漆和液态铬。以下命令可生成自定颜色的 GLB、整车光追图和可编辑工程。

```powershell
& $py tools/atelier/glb.py "$work/custom" --team mercedes --colour 7294A7 --finish 4 --gloss 79
& $bpy tools/atelier/photography.py "$work/custom/W17.glb" "$work/custom" --hdri $hdr --view hero --microfinish --save
```

重建完整的六组对照时使用以下命令。重新运行 `build.py` 将新图嵌入独立展厅，再用 `catalogue.py` 汇总所有外部文件。

```powershell
$proofs = Join-Path $out "Finishes"
New-Item -ItemType Directory -Force -Path $proofs | Out-Null
$names = @("enamel","satin","metal","pearl","flip","chrome")
for ($i = 0; $i -lt $names.Count; $i++) {
    $name = $names[$i]
    $dir = Join-Path "$work/comparison" $name
    & $py tools/atelier/glb.py $dir --team mercedes --colour 7294A7 --finish $i --gloss 79
    if ($LASTEXITCODE -ne 0) { throw "Baking failed for $name" }
    & $bpy tools/atelier/photography.py "$dir/W17.glb" $dir --hdri $hdr --view paint --width 2048 --samples 72 --stills $dir --microfinish --save
    if ($LASTEXITCODE -ne 0) { throw "Rendering failed for $name" }
    $scene = Join-Path "$studio/Finishes" $name
    New-Item -ItemType Directory -Force -Path $scene | Out-Null
    Copy-Item -LiteralPath "$dir/W17-paint.blend" -Destination $scene
    Copy-Item -LiteralPath "$dir/W17.glb" -Destination "$proofs/$name.glb"
    Copy-Item -LiteralPath "$dir/W17-paint.png" -Destination "$proofs/$name.png"
    Copy-Item -LiteralPath "$dir/W17-paint.jpg" -Destination "$stills/Finish-$name.jpg"
}
& $bpy tools/atelier/sweep.py $out "$work/sweeps"
& $bpy tools/atelier/sweep_check.py $out --frames "$work/sweeps"
& $py tools/atelier/inspection.py $out --bundle $stills
& $py tools/atelier/build.py "$out/Paddock-Atelier.html"
node tools/atelier/paintbook.cjs $out "$work/paint-cache"
& $py tools/atelier/sections.py $out
& $py tools/atelier/catalogue.py $out
```

要在有硬件加速的电脑上采集实时画面，可在执行色谱和浏览器检查命令前设定 `$env:ATELIER_NATIVE_GPU = "1"`。不设置时默认采用 SwiftShader。UV 贴图始终走相同的软件渲染路径。

生成色谱时，第二个参数是可选缓存目录。缓存键包括车队配方、渲染代码、网格、照明、环境和贴图的内容摘要。若需重新实测浏览器表现，可省略缓存目录。汇总各车队与色谱前先生成展厅，这样拍摄时能读取当前版本的实时材质。

## 验证

```powershell
& $py tools/atelier/verify.py $out --step --glb
& $py tools/atelier/film_check.py $out --frames "$work/film"
node tools/atelier/glb-check.cjs "$out/GLB"
node tools/atelier/glb-check.cjs "$out/Finishes" --finishes
& $bpy tools/atelier/scene_check.py $out --test-render "$work/reopened.png"
& $bpy tools/atelier/framing_check.py
node tools/atelier/check.cjs $out
& $py tools/atelier/appearance.py $out
& $py tools/atelier/ray_probes.py "$work/RayProbe"
node tools/atelier/ray-check.cjs "$work/RayProbe" "$out/Checks/Rays.json"
node tools/atelier/reflections-check.cjs $out
node tools/atelier/inspection-check.cjs $out
node tools/atelier/sections-check.cjs $out
node tools/atelier/catalogue-check.cjs $out
$env:ATELIER_GEOMETRY = (Resolve-Path $py).Path
$env:ATELIER_CYCLES = (Resolve-Path $bpy).Path
$env:ATELIER_HDR = (Resolve-Path $hdr).Path
node tools/atelier/desktop-layout.cjs $out
node tools/atelier/live-check.cjs $out --custom
node tools/atelier/desktop-check.cjs $out 1280 ferrari 10 season bd142a 3
& $py tools/atelier/pack.py $out --hdri $hdr
```

`framing_check.py` 对 12 个通用机位与 11 个车队特写机位分别测试 3 种画幅和 2 个观察方向，逐点比较 Blender 与实时投影。共 138 组构图、4968 个三维点，容差 0.05 像素。该误差只衡量投影对齐程度，材质、光路、景深和采样方式仍有差别。生成图鉴中的自选机位示例时，给该命令传入选定的 `Renders` 子目录和 `--report "$out/Checks/Cameras.json"`。然后依次执行 `node tools/atelier/glb-check.cjs "$out" --captures`、`catalogue.py`、`catalogue-check.cjs` 及打包。仅清单中的拍摄示例进入 ZIP，用户调色记录和其他试拍保留在原目录。

`appearance.py` 在断网浏览器中通过 `capture-look.cjs` 取出 11 张特写、33 款特调和 6 款同色试漆的 WebGL 画面，用对应的 Cycles 原图检查光照。统一为 848 × 530，双方都应用 σ = 0.82 像素的高斯滤波，统计 0 至 255 之间各 RGB 通道的平均绝对差。三张同队成片之间任一通道极差超过 16 的区域另行统计，减少相同背景的影响。若自选机位包括 W17 的标准湿地正面、分站涂装与 83% 光泽，另以相同投影和车漆渲染一帧，统计画面底部 16.4% 地面区域的误差。报告在 `Checks/Appearance.json` 中记录具体显卡、结果与展厅文件摘要。它只衡量两套渲染在相同视角下的色差，不代表实车还原精度。

`reflections-check.cjs` 分别启用与禁用浮点色彩目标，读取同机位的渲染像素。检查反射启用时车身轮廓不变、分解时两种路径一致、旋转后复位能还原画面。九帧拖动测试估计额外反射中的瞬时亮度突变。报告位于 `Checks/Reflections.json`。

`ray_probes.py` 用 Embree 独立计算 11 台车在全车、座舱俯视、湿地正面、车队特写和侧箱机位的二次射线。每个机位 128 × 80 个候选点，排除落空和背景。`ray-check.cjs` 把同一组射线发往浏览器的整数纹理和三角面求交着色器。除命中、材质、装配组和距离外，还检查半精度交点恢复出的坐标、单位法线、可见度及光照。结果及输入摘要存入 `Checks/Rays.json`。1 毫米阈值用于同一模型上两种数值算法的交叉检查。

`film_check.py` 用 FFprobe 校验编码、时长和逐帧时间戳，再用 FFmpeg 解码全部画面。`Checks/Film.json` 记录三个镜头的相邻帧变化和两处切换位置。传入 `--frames` 后还会按 480 × 300 比较编码帧和光追源帧的 RGB 峰值信噪比。它检查明显的跳帧、重复和异常变化，细微闪烁仍需观看判断。

`sweep_check.py` 逐一重开场景并核对车体、机位、贴图及灯具的 141 个位置。传入 `--frames` 时还会解码全部 17 段影片并和 PNG 序列作 320 × 200 像素的编码质量比较，记录到 `Checks/Sweeps.json`。单支车试算可在生成与检查时加 `--take W17`。只有整组通过后才会生成报告。`inspection-check.cjs` 检查逐帧定位、换车、全屏和同色分屏。`appearance.py` 另取 11 台车和 6 款同色试漆各自从 −2 米到 +2 米的五个灯位，共 85 帧。逐像素减去自己的时间均值后比较两种引擎的变化方向，排除静止背景和涂装的影响。

`verify.py` 按零件验证网格闭合、朝向、索引和量化误差，独立比较 Open CASCADE 求值与显示曲面采样。回读 STEP 时逐件检查分组、名称、颜色、闭合性和体积，回读 GLB 时检查每个材质变体的纹理、清漆和薄膜干涉参数。打包时校验每个展车的五套外观、33 张特调的源模型和图片摘要，以及 Blender 工程与 CAD 对应的三角面数。光照边界和每个轮胎接地点也有检查。两套浏览器测试在禁网状态运行。图鉴检查同时输出 `Grid-2026.png` 与 `Team-Details.png`。iOS 在 macOS 上运行 `swift test` 和仓库的 `ios-simulator.yml`，检查 Swift、Metal 与原生车模馆交互。设备能耗、持续帧率和真机屏幕观感需在 iPhone 上另行测量。

## 参考来源

- 比例与轮胎以 [FIA 2026 概念说明](https://www.fia.com/news/new-era-competition-fia-showcases-future-focused-formula-1-regulations-2026-and-beyond) 和 [Pirelli 2026 轮胎介绍](https://press.pirelli.com/pirelli-reveals-2026-f1-tyres-a-fresh-logo-design-and-new-compounds) 为背景。
- 造型研究参考 [Autosport 技术观察](https://www.autosport.com/f1/news/newey-extreme-aston-red-bull-mercedes-early-technical-trends-f1-2026/10794309/)、[PlanetF1 侧箱对照](https://www.planetf1.com/features/audi-f1-red-bull-rb22-f1-2026-sidepod-design) 和 [Motor Sport Magazine 技术分析](https://www.motorsportmagazine.com/articles/single-seaters/f1/mph-f1-design-innovations-revealed-which-will-make-the-difference-in-2026/)。
- 环境辐射使用 Greg Zaal 的 [Studio Small 03](https://polyhaven.com/a/studio_small_03)，按 [Poly Haven 的 CC0 许可](https://polyhaven.com/license) 使用。生成脚本校验 1K Radiance 文件的 SHA-256 后再进行预滤波。
