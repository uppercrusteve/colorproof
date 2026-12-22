# colorproof [![CI](https://github.com/uppercrusteve/colorproof/actions/workflows/ci.yml/badge.svg)](https://github.com/uppercrusteve/colorproof/actions/workflows/ci.yml)

给论文、海报和汇报图表做投稿前的配色体检：模拟三种色觉缺陷与灰度打印，并检查每个颜色在指定背景上的对比度；零依赖、离线、可进 CI。

> **TL;DR (English):** colorproof is a zero-dependency Python CLI that screens a categorical chart palette before submission: it reports the closest color pair under protanopia, deuteranopia, tritanopia and grayscale, plus each color's WCAG contrast against your chosen background. It is a heuristic screen, not a clinical color-vision test. Exit code 0 = pass, 1 = findings, 2 = input error; `--json` gives machine-readable output.

如果你在写中文论文，配套可看 [thesis-forge](https://github.com/uppercrusteve/thesis-forge)（Markdown→中文高校通用格式 DOCX + 格式体检）；本工具只检查配色列表。

## 做什么

- 输入一组类别色（十六进制，逗号/空格分隔、文本文件或内置参考调色板），输出最短的那一对颜色在**正常色觉、红色盲、绿色盲、蓝色盲**模拟下的 CIELAB ΔE76 距离。
- 同时计算**灰度/黑白打印**下的明度差 ΔL*：靠色相区分、明度却挤在一起的两条线，黑白复印后会变成一条。
- 检查每个颜色对指定背景（默认 `#ffffff`，可改 `--bg`）的 WCAG 对比度；带 alpha 的颜色先按 sRGB 与背景合成再检查。
- 人类可读中文报告或 `--json` 机读结果，适合放在出图脚本末尾或 CI 里守门。
- 发现风险时给出可操作的下一步（加点形/线型/纹理或直接标注、拉开明度、加描边/换背景），不自动改你的原始图。

## 怎么跑

```bash
python colorproof.py "#d62728,#2ca02c"          # 红绿两色：绿色盲模拟下会报 FAIL
python colorproof.py "#000000,#0072B2,#009E73"  # 三色示例：色觉、灰度、对比度全部 PASS
python colorproof.py --palette okabe-ito        # 完整 Okabe-Ito 8 色：色觉安全，但灰度/白底对比度仍需看报告
python colorproof.py --json --bg "#f8f6ef" "control=#0072B2,treated=#D55E00"
python colorproof.py --file palette.txt         # 每行一个颜色，可写 "名称 #rrggbb"；; 或 // 开头为注释
python colorproof.py --list-palettes
```

零第三方依赖，Python 3.9+。退出码：`0` 启发式检查全过；`1` 有需要复核的发现；`2` 输入/参数错误。`--json` 输出包含 `passed`、每个视图的最接近颜色对与最小 ΔE、灰度 ΔL*、每种颜色的对比度与失败列表、`suggestions`。

阈值可调：`--min-delta`（ΔE76 与灰度 ΔL* 共用，默认 10）和 `--min-contrast`（默认 3:1，WCAG 1.4.11 非文本图形对象阈值）。默认阈值是筛查用的启发式，不是法律或期刊硬性标准；不同期刊/打印尺寸/线宽要自行收紧并目视复核。

```bash
python -m unittest discover -s . -t .     # 17 个 unittest，覆盖色值解析、alpha、矩阵、阈值与 CLI
```

## CI

GitHub Actions 在每次 `push`、`pull_request` 和手动 `workflow_dispatch` 时，用 Python 3.10、3.12、3.13 三个版本跑同一套 unittest（`.github/workflows/ci.yml`，最小权限 `contents: read`）。代码本身声明兼容 Python 3.9+；GitHub 托管 runner 当前不提供 3.9 缓存，所以 CI 矩阵覆盖 3.10+。上面的 badge 即该工作流当前状态；本地等价命令就是上一行。

## 判断口径

- **色觉模拟**：Machado, Oliveira & Fernandes (2009) 的 severity 1.0 矩阵作用于线性 sRGB，再做 sRGB 编码与 CIELAB 转换。完整色盲是严重情形近似；色弱/不完全色盲的严重度更低，结果可能更轻。不是临床诊断。
- **两两区分**：CIELAB ΔE76（D65 白点）。ΔE76 不是椭圆均匀色差度量；默认 10 只用于找出「一眼难以区分」的候选对，不做精细感知评分。
- **灰度打印**：按 WCAG 相对亮度换算 CIELAB L*，比较最接近一对的 ΔL*。它不模拟打印机油墨/纸张，只给出明度冗余的下界提示。
- **对比度**：WCAG 2.x 相对亮度比 `(L1+0.05)/(L2+0.05)`；默认 3:1 只针对非文本图形对象。细线、浅色填充、小字号文字应更严格（正文文字通常需 4.5:1）。
- **alpha**：按常见网页/绘图库语义在 sRGB 通道上先与 `--bg` 合成，再计算。实际导出时若背景不是纯色或有叠加透明层，结果可能不同。

## 诚实边界

- 只看颜色本身，**不看**线宽、点径、标记形状、虚线、纹理、字号、图例位置、透明度叠层或最终渲染后的抗锯齿；同一组颜色在不同尺寸/背景上的结论可能不同，最终必须在导出尺寸和实际格式（PNG/PDF/黑白打印）下目视复核。
- 类别数很多时（例如 >8 条线），光靠颜色不够；请同时加线型/点形/直接标注，不要用本工具刷出 PASS 后就只靠颜色。
- 颜色名称仅用于报告定位；工具不理解语义（例如「对照/处理」），也不判断配色是否美观或符合期刊品牌规范。
- 内置 `okabe-ito` 只是通用色觉友好参考：完整 8 色在灰度明度差和白底亮色对比度上仍会被本工具报出问题；`okabe-ito-deep` 是白底对比度较高的 4 色子集，但灰度 ΔL* 也不自动达标（`bluish-green` 与 `reddish-purple` 很接近）。没有任何调色板能替你在最终输出上复核。
- 没做 SVG/CSS/图片解析，也不改图；它只检查你交给它的颜色列表。

## 上游

- 选题来自 2026-12-22 nightshift 雷达（`radar/2026-12-22/raw.json` 219 条、`scored.json` 219 条，A/B/C = 14/101/104）中的 `JLSteenwyk/iris`（MIT，雷达时 239 stars、创建 3 天、17 个科研 agent skills）。Iris 的 `colorblind-friendly` skill 把「色觉模拟 + 灰度 + 对比度」带进了科研出图流程。
- 方法依据：Machado et al. (2009), *A Physiologically-based Model for Simulation of Color Vision Deficiency*, IEEE TVCG, DOI `10.1109/TVCG.2009.113`；Okabe & Ito (2008), *Color Universal Design* 调色板。
- 详见 `upstream.md`。

## 许可

MIT，见 `LICENSE`。代码与文档为本仓原创；未复制上游仓库代码。

## 原创

- Iris 的 colorblind-friendly 依赖 matplotlib / numpy / colorspacious / pymupdf 等一整套研究出图栈；colorproof 用**纯 Python 标准库**写了一个可单独分发的小 CLI，拷一个文件就能离线跑，无任何第三方依赖。
- 新增了面向工程流程的 `--json` 输出、稳定退出码、`--file` 配色表、`--bg` 实际背景合成、`#rrggbbaa` 透明度处理、`okabe-ito-deep` 四色子集与可调阈值，方便直接放进 CI 或出图脚本守门。
- 输出以「正常色觉 / 三种色盲 / 灰度 / 背景对比度」分段并明确指出最接近的一对颜色标签，给出不加颜色也能区分的冗余编码建议；不替用户静默改色。
