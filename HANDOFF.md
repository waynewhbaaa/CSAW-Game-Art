# CSAW 项目交接

更新于 2026-12-26 17:46（纽约）。V27 实时 3D 查看器已完成，沿用 26 版模型。14 至 26 版外观与 27 版交互待用户评审。

## 分支与基准

用户指定 `art/v14-refinement` 跟踪个人 Fork `fork/art/v14-refinement`（AlanQiang0418），`git status -sb` 核实，沿用[上游 PR #1](https://github.com/waynewhbaaa/CSAW-Game-Art/pull/1)。保留原作者的 `origin`、`main`、已通过评审的 `v13`（9ff86b8）和 12 至 26 版原件。不自行合并、打标签或发布。

## 启动与当前交付

- 本机双击 `renders/CSAW_27_Viewer/CSAW_27.html`。同名 ZIP 仅本机提供，解压后可离线用。仓库内打开 `viewer/live.html`，选择 `models/CSAW_26.glb` 与 `models/CSAW_26_Lite.glb`。本机服务见 `docs/viewer27.md`。
- `viewer/src/` 下 `live.mjs` 管交互与时钟，`session.mjs` 管分镜，`model.mjs` 管资源，`studio.mjs` 和 `camera.mjs` 管渲染。帧号从 1 开始。保留单精度 STEP 时间与 22 组独立显示偏移。首次材质绘制预编译 18、21 组。默认视角为活动部件让出空间，手动调整后由用户控制。
- `models/CSAW_26.blend` 用 Blender 5.3.1 材质预览。完整版 757,873 面、Lite 374,761 面，各 42 张 PNG。`viewer/ensemble.html` 保留 115 组对照。08 组特写暂隐 09 组，模型仍完整。保留三角挡块、等宽折面和底板下沿亮线。

## 验证与复现

仓库根目录执行。浏览器测试需本机可解析 Playwright。`CSAW_BROWSER` 可选 `chrome` 或 `msedge`。

```sh
node --test viewer/tests/session.test.mjs
python -X utf8 tools/check.py
npm --prefix viewer run build:live
python -X utf8 viewer/pack.py --output renders/另存.zip
node viewer/tests/browser.cjs renders/CSAW_27_Viewer/CSAW_27.html
```

单测 8 项、两档 GLB 的 16 条轨道、Chrome、Edge、触控模拟、图形上下文恢复和离线包通过。RTX 5080 断网播放两档各 552 帧、13 分镜，中位 24 FPS。沿用 Three.js 0.180.0，本机 esbuild 0.25.12 与 0.25.9 生成相同脚本，未直接跑声明的 0.25.10。`SHA256SUMS.txt` 用 LF，排除自身。见 `docs/verification.md`。

26 版用 `tools/ensemble26.py` 单线程重建，`tools/review26.py` 和 `tools/sight26.py` 复核。底模与分镜保留。滑动面与壳体仍有 148 帧及 440 个帧间时刻重叠，原分镜遮挡，第 258 帧的 256 个方向中 8 个可见接缝。未测旧 Blender、14 至 26 版 Khronos 校验、真机触屏或目标引擎性能。下一步按 `docs/modules.md` 实机复核第 49、125、258、405 帧及切档内存，再评估 LOD。

本轮档位未明确，禁止委派。普通高档 0 次，Ultra 0 次。未进行独立代理复核。
