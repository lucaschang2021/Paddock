# 赛道版离线转移

完整包会同时保留创意版。解压后请让 `Paddock-Track.html`、`Paddock-Track.cmd`、`Track` 和 `Source` 保持在同一级目录。打开 `Track/Track.html` 进入图鉴，打开 `Paddock-Track.html` 进入独立展厅。图片均为项目渲染。公开照片只用于对照和机位标定。

在 Windows 上用 `Paddock-Track.cmd` 启动本机光追。启动器会在交付目录旁查找 `Engine`，并使用已安装的 Node.js。缺少引擎时可直接看离线展厅。引擎、Blender、浏览器、Python 环境、字体和 Node 模块需提前备好。创意版说明见 `Source/docs/frontend/ATELIER.md`。如附带赛道版说明，位置为同目录的 `ATELIER_TRACK.md`。

在 `Track/Review.html` 点击「叠加轮廓」查看车身外缘和结构分界。选择同画幅的本机实拍后可拖动分界线与渲染对照。自选片按裁切比例显示，机位未知时不显示原片的偏差。侧拍选「鼻锥与 Halo」，再切换原始五点、鼻锥上缘、Halo 前弓和空速管。斜拍选「鼻锥对照」。橙线为上版外壳，青色虚线为外壳被翼脚、致动器等挡住的部分。斜拍的「逐点查看」列出每个标记的读数和装车后看到的首个零件。遇到检测范围末端或有遮挡的情况，结合完整车身判断。公开包不包含参考照片。

## 白模和可复核工程

- `Track/White/Index.html` 可离线翻看全部车队。在“同机位对照”切换外形、装配、反射线和线框。左侧默认显示本车原版，也能指定另一辆车的精修白模。右侧始终显示所选车队的精修版。拖动分界线或用方向键比对。`Comparison.jpg` 是便于快速浏览的拼图。`Details.jpg` 汇集十一处机械微距，每张下方的横线是这张图的独立标尺。每车 20 个白模机位配上 10 组反射线与 10 组线框，合计 440 组。点“微距”可检查一处按车型选择的机械件，标尺按正交投影计算。展开“看 11 台车的同一部位”，可查看本车原版与全车队精修版的同机位缩图，点任意可选缩图即可将其带回大图左侧。
- `Track/White/<车型>.blend` 是 Blender 5.2 制作的独立场景，以米为单位。前轴位于 X 原点，后轴位于正 X 方向，左为正 Y，地面为 Z = 0。第 1 帧展示弯道构型，第 25 帧展示低阻构型。打开视图层 02 可观察曲面反射线。动作按外观估计。
- `Actuation.json` 由 Blender 逐个打开白模并读取第 1、4、7、10、13、16、19、22、25 帧得到。车体坐标沿 X 向后，按工程约定 Y 正向标作左侧，Z 向上。倾角按杆身长轴从车内指向轮端计算。活动段横向跨度来自停车姿态的网格投影。可在源码根目录用 `blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/atelier/white_pose_check.py -- <白模目录> <输出路径.json>` 只读复核。演示角度不代表实车遥测。
- `Details.json` 记录微距机位、隐藏件数、射线可见性、字模高度和对应的工程散列。SF-26 展示卡钳时隐藏左前轮外侧组件。MCL40 展示前翼铰销和止推垫圈时隐藏左前翼端板及第一襟翼外段。其余九台取完整装配。独立工程仍保留所有零件。在 Blender 5.2 后台运行 `white_micro.py` 可复现这组图，程序仅在内存中调整机位和掠射光。
- `Measurements.json` 对应逐车包络、机构姿态和实拍误差。`Continuity.json` 记录从同一份 STEP 读回的内部曲率与对称度。`Source/audit_report.md` 为动工前的诊断，`Source/upgrade_log.md` 说明了后续差异和限制。私人原片和旧版基线不随包转移。
- 在本地创作目录回退前，先关闭 Blender，执行 `python tools/atelier/white_snapshot.py <基线目录>` 复核原件摘要。回退单个已登记的工程需另外传入 `--restore Track/White/车型.blend --replace-sha 当前文件的完整SHA256`。会覆盖指名的当前工程，并使原导出摘要失效。保存独立编辑后先重新导出对应的图片和检查数据，再打包。

## 验收已收到的文件

