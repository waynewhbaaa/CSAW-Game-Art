# CSAW · 模块化游戏美术

![26 版整模斜侧视图](images/26-overview.webp)

这是一份可在 Blender 里继续编辑的游戏模型。整模有 22 个模块和 13 个分镜，动画长 23 秒。造型参考展柜中的黑色短款，红点、前端附件和涂装组合含美术推定。

**26 版已精修全部 22 组部件，待外观评审。** 黑色金属、磨砂聚合物和橡胶在侧光下呈现不同的反光。枪口、折叠座、指示灯和弹壳道具补上了独立纹理，握把两侧的小字也贴合了弧面。保留原有底模、动画和分镜。已通过评审的版本保存在 Git 标签 `v13`，更早的基准保存在 `v12-baseline`。

[26 版 Blender 主工程](models/CSAW_26.blend)　·　[整模 GLB](models/CSAW_26.glb)　·　[轻量 GLB](models/CSAW_26_Lite.glb)　·　[13 版基准工程](models/CSAW_13.blend)

[打开工程](#打开工程)　[历次评审](docs/progress.md)　[设计取舍](docs/decisions.md)　[参考图来源](docs/references.md)　[模块和分镜](docs/modules.md)　[校验记录](docs/verification.md)

## V27 实时 3D 查看器

下载仓库后，双击 [viewer/live.html](viewer/live.html)，从 `models/` 选中或拖入 [CSAW_26.glb](models/CSAW_26.glb) 和 [CSAW_26_Lite.glb](models/CSAW_26_Lite.glb)。只选一档也能看。使用支持 WebGL 2 的浏览器，文件在本机读取。**V27 更新查看器，两档模型仍为 V26 原件。**

![V27 查看器的默认视角、部件列表与动画时间轴](images/27-live.webp)

拖动模型旋转，滚轮缩放，右键拖动平移。点部件后可聚焦、独显或隐藏。试试按 `E` 展开整模，选中红点瞄具后按 `I` 独显，切到线框，再切换完整版与 Lite 比较网格。按 `Esc` 取消选择，按 `R` 复位视角。

[打开与离线打包说明](docs/viewer27.md)　·　[爆炸视图](images/27-exploded.webp)　·　[线框近景](images/27-wire.webp)　·　[手机布局](images/27-mobile.webp)

## 25 与 26 版整模对照

下载后打开[整模与部件对照页](viewer/ensemble.html)，保留与 `viewer/` 同级的 `images/`。用下拉菜单或左右按钮切换部件。选「侧光」看接缝与表面反光，选「GLB 重导入」比较 26 版完整版与轻量版。在线浏览可直接看[全部 22 组的近景、侧光和动画帧](docs/modules.md#模块索引)。

| 25 版 | 26 版评审稿 |
| --- | --- |
| ![原握把侧面的文字和压槽](images/25-g05-back.webp) | ![贴合弧面的炭黑色小字](images/26-g05-back.webp) |
| ![原枪口外圈与端面](images/25-g08.webp) | ![有拉丝和窄亮边的枪口](images/26-g08.webp) |
| ![原折叠座与转轴](images/25-g14.webp) | ![第 125 帧折叠座的圆章、转轴和凹面](images/26-g14.webp) |
| ![原第 258 帧弹壳道具](images/25-g21.webp) | ![带环向磨痕和端缘高光的黄铜外观](images/26-g21.webp) |

第 08 组的对照图暂时隐藏消音器，方便看清被盖住的端面。工程与 GLB 都保留完整装配。对照页显示工程帧号或重导入帧号，工程第 1 帧对应重导入第 0 帧。

[整模侧光](images/26-g00-side.webp)　·　[折叠姿态](images/26-g00-pose.webp)　·　[亮灯特写](images/26-g18-back.webp)　·　[材质与倒角](docs/decisions.md#26-版整模与部件精修)　·　[技术复核](docs/verification.md#26-版整模与部件精修)

## 24 与 25 版复进助推器和抛壳挡块对照

| 24 版 | 25 版评审稿 |
| --- | --- |
| ![原端面与环形凹槽](images/24-cap.webp) | ![磨亮的三道凸环和细纹](images/25-cap.webp) |
| ![原套筒与侧面圆标](images/24-stem.webp) | ![沿圆周的细纹与贴合的圆标](images/25-stem.webp) |
| ![原挡块的深色分界](images/24-fin.webp) | ![连续的石墨色和正面浅擦痕](images/25-fin.webp) |
| ![原外壳与底板](images/24-base.webp) | ![底板边缘与外壳接合处](images/25-base.webp) |

下载后打开[复进助推器与抛壳挡块对照页](viewer/assist.html)，保留与 `viewer/` 同级的 `images/`。先看「端面」的侧光，再选「挡块」和「换角度」查看凹口亮边。选择「GLB 重导入」对照 25 版的两档模型。

[侧面圆标特写](images/25-stem-back.webp)　·　[第 200 帧开窗](images/25-fin-pose.webp)　·　[表面与轮廓](docs/decisions.md#25-版复进助推器与抛壳挡块)　·　[贴合与动画复核](docs/verification.md#25-版复进助推器与抛壳挡块)

## 23 与 24 版抛壳口和防尘盖对照

| 23 版 | 24 版评审稿 |
| --- | --- |
| ![原开窗与窗内金属面](images/23-port.webp) | ![有窄亮边的窗框、横向拉丝和暗色字面](images/24-port.webp) |
| ![原内板与中央凸起](images/23-inner.webp) | ![双侧压边和收低的中央凸起](images/24-inner.webp) |
| ![原外盖与中央折面](images/23-lid.webp) | ![石墨色外盖的压线和上缘反光](images/24-lid.webp) |
| ![原卷边中段](images/23-roll.webp) | ![合盖时卷边的弧面和分段细纹](images/24-roll.webp) |

下载后打开[抛壳口与防尘盖对照页](viewer/window.html)，保留与 `viewer/` 同级的 `images/`。先选「抛壳口」和「换角度」看圆形细节和斜纹，再选「内板」看中央凸起。选「外盖」和「侧光」看折面的宽度与亮边。「GLB 重导入」并排展示 24 版的两档模型。

[开盖途中第 176 帧](images/24-lid-pose.webp)　·　[回落途中第 500 帧](images/24-inner-pose.webp)　·　[侧光对照](docs/decisions.md#24-版抛壳口与防尘盖)　·　[遮挡与逐帧检查](docs/verification.md#24-版抛壳口与防尘盖)

## 22 与 23 版机匣铭文和销钉对照

| 22 版 | 23 版评审稿 |
| --- | --- |
| ![原圆徽与下方单行字](images/22-seal.webp) | ![圆徽外圈的拉丝和下方单行字](images/23-seal.webp) |
| ![原三行铭文和邻近销钉](images/22-legend.webp) | ![三行铭文的细暗边和字面反光](images/23-legend.webp) |
| ![另一侧的四颗小销钉](images/22-bank.webp) | ![小销钉的亮边与深色底座](images/23-bank.webp) |
| ![前端销钉的外缘超出面板](images/22-stud-back.webp) | ![移回面板内的前端销钉](images/23-stud-back.webp) |

下载后打开[机匣铭文与销钉对照页](viewer/stamp.html)，保留与 `viewer/` 同级的 `images/`。选「铭文」和「侧光」看笔画边缘。选「大销钉」看后端的同心细纹，再点「换角度」看前端轮廓。切到「GLB 重导入」比较两档的高光。

[圆徽第 396 帧](images/23-seal-pose.webp)　·　[后端销钉第 315 帧](images/23-stud-pose.webp)　·　[侧光对照](docs/decisions.md#23-版机匣铭文与销钉)　·　[贴合与逐帧检查](docs/verification.md#23-版机匣铭文与销钉)

## 21 与 22 版弹匣释放钮和扳机护圈对照

| 21 版 | 22 版评审稿 |
| --- | --- |
| ![原释放钮与底板](images/21-button.webp) | ![八道横纹及周围的窄暗边](images/22-button.webp) |
| ![横片和圆饰与上方轮廓重叠](images/21-lever.webp) | ![背面横片与挂机释放片分开](images/22-lever.webp) |
| ![原护圈侧面和底边](images/21-guard.webp) | ![护圈外沿从两侧过渡到底部](images/22-guard.webp) |
| ![原内弧上的明暗分界](images/21-bow.webp) | ![沿内弧延伸的细拉丝和高光](images/22-bow.webp) |

下载后打开[弹匣释放钮与扳机护圈对照页](viewer/contour.html)，保留与 `viewer/` 同级的 `images/`。选「背面横片」和「动画帧」看第 450 帧的两道轮廓。选「内弧」和「侧光」，拖动分隔线看反光变化。切到「GLB 重导入」可比较两档的倒角。

[释放钮第 389 帧](images/22-button-pose.webp)　·　[护圈第 254 帧](images/22-guard-pose.webp)　·　[侧光对照](docs/decisions.md#22-版弹匣释放钮与扳机护圈)　·　[弧面与逐帧检查](docs/verification.md#22-版弹匣释放钮与扳机护圈)

## 20 与 21 版快慢机和挂机释放片对照

| 20 版 | 21 版评审稿 |
| --- | --- |
| ![原快慢机的短线紧贴圆盘](images/20-selector.webp) | ![浅色短线与圆盘之间的暗缝](images/21-selector.webp) |
| ![原快慢机另一面的竖纹](images/20-ribs.webp) | ![六道竖纹的缎面反光](images/21-ribs.webp) |
| ![原挂机释放片](images/20-paddle.webp) | ![哑光外沿和下方深灰饰条](images/21-paddle.webp) |
| ![释放片原有横纹](images/20-bars.webp) | ![八道横纹的细亮边和暗底](images/21-bars.webp) |

下载后打开[快慢机与挂机释放片对照页](viewer/switches.html)，保留与 `viewer/` 同级的 `images/`。选「快慢机」和「换角度」看另一侧短线，选「横纹」和「侧光」检查亮边。切到「GLB 重导入」可对比完整版与轻量版。

[快慢机第 235 帧](images/21-selector-pose.webp)　·　[释放片第 443 帧](images/21-paddle-pose.webp)　·　[侧光对照](docs/decisions.md#21-版快慢机与挂机释放片)　·　[逐帧复核](docs/verification.md#21-版快慢机与挂机释放片)

## 19 与 20 版扳机和拉机柄对照

| 19 版 | 20 版评审稿 |
| --- | --- |
| ![原扳机与护圈](images/19-blade.webp) | ![扳机侧面和沿弧线延伸的亮边](images/20-blade.webp) |
| ![原扳机内弧](images/19-curve.webp) | ![内弧与末端相连的细拉丝](images/20-curve.webp) |
| ![原拉机柄](images/19-handle.webp) | ![两翼凹区、灰色字样与深色底面](images/20-handle.webp) |
| ![原侧翼局部](images/19-wing.webp) | ![侧翼外沿和窄棱高光](images/20-wing.webp) |

下载后打开[扳机与拉机柄对照页](viewer/controls.html)，保留与 `viewer/` 同级的 `images/`。默认并排看两版扳机弧面，手机竖屏上下排列。选「侧光」和「滑动对照」，拖动分隔线看内弧亮带。选「拉机柄」和「动画帧」，看第 185 帧两翼在整模上的明暗。切到「侧翼」和「GLB 重导入」，可比较两档倒角的差别。

[扳机第 254 帧](images/20-blade-pose.webp)　·　[拉机柄第 185 帧](images/20-handle-pose.webp)　·　[侧光对照](docs/decisions.md#20-版扳机与拉机柄)　·　[弧面与逐帧检查](docs/verification.md#20-版扳机与拉机柄)

## 18 与 19 版前握把和鼠尾开关对照

| 18 版 | 19 版评审稿 |
| --- | --- |
| ![原前握把](images/18-brace.webp) | ![三角开口、两侧细纹与嵌板](images/19-brace.webp) |
| ![原底部横纹](images/18-tread.webp) | ![细颗粒与凸起横纹的交界](images/19-tread.webp) |
| ![原鼠尾线与开关](images/18-lead.webp) | ![弯曲线缆和分层外壳](images/19-lead.webp) |
| ![原压板](images/18-pad.webp) | ![软胶横条与暗红色指示窗](images/19-pad.webp) |

下载仓库，打开 [viewer/front.html](viewer/front.html)，保留与 `viewer/` 同级的 `images/`。拖动分隔线，或选中后按方向键。切到「另一侧」看前握把背面，再切到「压板」和「动画帧」看第 49 帧的亮灯效果。「GLB 重导入」对照 19 版完整和轻量两档。

[第 49 帧](images/19-pad-pose.webp)　·　[侧光与参考图](docs/decisions.md#19-版前握把与鼠尾开关)　·　[贴合与双档检查](docs/verification.md#19-版前握把与鼠尾开关)

## 17 与 18 版瞄准镜和消音器对照

| 17 版 | 18 版评审稿 |
| --- | --- |
| ![原瞄准镜](images/17-optic.webp) | ![哑光镜身、按键与镜圈](images/18-optic.webp) |
| ![原前镜](images/17-lens.webp) | ![透光的暖色前镜](images/18-lens.webp) |
| ![原消音器](images/17-can.webp) | ![细颗粒涂层与弧面字样](images/18-can.webp) |

下载仓库后打开[瞄准镜与消音器对照页](viewer/optic.html)，保留同级的 `images/` 文件夹。选「镜片」再切到「另一侧」，看后镜的冷色反光。选「端部」对照前端深色凹面和后部外圈。可拖动分隔线，也可切换为并排查看。

「动画帧」保留周围部件。「GLB 重导入」对照 18 版完整和轻量两档，其他模式对照 17、18 版主工程。临时机位只用于出图。

[后镜近景](images/18-lens-back.webp)　·　[侧光与参考图](docs/decisions.md#18-版瞄准镜与消音器)　·　[字样贴合与双档检查](docs/verification.md#18-版瞄准镜与消音器)

## 16 与 17 版枪托和弹匣对照

| 16 版 | 17 版评审稿 |
| --- | --- |
| ![原枪托](images/16-stock.webp) | ![贴腮面与三角框](images/17-stock.webp) |
| ![原弹匣](images/16-magazine.webp) | ![纵槽亮边和底缘](images/17-magazine.webp) |

下载仓库后，直接打开 [枪托与弹匣对照页](viewer/stock.html)，保留同级的 `images/` 文件夹。选「尾垫」看外缘与凹区的反光，选「动画帧」看部件转动或移开后的表面。「GLB 重导入」对照 17 版完整版和轻量版，其余四组对照 16、17 版主工程。

「近景」「侧光」和「GLB 重导入」单独展示枪托或弹匣。「另一侧」和「动画帧」保留周围部件，方便判断装在整模上的效果。对照图使用临时机位，工程内的分镜保持不变。

[橡胶尾垫近景](images/17-heel.webp)　·　[侧光与参考图](docs/decisions.md#17-版枪托与弹匣)　·　[形态键与网格检查](docs/verification.md#17-版枪托与弹匣)

## 15 与 16 版黑色机匣和护木对照

先看机匣下半部的压边，再看护木长孔的上下沿。在[离线对照页](viewer/metal.html)切换到「交界处」，可以直接比较同一束光扫过两块黑色表面时的明暗。

| 15 版 | 16 版评审稿 |
| --- | --- |
| ![旧机匣](images/15-receiver.webp) | ![细哑光与压边](images/16-receiver.webp) |
| ![旧护木](images/15-guard.webp) | ![斜面与孔沿](images/16-guard.webp) |

下载完整仓库后，用浏览器直接打开 `viewer/metal.html`。近景、另一侧、侧光三组画面对照两版主工程。「GLB 重导入」比较 16 版完整版与轻量版。拖动分隔线或切换到并排查看，手机竖屏默认上下排列。

[侧光与参考图](docs/decisions.md#16-版黑色机匣与护木)　·　[重导入和网格检查](docs/verification.md#16-版黑色机匣与护木)

## 14 与 15 版沙色外壳对照

看侧面黑色标签上方的亮边。14 版的顶面和侧面在这里突然交界，15 版的亮带顺着圆角转过去。俯视时可以对照副标签的白字、按键边缘和金属圈。

| 14 版 | 15 版评审稿 |
| --- | --- |
| ![原外壳斜视](images/14-shell.webp) | ![圆角和细砂纹](images/15-shell.webp) |
| ![原顶面](images/14-top.webp) | ![深灰副标签与金属圈](images/15-top.webp) |

下载后用浏览器打开 [PEQ 对照页](viewer/peq.html)。可以拖动分隔线、并排查看，也可以切换到两档 GLB 重导入后的近景。手机竖屏默认上下排列。请保留完整的 `viewer/` 和 `images/` 文件夹。

[侧面细节和参考照片](docs/decisions.md#15-版沙色外壳)　·　[导出效果和网格检查](docs/verification.md#15-版沙色外壳)

## 13 与 14 版握把对照

下载完整仓库后，用浏览器打开 [握把材质对照页](viewer/grip.html)。左右拖动画面或切换到并排查看。前三组是两版主工程的同机位渲染，最后一组是 14 版两份 GLB 重新导入 Blender 的结果。页面离线读取 `images/` 中的图片。

| 13 版基准 | 14 版评审稿 |
| --- | --- |
| ![原握把右侧](images/13-grip.webp) | ![新握把右侧](images/14-grip.webp) |
| ![原表面近景](images/13-grain.webp) | ![新颗粒与压边近景](images/14-grain.webp) |

可以先看纹理区上沿的窄边，再看斜光下的颗粒。两侧横纹和底部包边之间都留有一段光滑表面。[左侧对照与设计依据](docs/decisions.md#14-版握把)　·　[导出效果与检查范围](docs/verification.md#14-版握把)

## 12 与 13 版防尘盖对照

两版模型使用相同机位、灯光和曝光。点击图片可查看原尺寸。

| 12 版 | 13 版 |
| --- | --- |
| ![12 版合盖](images/12-cover.webp) | ![13 版合盖](images/13-cover.webp) |
| ![12 版右上角](images/12-rim.webp) | ![13 版右上角](images/13-rim.webp) |
| ![12 版斜面](images/12-match.webp) | ![13 版斜面](images/13-match.webp) |

对照 [SIG SAUER 同系列照片](https://www.sigsauer.com/media/sigsauer/gallery/MCX-SPEAR-LT-FEATURES-CONTROLS.jpg) 时，先沿最上方的亮边看到右上角，再看内侧压线和中央折线。原照片与模型的视角、材质和照明条件不同，绝对亮度仍有差距。

下载仓库后，用现代浏览器直接打开 [双版扫光](viewer/compare.html)。拖动滑块或画面，切换三组近景。页面内置两版盖板和 WebGL 渲染器，可断网使用。GitHub 的源码页只显示文件信息。

[7 秒扫光短片](video/Focus.mp4)　·　[7 秒同步转动](video/Turn.mp4)　·　[低角度照片来源](https://www.gunmade.com/sig-sauer-mcx-spear-lt-review/)

## 打开工程

| 文件 | 用途 |
| --- | --- |
| [CSAW_26.blend](models/CSAW_26.blend) | 当前评审稿。用 Blender 5.3.1 保存、重开并渲染，内嵌 42 张贴图 |
| [CSAW_26.glb](models/CSAW_26.glb) | 26 版整模及动画，757,873 个三角面，76.67 MB |
| [CSAW_26_Lite.glb](models/CSAW_26_Lite.glb) | 26 版轻量整模及动画，374,761 个三角面，60.53 MB |
| [CSAW_25.blend](models/CSAW_25.blend) | 复进助推器与抛壳挡块评审稿，内嵌 39 张贴图 |
| [CSAW_25.glb](models/CSAW_25.glb) | 25 版整模及动画，779,418 个三角面，69.26 MB |
| [CSAW_25_Lite.glb](models/CSAW_25_Lite.glb) | 25 版轻量整模及动画，376,669 个三角面，53.81 MB |
| [CSAW_24.blend](models/CSAW_24.blend) | 抛壳口与防尘盖评审稿，内嵌 36 张贴图 |
| [CSAW_24.glb](models/CSAW_24.glb) | 24 版整模及动画，778,430 个三角面，66.24 MB |
| [CSAW_24_Lite.glb](models/CSAW_24_Lite.glb) | 24 版轻量整模及动画，387,577 个三角面，51.24 MB |
| [CSAW_23.blend](models/CSAW_23.blend) | 机匣铭文与销钉评审稿，内嵌三十三张贴图 |
| [CSAW_23.glb](models/CSAW_23.glb) | 23 版整模及动画，781,862 个三角面，62.84 MB |
| [CSAW_23_Lite.glb](models/CSAW_23_Lite.glb) | 23 版轻量整模及动画，414,575 个三角面，48.78 MB |
| [CSAW_22.blend](models/CSAW_22.blend) | 弹匣释放钮与扳机护圈评审稿，内嵌三十张贴图 |
| [CSAW_22.glb](models/CSAW_22.glb) | 22 版整模及动画，784,454 个三角面，60.91 MB |
| [CSAW_22_Lite.glb](models/CSAW_22_Lite.glb) | 22 版轻量整模及动画，430,103 个三角面，47.60 MB |
| [CSAW_21.blend](models/CSAW_21.blend) | 快慢机与挂机释放片评审稿，内嵌二十七张贴图 |
| [CSAW_21.glb](models/CSAW_21.glb) | 21 版整模及动画，784,574 个三角面，59.51 MB |
| [CSAW_21_Lite.glb](models/CSAW_21_Lite.glb) | 21 版轻量整模及动画，431,845 个三角面，46.30 MB |
| [CSAW_20.blend](models/CSAW_20.blend) | 扳机与拉机柄评审稿，内嵌二十四张贴图 |
| [CSAW_20.glb](models/CSAW_20.glb) | 20 版整模及动画，785,038 个三角面，57.64 MB |
| [CSAW_20_Lite.glb](models/CSAW_20_Lite.glb) | 20 版轻量整模及动画，431,957 个三角面，44.78 MB |
| [CSAW_19.blend](models/CSAW_19.blend) | 前握把与鼠尾开关评审稿，内嵌二十一张贴图 |
| [CSAW_19.glb](models/CSAW_19.glb) | 19 版整模及动画，785,530 个三角面，56.05 MB |
| [CSAW_19_Lite.glb](models/CSAW_19_Lite.glb) | 19 版轻量整模及动画，431,971 个三角面，43.49 MB |
| [CSAW_18.blend](models/CSAW_18.blend) | 瞄准镜与消音器评审稿，内嵌十八张贴图 |
| [CSAW_18.glb](models/CSAW_18.glb) | 18 版整模及动画，791,856 个三角面，50.47 MB |
| [CSAW_18_Lite.glb](models/CSAW_18_Lite.glb) | 18 版轻量整模及动画，431,973 个三角面，38.53 MB |
| [CSAW_17.blend](models/CSAW_17.blend) | 枪托与弹匣评审稿，内嵌十五张贴图 |
| [CSAW_17.glb](models/CSAW_17.glb) | 17 版整模及动画，874,670 个三角面，43.93 MB |
| [CSAW_17_Lite.glb](models/CSAW_17_Lite.glb) | 17 版轻量整模及动画，435,767 个三角面，32.51 MB |
| [CSAW_16.blend](models/CSAW_16.blend) | 黑色机匣与护木评审稿，内嵌十二张贴图 |
| [CSAW_16.glb](models/CSAW_16.glb) | 16 版整模及动画，894,239 个三角面，37.91 MB |
| [CSAW_16_Lite.glb](models/CSAW_16_Lite.glb) | 16 版轻量整模及动画，435,985 个三角面，26.75 MB |
| [CSAW_15.blend](models/CSAW_15.blend) | 沙色 PEQ 评审稿，内嵌九张贴图 |
| [CSAW_15.glb](models/CSAW_15.glb) | 15 版整模及动画，917,444 个三角面 |
| [CSAW_15_Lite.glb](models/CSAW_15_Lite.glb) | 15 版轻量整模及动画，454,542 个三角面 |
| [CSAW_14.blend](models/CSAW_14.blend) | 握把评审稿，内嵌六张贴图 |
| [CSAW_14.glb](models/CSAW_14.glb) | 14 版整模及动画，917,692 个三角面 |
| [CSAW_14_Lite.glb](models/CSAW_14_Lite.glb) | 14 版轻量整模及动画，454,474 个三角面 |
| [CSAW_13.blend](models/CSAW_13.blend) | 已通过外观评审的基准工程。用 Blender 4.3.2 检查过 |
| [CSAW_12-13_Study.blend](models/CSAW_12-13_Study.blend) | 两版同机位，时间轴第 1、2、3 帧依次为正面、纯侧面、斜侧 |
| [CSAW_12.blend](models/CSAW_12.blend) | 12 版基准工程 |
| [CSAW_13.glb](models/CSAW_13.glb) | 整模和动画，917,692 个三角面 |
| [CSAW_13_Lite.glb](models/CSAW_13_Lite.glb) | 轻量整模，454,474 个三角面 |
| [13 版盖板](models/CSAW_13_Cover.glb) · [12 版盖板](models/CSAW_12_Cover.glb) | 两个独立的外观样件，含卷边与铰链装饰 |
| [独立贴图](models/surface/) | 十四套表面贴图。`Detail*.png` 用于新增的四组表面，[26 版子目录](models/surface/26/)保存其余十三套调整过的底色和粗糙度贴图 |

在 Blender 第 1 帧切换到材质预览或渲染模式。第 49 帧看发光面，第 125 帧看折叠座，第 258 帧看弹壳道具。要单独看枪口，可在大纲中选中 `08_Muzzle` 的子物体，进入局部视图。

展开 `13_Dust cover` 看外盖，第 176 帧看抬起的边缘，第 200 帧看内板。在 `02_Upper receiver` 下搜索 `06D` 和 `08H` 看窗框与卷边，展开 `20_Port highlight` 看窗内暗字和斜纹。

在大纲视图展开 `03_Lower receiver`，搜索 `05L` 看圆徽与四行铭文，搜索 `Pin • head` 看销钉。转到另一侧，第 235 和 315 帧可看浅色标记与销钉的相对位置。

搜索 `Release • pad` 看释放钮，搜索 `Guard • lower arc` 看护圈。第 389 帧看按钮周围的边界，第 450 帧转到另一侧看横片。第 254 和 337 帧看扳机与护圈之间的空隙。

搜索 `22_Selector` 和 `12_Bolt catch`。第 235 和 315 帧看快慢机两侧，第 443 和 452 帧看挂机释放片在不同角度下的反光。

搜索 `19_Trigger` 和 `11_Charging handle` 可定位 20 版的两个模块。第 254 和 337 帧观察扳机弧面，第 178 和 185 帧从斜上方查看拉机柄两翼。

在大纲视图搜索 `15_Angled foregrip`、`16_Remote lead` 和 `17_Pressure switch` 可定位 19 版的三个模块。鼠尾线保留为可编辑的贝塞尔曲线。第 49 帧看压板与指示灯，第 260 和 525 帧看前握把两侧与底部。

搜索 `01_Red dot` 和 `09_SureFire RC2` 可定位 18 版的两个模块。旋转视角检查前后镜片，再看筒身字样与端缘亮边。第 260 和 525 帧可看部件与整模的关系。

搜索 `07_Stock` 和 `04_Magazine` 可定位 17 版的两处改动。第 109、122、396 帧分别可看尾垫转向、枪托折起、弹匣移出。搜索 `receiver` 或 `06_Handguard` 可定位 16 版机匣和护木，搜索 `10_PEQ box` 可定位沙色附件，搜索 `wraparound stipple` 可定位握把两侧，搜索 `13D` 可定位防尘盖。实体视图主要用于检查轮廓，按 F12 可看渲染结果。

## 从 25 版重建整模

在仓库根目录运行。第一条核对交付文件。第二条从 25 版工程和两档 GLB 重建 26 版，在 `renders/ensemble26-*/` 写出新工程、两档 GLB 和 29 张贴图。第三条检查 `models/` 中的交付件，在 `renders/review26-*/` 输出报告和 231 张评审图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/ensemble26.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review26.py -- --render
```

使用 Blender 5.3.1，重建时保留 `-t 1`。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。重新生成的贴图与沿用的 13 张法线贴图都已打包进工程及两档 GLB，旧版文件保持原样。

要复核窗内滑动面在原分镜中的遮挡，可另跑下面的命令。它也会检查第 258 帧的 256 个视角，在 `renders/sight26-*/` 内保存[视线检查记录](docs/sight26.json)和需要目视确认的近景。去掉 `-- --render` 可只输出记录。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/sight26.py -- --render
```

## 从 24 版重建复进助推器与抛壳挡块

在仓库根目录执行。第一条校验交付文件。第二条读取 24 版工程和两档 GLB，在 `renders/assist25-*/` 生成 25 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review25-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/assist25.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review25.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 23 版重建抛壳口与防尘盖

在仓库根目录执行。第一条校验交付文件。第二条读取 23 版工程和两档 GLB，在 `renders/window24-*/` 生成 24 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review24-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/window24.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review24.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 22 版重建机匣铭文与销钉

在仓库根目录执行。第一条校验交付文件。第二条读取 22 版工程和两档 GLB，在 `renders/stamp23-*/` 生成 23 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review23-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/stamp23.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review23.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 21 版重建弹匣释放钮与扳机护圈

在仓库根目录执行。第一条校验交付文件。第二条读取 21 版工程和两档 GLB，在 `renders/contour22-*/` 生成 22 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review22-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/contour22.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review22.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 20 版重建快慢机与挂机释放片

在仓库根目录执行。第一条校验交付文件。第二条读取 20 版工程和两档 GLB，在 `renders/switches21-*/` 生成 21 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review21-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/switches21.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review21.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 19 版重建扳机与拉机柄

在仓库根目录执行。第一条校验交付文件。第二条读取 19 版工程和两档 GLB，在 `renders/controls20-*/` 生成 20 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review20-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/controls20.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review20.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 18 版重建前握把与鼠尾开关

在仓库根目录执行。第一条校验交付文件。第二条读取 18 版工程和两档 GLB，在 `renders/front19-*/` 生成 19 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review19-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/front19.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review19.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 17 版重建瞄准镜与消音器

在仓库根目录执行。第一条校验交付文件。第二条读取 17 版工程和两档 GLB，在 `renders/optics18-*/` 生成 18 版工程、两档 GLB 和三张新贴图。第三条检查 `models/` 下的交付件，在 `renders/review18-*/` 输出报告和 41 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/optics18.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review18.py -- --render
```

使用 Blender 5.3.1。保留 `-t 1` 可避免并行计算切线带来的浮点差异。只检查数据时去掉 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令各自创建新目录，保留现有交付文件。

## 从 16 版重建枪托与弹匣

在仓库根目录执行。第一条校验交付文件。第二条从 16 版工程和两档 GLB 生成新文件，保存在 `renders/stock17-*/`。第三条复核 `models/` 里的 17 版，在 `renders/review17-*/` 输出报告和 31 张图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/stock17.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review17.py -- --render
```

使用 Blender 5.3.1。重建保留 `-t 1`，避免并行计算切线带来浮点差异。只检查数据时去掉 `-- --render`，支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令都会新建输出目录，保留现有交付文件。

## 从 15 版重建黑色金属

在根目录执行。第一条核对仓库文件。第二条读取 15 版主工程和两份 GLB，将新工程、两档 GLB 和三张 PNG 写入 `renders/metal16-*/`。第三条检查 `models/` 中的交付稿，在 `renders/review16-*/` 中写出检查记录和 25 张评审图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 1 -P tools/metal16.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review16.py -- --render
```

已用 Blender 5.3.1 验证。重建时保留 `-t 1`，避免并行计算切线产生末位差异。只需核对数据时，去掉第三条的 `-- --render`。支持 OptiX 的设备可在渲染命令末尾加 `--optix`。两条 Blender 命令均保留现有文件。

## 从 14 版重建沙色外壳

在项目根目录运行。第一条检查当前交付文件。第二条用 14 版主工程和两份 GLB 重建 15 版，结果保存在新的 `renders/peq15-*/` 目录。第三条检查 `models/` 中的交付稿，在 `renders/review15-*/` 中生成报告和九张对照图。

```sh
python -X utf8 tools/check.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/peq15.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review15.py -- --render
```

已用 Blender 5.3.1 验证。只检查数据时去掉 `-- --render`，使用 OptiX 渲染时在末尾加 `--optix`。重建和复核均保留现有模型文件。

## 从 13 版重建握把

在项目根目录运行下面两条命令。第一条读取 13 版主工程和两份整模 GLB，在 `renders/grip14-*/` 中生成新的主工程、完整版与轻量版 GLB 和三张握把贴图。第二条复核仓库 `models/` 下的文件，将报告和对照图写入 `renders/review14-*/`。两条命令都保留原文件，使用 Blender 自带的 Python 和 NumPy。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/grip14.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/review14.py -- --render
```

只做数据检查可去掉 `-- --render`。支持 OptiX 的设备可以在 `--render` 后加 `--optix`。本轮用 Blender 5.3.1 验证，旧版 Blender 打开 14 版主工程的兼容性尚未验证。

## 从 12 版重建外观

如果只想查看或继续建模，直接打开主工程即可。想复现 13 版防尘盖的改动，可以在解压后的项目根目录运行下面的命令。已在 Blender 4.3.2 验证，使用 Blender 自带的 Python 和 NumPy。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/cover13.py
```

[重建脚本](tools/cover13.py) 读取 12 版工程，在 `renders` 下新建目录，生成带贴图的 13 版主工程、三张纹理和检查记录。原工程会保留。脚本中的数值基于模型的美术坐标。第 2 至 4 节控制外圈、中央折面和两边的压线，第 1 和第 5 节控制纹理和反光。

## 资料范围

- [进度记录](docs/progress.md) 同时保留了被后续版本修正的判断，便于回看造型变化。
- [来源索引](docs/references.md) 记录原发布页和图片链接。仓库只包含项目自己的渲染图。照片版权和品牌标志归各自权利人所有。
- [文件校验](docs/verification.md) 说明如何核对下载的文件和内嵌贴图。

本项目独立制作，用于游戏外观和动画研究。配置含推定和虚构标记，与品牌方无隶属关系。这里的轮廓、空腔与动作按屏幕效果设计，不提供实物规格或制造依据。当前没有为模型指定开放许可。查看器使用的 Three.js 适用[随附许可](viewer/THREE-LICENSE.txt)。
