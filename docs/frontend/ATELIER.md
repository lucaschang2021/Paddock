# Paddock 车模馆

在 iOS 的车模馆或独立文件 `Paddock-Atelier.html` 里选车。默认展示分站设计，也可切换赛季涂装。拖动旋转，双指捏合缩放，双指平移，双击复位。电脑上用滚轮缩放，按住 Shift 拖动平移。每台车分别保存漆色、涂装、漆种与光泽。相机按钮打开原漆全车、正面或座舱样片，双击或捏合可放大。关掉样片会回到原先的调漆状态。

`Index.html` 是包含外部文件的离线图鉴，与 `Studio`、`STEP`、`GLB`、`Finishes` 和 `Checks` 放在同一个目录。照片可点开看原图，切换上方机位可以横向比较 11 台车。三维展厅本身是单个 HTML，含全部实时资源、33 张样片和 6 张车漆对照，可独立复制。它需要 WebGL 2 和 DecompressionStream，全程无外部请求。浏览器限制 file URL 存储时，当前会话仍可调漆。可直接使用 `?team=mercedes&view=5` 查看正面，或用 `?team=mercedes&photo=cockpit` 打开座舱样片。

在光追样片内打开「同色试漆」。六次独立渲染都采用 W17 的同一侧箱、同一组灯、79% 光泽和蓝灰色底漆 `#7294A7`。左、右选单可自由组合，拖动图中分界线即可比较。试漆时保留各队的调色设置。图鉴页另有各配方的 PNG 和 GLB 下载链接。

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

每台车可选择 6 种漆面和 11 个观察角度。座舱俯视便于检查安全带、开关、碳纤维和覆盖件边界。前翼视角可以核对 W17 两种涂装的差别。分解视角将前后翼、左右侧箱、轮组、底板等组件沿各自轴向移出，方便观察连接位置。

## 文件分工

- **STEP** 采用 Open CASCADE 写出的 AP214 装配体，毫米制，Z 向上。保留 12 组部件名、实体、曲面和基本颜色。按零件量取尺寸时以 STEP 为准。赛车图案、反光与织物纹理属于显示材质。
- **GLB** 采用 glTF 2.0，米制，Y 向上。嵌入两套 4096 像素见方的颜色及金属度、粗糙度纹理，附清漆扩展。支持 [材质变体](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_variants/README.md) 的查看器可以切换分站和赛季涂装。珍珠釉与双色漆用 [薄膜干涉扩展](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_iridescence/README.md)，外部查看器的扩展支持和环境光会影响外观。
- **Studio** 存放原始 PNG 和可编辑的 Blender 5.0 场景。每个场景内嵌环境光和车漆贴图，已设好 Cycles 机位与实体灯光。工程可独立打开。投影、灯阵、相机和底漆可在工程中继续修改。
- **Checks** 存放曲面一致性检查、场景回读记录与离线界面截图。`Models.csv` 是从装配后的 STEP 外廓与四个轮胎中心读出的模型尺寸，`Parts.csv` 记录各实体的颜色、三轴范围和几何体积。带搭接的实体体积不应用来估算车重。各装配组的数量见 `STEP/Grid.json`。glTF 标准检查结果见 `GLB/Validation.json` 与 `Finishes/Validation.json`。

## 几何边界与渲染

`tools/atelier/grid.py` 定义逐车队截面、翼型、进气口、散热、轮辐和长度参数。控制网坐标采用毫米、Y 向上、负 X 向车头。车轮总成等适合复用的零件由 `assembly.py` 管理，前轴位置随车型调整。当前设计采用 3290 或 3390 mm 的轴距估值。车身壳体为周期 B 样条曲面，轮圈与轮胎由轮廓旋转构成，用实体闭合端部。STEP 输出与实时三角网格使用同一组控制点。