在解压后的交付根目录运行下列 PowerShell 命令。前四行仅用 Python 3.12 标准库。最后一行检查可选的桌面引擎，需要 Node.js 与本机 `Engine`。若仍保留压缩包，请把第四行路径替换为实际 ZIP 位置，同目录要有同名的 `.zip.sha256`。

```powershell
$tool = 'Source/tools/atelier'
python "$tool/road_assets.py" Source/Road
python "$tool/verify_track_package.py" .
python "$tool/verify_track_package.py" ../Paddock-Atelier-2026.zip
.\Paddock-Track.cmd --check-files
```

目录检查只读已发布的赛道资源，私人截图和自选漆继续保留在本机。ZIP 检查还会逐项读取全包，核对 CRC、内部文件清单和整包摘要，不向磁盘解压文件。Blender 工程按已有渲染记录校验摘要。重新打开工程、追加集合和复查内嵌素材路径需使用 Blender。校验和可发现传输损坏。核对来源时请另行比对交付方提供的整包 SHA-256。

## 从随包源码重建

下面的命令从同一交付根目录执行，建议在工作副本操作。先按随包文档备齐 `requirements.txt` 中的 Python 依赖和用于验证的 Node 模块。环境变量对当前 PowerShell 会话有效。执行创意版命令前切回 `studio`。

```powershell
$env:ATELIER_SERIES = 'track'
$tool = 'Source/tools/atelier'
$hdr = 'Source/studio_small_03_1k.hdr'
$road = 'Source/Road'
python "$tool/road_assets.py" $road
python "$tool/verify.py" Track --step --glb
python "$tool/track_port_check.py" Track
node "$tool/glb-check.cjs" Track/GLB
python "$tool/build.py" Paddock-Track.html
python "$tool/audit_track.py" Track
python "$tool/track_nose_check.py" Track
python "$tool/white_noses.py" Track
python "$tool/white_roots.py" Track
python "$tool/track_root_check.py" Track
python "$tool/nose_registration.py" Track/Checks/Nose.json
python "$tool/track_bridge_check.py" Track
python "$tool/track_outlines.py" Track
python "$tool/track_review.py" Track --strict
python "$tool/track_book.py" Track --strict
```

`build.py` 也会刷新随包 `Source/Paddock/UI/Atelier.metal`。`audit_track.py` 根据随包标定史重建对照页。`track_book.py --strict` 需要两套展厅入口、全部赛道版图片、工程与对照图齐备。

复查鼻锥时，从整车目录读取手机网格和标定参数。保持 `ATELIER_SERIES` 为 `track`。先生成 `Checks/NoseVolume.json`，再用 `white_noses.py` 补上 `White/Noses.jpg` 的校验值，最后更新 `Checks/Outlines.json` 与对照页。更换截面后需重新导出手机网格和图像，再运行这组命令。重现前一轮鼻锥和配套机构的装配可在 Python 中使用 `mount(race_parts(car, prior_nose=True))`。保留原机位才能比较覆盖量与遮挡。

只回看这次鼻锥后段、Halo 和空速管修改前的装配，可用 `mount(race_parts(car, prior_root=True))`。重新测量时，先用 `white_roots.py` 生成三张同机位对照图，再运行 `track_root_check.py` 核验装配摘要、实体尺寸、车身与探头间隙。它会核对工程目录内的 STEP、GLB 和手机文件。基于同一张照片的明暗边界和手读标记都保存在 `Checks/Nose.json`。禁止把测量像素当作实车尺寸。

仅制作电脑留有历史侧拍裁片和原照片。可以用 `track_forebody_review.py <Track> <latest> <参考图目录>` 重新生成私人审片页，再用 `node track-forebody-check.cjs <latest/audit/FrontStudy.html>` 核对明暗外观、分屏与图像边界。公开图鉴及其验收不依赖这份本机档案。

## 贴花与材质复核

在 Windows 的 RTX 2060 上，赛道贴图使用 Direct3D 11，以 1,024 行为一条带写成 8,192 × 8,192 像素的图集。重烘时要匹配原来的渲染后端和条带高度。即使模型、镜头和着色公式相同，不同的栅格化实现也可能在边界处产生字节差异。先检查一辆车，逐项比较 GLB 中的顶点属性、索引、UV 及各个图层。

