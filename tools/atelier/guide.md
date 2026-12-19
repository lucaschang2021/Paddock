# Paddock · 2026 赛车图鉴

把文件解压到同一个目录，打开 [Index.html](Index.html)。首页的三张缩略图可以对照 W17 的正面、座舱和全车。往下滚动可以同时切换 11 支车队的机位。点击任一照片查看原尺寸 PNG。

- [独立三维展厅](Paddock-Atelier.html) 可单独复制，用支持 WebGL 2 的 Edge 或 Chrome 打开。拖动旋转，按住 Shift 拖动平移，滚轮缩放，双击复位。在触摸屏上用双指缩放、平移。
- 选择车队后可以更换赛季和分站涂装，调整漆种、颜色和光泽。第一个色块恢复原漆。相机图标可查看原漆光追图，左右方向键切换，双击或捏合放大。按 Esc 返回。
- [全阵容大图](Grid-2026.png) 适合快速比较各车队的设计。想仔细观察参考图里的金属质感，先打开 [W17 正面](Studio/W17-front.png) 和 [座舱俯视](Studio/W17-cockpit.png)。
- 另有三张 W17 特写，分别展示 [前翼的碳纤维](Studio/Details/W17-wing.png)、[轮组与制动盘](Studio/Details/W17-wheel.png) 和 [侧面车漆](Studio/Details/W17-side.png)。同目录有对应的 Blender 工程。
- [同色试漆](Index.html#finishes) 固定 W17 侧箱、蓝灰色底漆 `#7294A7`、79% 光泽、机位和灯光。左右选好漆种后拖动中线，可以比较反光范围与角度色。键盘可用方向键调节。每侧的原图和 GLB 链接都会跟随选项。单文件展厅与 iOS 在光追样片内提供相同的试漆。

## 选择合适的文件

| 用途 | 文件 | 内容 |
| --- | --- | --- |
| 查看和量取外观几何 | STEP/*.step | AP214 毫米制装配，每台车 12 个分组，包含颜色和零件名称 |
| 在其他三维软件中打光、布景 | GLB/*.glb | 自包含 glTF 2.0，内嵌 4K 贴图和两套涂装，单位为米 |
| 继续调整机位、材质和灯光 | Studio/*.blend | Blender 5.0 场景，已打包环境光和车漆，按 F12 用 Cycles 渲染 |
| 直接查看原漆细节 | Studio/*.png、Studio/Details/*.png | 11 台车的全车、正面与座舱共 33 张光追图，另有 3 张 W17 特写 |
| 比较同色的六种配方 | Finishes | 6 张同一机位的 2048 像素光追图和对应的 6 个 4K 贴图 GLB |
| 查模型尺寸和零件位置 | [整车尺寸](Checks/Models.csv)、[零件明细](Checks/Parts.csv) | CAD 回读外包尺寸、前后轮距、轴距、每个零件的装配组、包围盒、颜色和几何体积 |
| 核对几何与资源 | Checks、STEP/Grid.json、GLB/Validation.json | 实体回读、曲面采样、网格、场景和浏览器检查 |
| 修改车体参数并重建 | 压缩包内 Source/tools/atelier | 起点是 grid.py。重建说明在 Source/docs/frontend/ATELIER.md |

车模馆内的倒影、金属与清漆高光会跟随相机和调漆变化。光追图来自同一批模型，固定展示原始分站漆和同色试漆。用自己配的颜色渲染新图，可按压缩包内 `Source/docs/frontend/ATELIER.md` 的调漆示例重建。STEP 的基础颜色用于分辨部件。外部 GLB 查看器的环境灯和材质扩展支持决定最终观感。

整车尺寸均为 STEP 文件中装配完毕的显示模型外廓值。每个实体的边界分别按 X、Y、Z 三轴记录，坐标单位为毫米，X 负向朝前，Z 轴朝上。体积以立方毫米表示，含简化的封闭车身。不能用单件体积加总推算车重。

这些车是非官方外观研究。尺寸依据公开资料和参考照片估算，曲面的自洽性检查不代表厂方尺寸精度。连接位置存在必要的搭接。模型供观察和设计使用，不适合用作工程制造、车辆动力学、气动或安全验证依据。

照明环境使用 Greg Zaal 提供的 [Studio Small 03](https://polyhaven.com/a/studio_small_03)，遵循 [CC0](https://polyhaven.com/license)。