这是外观与装配展示模型。未取得厂方生产图纸、扫描数据、涂料反射光谱或结构公差。若干部件在连接处有意搭接。零件闭合、曲面取样和坐标量化检查只能验证模型自身的一致性。工程不覆盖完整动力系统、载荷、干涉公差、悬架动力学、碰撞、气动验证或生产加工。

- `sculpt.py` 生成含 1 组公用零件与 11 组差异零件的二进制网格。每顶点 16 字节，坐标步长 1/8 mm，法线和环境遮蔽随顶点存储。用 Embree 沿余弦加权半球发射 128 条采样射线。量化后删除退化面。
- `floor_light.py` 以每台车完整三角网格的真实遮挡积分 4 面灯和近地半球光，输出 11 张 512 × 256 单通道光照损失图。静态装配可复用这组地面阴影，分解时关闭。另从地面下方绘制半分辨率镜像，按距离、入射角和地面粗糙度模糊倒影。
- `finishes.glsl`、`liveries.glsl`、`surface.glsl` 与 `plate.glsl` 同时生成 WebGL 和 Metal 代码。色彩在线性空间中计算，包含 8 级 GGX 预滤波环境、有限尺寸矩形灯、底漆与清漆两层反射、斜纹碳布、粗糙橡胶与阳极氧化金属。珠光与双色漆在实时端用三个波长近似薄膜干涉。空棚底图是用相同灯组独立渲染的地面与雾，投射到场景坐标中。车身在每次交互时重新着色。修改这些模块后运行 `build.py`，请勿直接改生成的 `Atelier.metal`。
- `photography.py` 用 [Cycles Principled BSDF](https://docs.blender.org/manual/en/5.0/render/shader_nodes/shader/principled.html) 重建车漆和材料，计算多次弹射、遮挡、玻璃质清漆反射、碳纤维凹凸、胎面颗粒、湿地和体积雾。正面、座舱、全车使用各自灯位与机位。原漆样片固定保留这组光追结果。实时调漆使用物理近似，静帧不会随调漆变化。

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
& $py tools/atelier/floor_light.py
& $py tools/atelier/step.py "$out/STEP"
& $py tools/atelier/glb.py "$out/GLB" --size 4096
& $py tools/atelier/glb.py "$work/close" --team mercedes --size 6144
& $bpy tools/atelier/plate.py $stills --hdri $hdr
& $bpy tools/atelier/photography.py "$work/close/W17.glb" $studio --hdri $hdr --view front cockpit hero --width 2688 --samples 100 --save --stills $stills
& $bpy tools/atelier/photography.py "$work/close/W17.glb" "$studio/Details" --hdri $hdr --view wing wheel side --width 2368 --samples 80 --save
Get-ChildItem "$out/GLB" -Filter "*.glb" -File |
  Where-Object { $_.BaseName -ne "W17" } |
  ForEach-Object {
    & $bpy tools/atelier/photography.py $_.FullName $studio --hdri $hdr --view hero cockpit front --width 2080 --samples 64 --save-hero --stills $stills
    if ($LASTEXITCODE -ne 0) { throw "Rendering failed for $($_.Name)" }
  }
& $py tools/atelier/build.py "$out/Paddock-Atelier.html"
& $py tools/atelier/catalogue.py $out
```

单车试制时可在 `step.py`、`glb.py` 后加 `--team mercedes`。光追设备可指定 `--device CUDA`、`--device METAL` 或 `--device CPU`。指定 `--season` 渲染赛季涂装。另支持 `--view wing wheel side paint`、`--no-haze` 与仅生成工程的 `--save --no-render`。

## 调漆与同色样片

要把自选漆色交给 Cycles，记下车模馆的六位颜色、漆种和光泽百分比，使用单独的目录。漆种按展厅菜单从 0 到 5 依次为高光清漆、丝缎哑光、金属银粉、珍珠釉、双色变色漆和液态铬。以下命令可生成自定颜色的 GLB、整车光追图和可编辑工程。

```powershell
& $py tools/atelier/glb.py "$work/custom" --team mercedes --colour 7294A7 --finish 4 --gloss 79
& $bpy tools/atelier/photography.py "$work/custom/W17.glb" "$work/custom" --hdri $hdr --view hero --save
```

重建完整的六组对照时使用以下命令。重新运行 `build.py` 将新图嵌入独立展厅。

```powershell
$proofs = Join-Path $out "Finishes"
New-Item -ItemType Directory -Force -Path $proofs | Out-Null
$names = @("enamel","satin","metal","pearl","flip","chrome")
for ($i = 0; $i -lt $names.Count; $i++) {
    $name = $names[$i]
    $dir = Join-Path "$work/comparison" $name
    & $py tools/atelier/glb.py $dir --team mercedes --colour 7294A7 --finish $i --gloss 79
    if ($LASTEXITCODE -ne 0) { throw "Baking failed for $name" }
    & $bpy tools/atelier/photography.py "$dir/W17.glb" $dir --hdri $hdr --view paint --width 2048 --samples 72 --stills $dir
    if ($LASTEXITCODE -ne 0) { throw "Rendering failed for $name" }
    Copy-Item -LiteralPath "$dir/W17.glb" -Destination "$proofs/$name.glb"
    Copy-Item -LiteralPath "$dir/W17-paint.png" -Destination "$proofs/$name.png"
    Copy-Item -LiteralPath "$dir/W17-paint.jpg" -Destination "$stills/Finish-$name.jpg"
}
& $py tools/atelier/build.py "$out/Paddock-Atelier.html"
```

## 验证

```powershell
& $py tools/atelier/verify.py $out --step --glb
node tools/atelier/glb-check.cjs "$out/GLB"
node tools/atelier/glb-check.cjs "$out/Finishes" --finishes
& $bpy tools/atelier/scene_check.py $out --test-render "$work/reopened.png"
node tools/atelier/check.cjs $out
node tools/atelier/catalogue-check.cjs $out
& $py tools/atelier/pack.py $out --hdri $hdr
```

`verify.py` 按零件验证网格闭合、朝向、索引和量化误差，独立比较 Open CASCADE 求值与显示曲面采样。回读 STEP 时逐件检查分组、名称、颜色、闭合性和体积，回读 GLB 时检查两套涂装和材质扩展。光照边界和每个轮胎接地点也有检查。两套浏览器测试在禁网状态运行。图鉴检查同时输出 `Grid-2026.png`。iOS 在 macOS 上运行 `swift test` 和仓库的 `ios-simulator.yml`，检查 Swift、Metal 与原生车模馆交互。设备能耗、持续帧率和真机屏幕观感需在 iPhone 上另行测量。

## 参考来源

- 比例与轮胎以 [FIA 2026 概念说明](https://www.fia.com/news/new-era-competition-fia-showcases-future-focused-formula-1-regulations-2026-and-beyond) 和 [Pirelli 2026 轮胎介绍](https://press.pirelli.com/pirelli-reveals-2026-f1-tyres-a-fresh-logo-design-and-new-compounds) 为背景。
- 造型研究参考 [Autosport 技术观察](https://www.autosport.com/f1/news/newey-extreme-aston-red-bull-mercedes-early-technical-trends-f1-2026/10794309/)、[PlanetF1 侧箱对照](https://www.planetf1.com/features/audi-f1-red-bull-rb22-f1-2026-sidepod-design) 和 [Motor Sport Magazine 技术分析](https://www.motorsportmagazine.com/articles/single-seaters/f1/mph-f1-design-innovations-revealed-which-will-make-the-difference-in-2026/)。
- 环境辐射使用 Greg Zaal 的 [Studio Small 03](https://polyhaven.com/a/studio_small_03)，按 [Poly Haven 的 CC0 许可](https://polyhaven.com/license) 使用。生成脚本校验 1K Radiance 文件的 SHA-256 后再进行预滤波。