下面的第一条命令只核验已有的 11 张印刷图，并重新生成来源清单。之后的可选命令演示如何在已备份的工程中只重烘奥迪。GLB 更新后，需要重新生成该车主工程，再生成与它关联的机位、影片及相应的检查记录。

```powershell
python "$tool/track_marks.py" --report-only --report Track/Checks/Impressions.json
$env:ATELIER_UV_DEVICE = 'd3d11'
$env:ATELIER_UV_ROWS = '1024'
python "$tool/glb.py" Track/GLB --team audi --size 8192 --paints
```

侧拍、斜前和辅助镜头的光照参数分别保存在 `profile_return.py`、`track_reflector.py` 和 `track_daylight.py`。制作时将光源拆成独立组，测量各个区域的反射后调整整盏灯的强度及颜色。重现成图时无需访问实拍文件。实拍标定、散射假设和灯位只能近似复现特定条件下的外观，不能视作对车队真实车漆成分的测量。

当本地仍有 `assets_ref/index.json` 里登记的原照片时，可运行 `python "$tool/track_light_levels.py" Track <参考照片根目录>` 复算 `Checks/LightLevels.json`。正侧比较轮圈、轮胎、背鳍、侧箱、鼻锥及翼面的亮度分位值和通道均值，侧箱权重为二。辅助斜拍根据镜头和 GLB 第一交点分成五类，排除明显遮挡。数值是 8 位图像码值差，不是色差仪读数。原照片不随包附送。

`track_shutter.py` 按 CAD 零件名区分转动和固定的制动硬件。混合材质网格上使用按顶点编号绑定的 Hook 修改器。轮胎的形态键沿着接地后的表面移动。第 2 帧为摄影中心，快门内另外检查四个时刻。转角速度、曝光和局部匀速假设只用于重现照片。需要逐车查看敞开轮毂时，可运行 `python "$tool/track_spindle_probe.py" Track Spindle.webp --blender blender --centre --verify`，需要有完整的侧拍工程及白模的投影依赖。会输出一张静置与转过 18° 的对照图及配套 JSON。导流片、卡钳固定件和管线位置在 Blender 求值后检查。

`Checks/CameraHead.json` 使用 `camera_targets.json` 的标点比较横杆、天线与基座。在侧视和斜视报告齐备后，可用 `python "$tool/track_pose_study.py" Track` 重算 `Checks/WheelPose.json`。此项使用实装轮胎单独重估透视。发布镜头与实拍残差统计仍按原机位计算。

镜组需先准备 `Side.json`、`Angles.json`、`WheelPose.json` 和车队印刷图。执行 `python "$tool/track_mirror_check.py" Track/Checks` 更新 `Mirrors.json`。各车的 `alignment` 依次列出侧面、固定斜拍和轮胎约束斜拍的像素偏差。`mirror_targets.json` 保存换壳前、第一次试装的旧测量和印刷区外摘要。重新生成时保持该基准不变。视线检查采用装配姿态，并按检查口径移除轮组。

前翼端板的复查要在重建 `Atelier.mesh` 并用同一网格生成 `WheelPose.json` 后运行。核对源网格和手机网格的接合，再生成平行机位下的白模、反射纹与线框。图版直接读取装配几何，无需另存旧工程。

```powershell
python "$tool/track_endplate_check.py" Track/Checks
python "$tool/white_wall.py" Track
python "$tool/track_rear_check.py" Track/Checks
python "$tool/white_stern.py" Track
```

奔驰俯视工程的 4,724 个指定面与 4 个头枕字牌网格由 `track_seat.py` 验证。检查步骤含主体顶点、面序、饰面区域、各字牌实体封闭性和高度。头枕字牌不写进轻量网格或 STEP。重做后须同步检查 `W17-cockpit.json` 的脚本摘要与面数。

尾翼复核需可用的印刷原稿。`rear_targets.json` 使用 1,200 像素宽的巴林行图，保留原读数、取样行、两轮胎上弧、图案边界与新旧装配摘要。`Stern.json` 检查 11 台车的源网格和实装网格。`White/Stern.jpg` 的对比图只对白色检测外观调整显示，模型保留原始材质。重做检测后应同步重新生成图版并复验摘要。

