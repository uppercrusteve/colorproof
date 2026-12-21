# upstream — colorproof

## 借鉴了谁

- 主上游：`JLSteenwyk/iris`（GitHub: https://github.com/JLSteenwyk/iris ，MIT，雷达时 239 stars，创建于 2026-12-18，pushedAt 2026-12-21）。其 `skills/colorblind-friendly/` 专门处理科研图表的色觉可读性（色盲模拟、灰度、对比度与冗余编码）。
- 选题信号：2026-12-22 `radar/2026-12-22/scored.json` 中 `JLSteenwyk/iris` 为 A 档（60.3 分，new，push≤3d，permissive，kw5）；同时 `MengTo/Skills`、`tt-a1i/archify`、`K-Dense-AI/scientific-agent-skills` 等设计/科研视觉类条目也在 A 档，说明出图可读性是当天的高需求主题。
- 方法文献：Machado, Oliveira & Fernandes (2009), *A Physiologically-based Model for Simulation of Color Vision Deficiency*, IEEE Transactions on Visualization and Computer Graphics, DOI 10.1109/TVCG.2009.113（severity 1.0 矩阵，线性 RGB）；Okabe & Ito (2008), *Color Universal Design*（Okabe-Ito 8 色调色板，通用公开色值）；WCAG 2.x 相对亮度与对比度公式；CIELAB ΔE76 与 L* 公式。

## 借鉴了什么

- 只借鉴问题拆解与检查维度：先做红/绿/蓝三种色觉缺陷模拟，再看灰度/黑白打印的明度差，并检查颜色对背景的对比度；在发现颜色不够用时优先建议增加点形/线型/纹理/直接标注等冗余编码，而不是只换颜色。
- `skills/colorblind-friendly/references/palettes.md` 提到 Machado 矩阵 severity 100（线性 RGB）、相对亮度与灰度；这些属于公开方法。Okabe-Ito 8 色与 `okabe-ito-deep` 四色子集（blue / vermilion / bluish-green / reddish-purple）的十六进制值取自通用公开的 Okabe-Ito 调色板。
- 没有读取或复用 Iris 的 Python 脚本实现（`color_metrics.py` / `color_proof.py` / `figure_proof.py`），没有复制其测试、文案、HTML 或 PDF 资产。

## 许可

- 上游 `JLSteenwyk/iris`：MIT License（GitHub API 元数据 `license.spdx_id = MIT`）。
- 本仓 `colorproof`：MIT License，见 `LICENSE`，版权人为 `colorproof contributors`。
- Machado 矩阵、WCAG 公式、Okabe-Ito 色值为公开方法/通用参考数据，不构成对上游仓库代码的复制。

## 我们加了什么 / 原创边界

- 一个**零第三方依赖的纯标准库**实现（Python 3.9+）：上游的 colorblind-friendly 是带 matplotlib/numpy/colorspacious/pymupdf 等依赖的研究出图栈的一部分；本仓可直接单文件分发，适合在无科研绘图环境的 CI/出图脚本里对任意绘图库导出的类别色做守门。
- 全新的 CLI 与输出契约：`--json` 机读结果、`0/1/2` 退出码、`--file palette.txt`、`--bg` 实际背景、`#rgb/#rgba/#rrggbb/#rrggbbaa` 输入与 sRGB alpha 合成、`--min-delta`/`--min-contrast` 可调阈值、`--palette okabe-ito`/`--palette okabe-ito-deep`、`--list-palettes`，输出以中文报告给出最接近颜色对和具体修复建议。
- 独立编写了 sRGB↔线性转换、CIELAB、WCAG 对比度、CIEDE76、三种 Machado 矩阵应用、灰度 L*、alpha 合成、文本/文件解析与参数校验，并配套 17 个 unittest 覆盖矩阵不变量、已知参考值、红绿/多色失败样例、阈值敏感性、CLI 退出码与 JSON 结构。
- 诚实边界写在 README：只查颜色本身、不解析 SVG/图片/线宽/标记/透明度叠层；阈值是启发式；完整 Okabe-Ito 也会在灰度/白底对比度上被如实报出；不是临床色觉检查。