`endplate_targets.json` 保留照片上的取样点、遮挡标记及改动清单及两版去掉后视镜之后的整车网格摘要。若整车几何已变化，请先查明摘要变化来自哪些零件。不要直接用新读数覆盖原始测量。手机端的壁脚和翼端接合使用已量化的顶点复算。

`python "$tool/track_steering.py" Track/GLB --studio Track/Studio --report Track/Checks/Steering.json` 读取车轮轮廓和对应机位，检查 768 × 432 px 图上的拟合残差。实拍转向仅作用于斜拍演示。照片与 CAD 之间的比例和透视差异仍需结合正侧及俯视分析。

在 `StationDetails.json`、`W17-Registration.json` 与手机网格同步后运行 `python "$tool/track_camera_plan.py" Track`。核对 `Checks/CameraPlan.json` 中的七件更改、两根天线的饰面、量化前后座圈的埋入和露出量以及 `White/CameraPlan.jpg`。相机、后翼与前翼按倒序回放，才能和后视镜阶段的原始装配摘要逐项比对。

## R26 巴林侧箱

打开 `Track/R26-Bahrain.html`。用斜前、高机位、后斜、白模、斑马纹和线框查看同机位换装。前两幅照片的外缘用于拟合侧箱。后斜照片用于观察字标、涂装分界和反光，画面下方列出透视扰动结果。要与实拍擦看，请在当前机位读入对应的原始文件。页面会核对文件摘要。

`Track/Studio/R26-angle.blend` 的自定义场景属性 `R26 • Bahrain sideboxes` 同时控制两侧外壳与紧固件。切换不会覆盖主场景。斜前和高机位的带漆示例采用巴林试装件，其余机位和整车 STEP 仍保留基准侧箱。第三天后斜和三种诊断机位移除了只在前期测试使用的测压架。

iPhone 与离线展厅默认展示原版，选中 R26 后可以切换到巴林侧箱。`Atelier.fit` 包含六段改变的字节及对共用资源的引用。用随包的主资源即可核对完整性。换装不会修改主车库或常规相册。

```powershell
$env:ATELIER_SERIES = 'track'
python "$tool/track_r26_mobile.py" Track
python "$tool/ray_probes.py" $probe --bahrain
node "$tool/ray-check.cjs" $probe Track/Checks/R26-Returns.json --bahrain
```

以上命令用于在具备几何与 Embree 环境的源工程中重建选装数据。将 `$probe` 指向单一临时目录，核对成功后可释放其中的 `audi-fit.bin`。如仅复核交付内容，运行整包校验即可，不必重建。安装 `Track/STEP/R26-Bahrain.step` 时，在原车上替换 `Track/Checks/R26-Bahrain.json` 的 `parts` 所列 66 件。复用其余所有零件和车身坐标系。可单独检查切换状态、局部自交与接触关系。

```powershell
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python "$tool/track_r26_interface.py" -- Track
node "$tool/track-r26-check.cjs" Track
```

如具备本地标定图，令 `$ref` 指向包含 `gp-audi-4.webp`、`gp-audi-6.webp`、`bahrain-06-audi.webp` 和 `test-2.jpg` 的目录。下面两条命令只读回已交付的交换件、相机和照片，不修改场景。外部原图不随包分发。

```powershell
python "$tool/track_r26_check.py" Track $ref
python "$tool/track_r26_witness.py" Track $ref
```

## AMR26 巴林百叶

打开 `Track/AMR26-Vents.html#survey`。拖动分界线检查高机位、对侧斜照和后上方的模拟机位，再到白模、斑马纹和线框查看相同区域。横截面显示两片壳体相对车身中线的距离。上壳、下壳和紧固件应同时装配。

在 `Track/Studio/AMR26-survey.blend` 的自定义场景属性中切换 `AMR26 • Bahrain vents`。保留 `AMR26-hero.blend` 在同一目录。整车 STEP 与 GLB 保留原版。换装 STEP 时以 `Track/Checks/AMR26-Vents.json` 的件号和坐标为准，替换 `Track/STEP/AMR26-Vents.step` 中的 66 件。

iPhone 与离线展厅按需从 `AMR26.fit` 还原改型与反光数据。交付件可用以下命令复验。

```powershell
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python "$tool/track_amr_interface.py" -- Track
node "$tool/track-amr-check.cjs" Track
```

有 `bahrain-16-aston_martin.webp` 和 `bahrain-01-aston_martin.webp` 两张标定原图时，可在源工程用 `python "$tool/track_amr_check.py" Track $ref` 复算，或在换装页载入对应机位的原图。后上方为辅助观察机位。两张原图均参与了造型判断，车号和当日开口状态可能不同。

如需从几何源重建手机换装数据，请复用前一节的探针目录。以下命令仅适用于已配置几何环境和 Embree 的源工程。

```powershell
$env:ATELIER_SERIES = 'track'
python "$tool/track_r26_mobile.py" Track --car AMR26
python "$tool/ray_probes.py" $probe --vents
node "$tool/ray-check.cjs" $probe Track/Checks/AMR26-Returns.json --vents
```

复核成功后，可释放临时文件 `aston_martin-fit.bin`。普通整包校验直接核对这两个车队换装后的六组数据，无需重建。

## 高机位的路面与表面

打开 `Track/Review.html`，选「结构比对」，展开「实拍与渲染的明暗」。该表读取 `Track/Checks/LightLevels.json`。选择未经登记的图片会自动收起原片读数。

`Track/Checks/SurveyMarks.json` 保留五台车的路面读数和七台车的局部表面读数。随包检查器会重算误差并核对原照摘要、渲染摘要和测量脚本。有本地参考照片时可运行 `python "$tool/survey_marks.py" Track <参考照片根目录>`，复算当前图片的取样。初稿只保存取样值和图像摘要。

按宽 960 px 统一缩放后，W17 的六个鼻锥窗口和 MCL40 的四个进气口窗口各读亮度的第 28 与第 79 百分位。MAC-26 在 y 大于 221 的区域计数，绿色通道大于 68 且比红、蓝通道分别高出 22 和 18 以上。轮圈测量把像素射线与靠近相机的轮面相交。轮心、轮辐区和橡胶分别取半径 0 至 55、70 至 155 和 253 至 339 mm。VCARB 03 与 VF-26 另取 218 至 392 mm 的区域，统计红和绿通道均比蓝高 36 以上的像素。车轴投影、倾角和曝光误差会影响这些读数。各区域分开记录，面积和灰度不可相加。

`track_test_surface.py` 只作用于指定高机位。锁止件、轮辐、外盘、轮胎和卡钳保留其运动归属。转动快门的参数用于近似照片中的相对位移。单张照片无从独立测定实际车速与曝光时长。

## 车模与机位

每辆车的独立主工程位于 `Track/Studio/<车型>-hero.blend`。其余机位通过 Blender 相对路径复用这个文件中的网格和贴图。机位、材质覆盖、车轮滚动形变和灯带动画仍可分别编辑。移动时请保持 `Studio`、`Profiles`、`Sweeps` 三个目录的相对位置。需要修改通用车身时，先在主工程中编辑。只想改变某台相机的外观，可编辑该机位中按对象指定的材质。

W17 正面和座舱俯视的附加灯组在 `track_bench.py` 中。两景分别含 3 盏和 15 盏附加灯。外部库、轮胎、湿地和布光参数随对应机位检查。修改后请重新渲染有变动的机位并核对 JSON 中的资源摘要。

用 Blender 5.2 后台打开全部工程，检查外部库、贴图、几何与三角面数。没有检漆影片时去掉 `--sweeps`。

```powershell
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python "$tool/track_library_check.py" -- Track --sweeps
```

仅试拍一张图时省略 `--save`，即可在固定预览位置覆盖上次输出。先把 `$env:ATELIER_WORK` 设为工作盘上的专用目录。示例中的 `$preview` 每次指向同一个位置。保存机位工程时，需要先在对应的 `Studio` 目录生成同一 GLB 的主工程。若修改模型、相机或漆面，请同步更新受影响的成片、手机 JPEG、印刷稿、测量报告和图鉴后再封包。

```powershell
$preview = Join-Path $env:ATELIER_WORK 'latest/studio'
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python "$tool/track_studio.py" -- Track/GLB $preview --road $road --hdri $hdr --cars W17 --views front
```

重拍整组巴林侧视时，请在工作副本使用 3600 像素宽度。脚本为 11 台车分别保存成片、工程和记录，集齐后生成 `Track/Checks/Profiles.json`。重拍会更新对应文件，完成后重新生成图鉴。

```powershell
blender --background --python "$tool/track_profiles.py" -- Track/GLB Track/Profiles --road $road --hdri $hdr --width 3600
python "$tool/track_book.py" Track --strict
```

## 组装完整交付

下面使用 `--link-assets` 在同一卷上共享模型、光照、纹理和影片的底层数据。直接改写二进制文件会同时改变两个路径的内容，重新生成时请复核安装结果。来源文件和清单各自可编辑。跨卷转移请携带完整 ZIP，解压后的文件独立于制作环境。

在代码仓库根目录运行时，`$grid` 指向已生成两套成果的同一个目录。安装只复制桌面源码、已生成的应用资源、道路光照和两个启动器。打包还需要创意版原有清单与赛道版成片、工程和验收记录。两个命令都需要 `--track` 和 `--road`。不传这两个参数时沿用原有创意版流程。

```powershell
$grid = 'Grid'
$hdr = 'Lighting/studio_small_03_1k.hdr'
$road = 'Lighting/Road'
python tools/atelier/pack.py $grid --hdri $hdr --track --road $road --install --link-assets
python tools/atelier/verify_track_package.py $grid --installed
python tools/atelier/pack.py $grid --hdri $hdr --track --road $road --work "$env:ATELIER_WORK/latest/pack"
python tools/atelier/verify_track_package.py "$grid/Paddock-Atelier-2026.zip"
```

- `Track/Structure.html` 支持逐车灰模、实色视图和截面测量。整车截面来自 STEP，使用同一模型三角网格求交的线段以橙色标出。左侧箱每隔 25 毫米的横截面可从 `Track/Sections.html` 与 `Track/DXF` 查看。照片无法确定的内部结构和尺寸采用模型估计值。
- `Track/Checks/NosePorts.json` 将 41 条鼻尖探测线在 STEP、GLB 和手机网格上的首次命中距离并排列出，单位为毫米。开口深度是模型估计值。
- 11 台车各有全车、前视、座舱、特写、侧面、赛道与结构机位，另有三款特调。每台共十张 PNG 及对应的摄影记录和手机 JPEG。前六个常规机位与三款特调共用九个可编辑 Blender 工程，结构机位由同一主车与标定参数生成。可从图鉴的复审入口查看。
- 图鉴的同车号参考来自 `Source/tools/atelier/same_number.json`。其中记录 11 台车的车号、车手、公开照片链接和摄影署名。原站照片不随包转移。
- 可选巴林侧拍单独成组。每辆车在 `Track/Profiles` 中各有同名 PNG、Blender 工程和 JSON，另有按车队顺序汇总的 `Track/Checks/Profiles.json`，共 34 项。每张图的宽和高分别为 `bahrain.json` 中该车参考画幅的三倍，第一板为 3600×900，第二板为 3600×750。整组均可省略，原有 99 对图与工程及 11 张结构图仍需齐全。增减侧拍后须重新生成图鉴。
- 可选头盔图鉴位于 `Track/Checks/Proofs/Helmets/index.html`。请使用完整的 41 项交付版，图鉴从同目录的 `Cycles` 子目录读取 35 张项目渲染，摄影资料通过来源链接查阅。图鉴首页与座舱合影按发布摘要核对，含原始参考照片的内部对照页不随包转移。同目录如有 `HelmetLibrary.blend`，请保留配对的 `Verified.json`，可核对 11 个集合、12 张内嵌涂装和工程摘要。
- 检漆短片按整组交付。启用时应包含 11 对桌面 MP4 与 Blender 工程、11 个手机短片及 `Track/Checks/Sweeps.json`。赛道展厅在点播放时从 `Track/Sweeps/<车型>.mp4` 读取 1,408 × 880 原片，请保留它与网页的相对位置。手机使用独立的 1,024 × 640 压缩片。两版各 141 帧，每秒 30 帧，验收允许时长相差至多 1/24 秒。桌面端逐车核对 `Studio` 内的全车视角工程、检漆工程和视频摘要。
- 只有道路资源恢复命令 `python tools/atelier/road_assets.py $road --fetch` 会联网，且只补齐索引中的缺失文件。默认操作全部使用本地文件。损坏或内容不同的既有素材会报错，保留原文件以便检查。
