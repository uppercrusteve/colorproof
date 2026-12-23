#!/usr/bin/env python
"""colorproof: 投稿前给图表配色做可读性预检的零依赖 CLI。

检查三件事：
1. 正常色觉与红/绿/蓝三种色觉缺陷模拟后，类别颜色两两是否还分得开（CIELAB ΔE76）。
2. 黑白/灰度打印时，类别颜色两两的 L* 明度差是否还够。
3. 每个颜色与指定背景的 WCAG 对比度（默认 ≥ 3:1，非文本图形对象阈值）。

这是启发式筛查，不是临床色觉诊断，也不能替代在最终尺寸、线宽、透明度和输出格式上的目视检查。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass

__version__ = "0.1.0"
DEFAULT_BG = "#ffffff"
DEFAULT_MIN_DELTA = 10.0
DEFAULT_MIN_CONTRAST = 3.0

# Okabe & Ito (2008) 色觉友好配色；通用参考值，不随工具改写。
PALETTES: dict[str, list[tuple[str, str]]] = {
    "okabe-ito": [
        ("black", "#000000"),
        ("orange", "#E69F00"),
        ("sky-blue", "#56B4E9"),
        ("bluish-green", "#009E73"),
        ("yellow", "#F0E442"),
        ("blue", "#0072B2"),
        ("vermilion", "#D55E00"),
        ("reddish-purple", "#CC79A7"),
    ],
    # 白底上对比度相对高的 4 色子集（不含亮黄、天蓝、橙与黑）；仍按实际背景复检。
    "okabe-ito-deep": [
        ("blue", "#0072B2"),
        ("vermilion", "#D55E00"),
        ("bluish-green", "#009E73"),
        ("reddish-purple", "#CC79A7"),
    ],
}

# Machado, Oliveira & Fernandes (2009), severity 1.0，作用于线性 RGB。
CVD_MATRICES: dict[str, tuple[tuple[float, float, float], ...]] = {
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritanopia": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}
VIEW_LABELS = {
    "normal": "正常色觉",
    "protanopia": "红色盲模拟 (protanopia)",
    "deuteranopia": "绿色盲模拟 (deuteranopia)",
    "tritanopia": "蓝色盲模拟 (tritanopia)",
}
HEX_RX = re.compile(
    r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"
)
FILE_HEX_RX = re.compile(
    r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b"
)
WHITE_D65 = (0.95047, 1.0, 1.08883)


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Color:
    label: str
    source_hex: str
    rgb: tuple[int, int, int]  # 已按 alpha 与背景合成后的 sRGB
    alpha: float


def parse_hex(text: str) -> tuple[int, int, int, float]:
    """解析 #rgb/#rgba/#rrggbb/#rrggbbaa，返回 ((r,g,b), alpha)。"""
    s = (text or "").strip()
    m = HEX_RX.match(s)
    if not m:
        raise InputError(
            f"不是合法十六进制颜色: {text!r}（支持 #rgb/#rgba/#rrggbb/#rrggbbaa）"
        )
    h = m.group(1)
    if len(h) in (3, 4):
        h = "".join(ch * 2 for ch in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
    return (r, g, b), a


def normalize_hex(text: str) -> str:
    rgb, a = parse_hex(text)
    base = "#%02x%02x%02x" % rgb
    return base + ("%02x" % round(a * 255) if a < 1.0 else "")


def blend(
    fg: tuple[int, int, int], alpha: float, bg: tuple[int, int, int]
) -> tuple[int, int, int]:
    """按 sRGB 通道与背景合成（常见网页/绘图库语义）。"""
    return tuple(int(round(alpha * f + (1.0 - alpha) * b)) for f, b in zip(fg, bg))  # type: ignore[return-value]


def srgb_to_linear(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def lin(v: int) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return lin(rgb[0]), lin(rgb[1]), lin(rgb[2])


def linear_to_srgb8(lin: tuple[float, float, float]) -> tuple[int, int, int]:
    def enc(c: float) -> int:
        c = min(1.0, max(0.0, c))
        s = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
        return int(round(min(1.0, max(0.0, s)) * 255))

    return enc(lin[0]), enc(lin[1]), enc(lin[2])


def apply_matrix(
    lin: tuple[float, float, float], m: tuple[tuple[float, float, float], ...]
) -> tuple[float, float, float]:
    return tuple(
        min(1.0, max(0.0, row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2]))
        for row in m
    )  # type: ignore[return-value]


def linear_to_lab(lin: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = lin
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b
    xr, yr, zr = x / WHITE_D65[0], y / WHITE_D65[1], z / WHITE_D65[2]
    eps = (6 / 29) ** 3
    kappa = 1 / (3 * (6 / 29) ** 2)

    def f(t: float) -> float:
        return t ** (1 / 3) if t > eps else t * kappa + 4 / 29

    fx, fy, fz = f(xr), f(yr), f(zr)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    return linear_to_lab(srgb_to_linear(rgb))


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = srgb_to_linear(rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def grayscale_lightness(rgb: tuple[int, int, int]) -> float:
    """黑白打印时的 CIELAB L*（0 黑，100 白）。"""
    y = relative_luminance(rgb)
    eps = (6 / 29) ** 3
    fy = y ** (1 / 3) if y > eps else y / (3 * (6 / 29) ** 2) + 4 / 29
    return 116 * fy - 16


def contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    y1, y2 = relative_luminance(rgb1), relative_luminance(rgb2)
    hi, lo = max(y1, y2), min(y1, y2)
    return (hi + 0.05) / (lo + 0.05)


def delta_e(
    lab1: tuple[float, float, float], lab2: tuple[float, float, float]
) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(lab1, lab2)))


def _closest_pair(points: list[tuple[float, ...]]) -> tuple[float, int, int] | None:
    if len(points) < 2:
        return None
    best: tuple[float, int, int] | None = None
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            d = math.sqrt(sum((a - b) ** 2 for a, b in zip(points[i], points[j])))
            if best is None or d < best[0]:
                best = (d, i, j)
    return best


def cvd_rgb(rgb: tuple[int, int, int], kind: str) -> tuple[int, int, int]:
    """模拟色觉缺陷后的 sRGB 近似预览色（clamp 后）。"""
    return linear_to_srgb8(apply_matrix(srgb_to_linear(rgb), CVD_MATRICES[kind]))


def evaluate_colors(
    raw_colors: list[tuple[str, str]],
    bg: str = DEFAULT_BG,
    min_delta: float = DEFAULT_MIN_DELTA,
    min_contrast: float = DEFAULT_MIN_CONTRAST,
) -> dict:
    """对 (label, hex) 列表做筛查并返回可 JSON 序列化的结果。"""
    if not raw_colors:
        raise InputError("至少需要一个颜色")
    if min_delta < 0 or min_contrast < 0:
        raise InputError("阈值不能为负数")
    bg_rgb_raw, bg_alpha = parse_hex(bg)
    if bg_alpha < 1.0:
        raise InputError("背景色必须不透明（不要带 alpha）")
    bg_rgb = bg_rgb_raw
    colors: list[Color] = []
    used: set[str] = set()
    for i, (label, text) in enumerate(raw_colors, 1):
        rgb_raw, a = parse_hex(text)
        rgb = blend(rgb_raw, a, bg_rgb) if a < 1.0 else rgb_raw
        base_label = (label or "").strip() or f"C{i}"
        lab = base_label
        n = 2
        while lab in used:
            lab = f"{base_label} ({n})"
            n += 1
        used.add(lab)
        colors.append(
            Color(label=lab, source_hex=normalize_hex(text), rgb=rgb, alpha=a)
        )

    labs = [rgb_to_lab(c.rgb) for c in colors]
    views: dict[str, dict] = {}
    for view in ("normal", *CVD_MATRICES.keys()):
        if view == "normal":
            view_labs = labs
        else:
            view_labs = [
                linear_to_lab(apply_matrix(srgb_to_linear(c.rgb), CVD_MATRICES[view]))
                for c in colors
            ]
        close = _closest_pair(view_labs)  # type: ignore[arg-type]
        if close is None:
            views[view] = {"passed": True, "min_delta_e": None, "closest_pair": None}
        else:
            d, i, j = close
            views[view] = {
                "passed": d >= min_delta,
                "min_delta_e": round(d, 2),
                "closest_pair": [colors[i].label, colors[j].label],
            }

    gray = [grayscale_lightness(c.rgb) for c in colors]
    gray_close = _closest_pair([(g,) for g in gray])
    if gray_close is None:
        grayscale = {"passed": True, "min_delta_l": None, "closest_pair": None}
    else:
        d, i, j = gray_close
        grayscale = {
            "passed": d >= min_delta,
            "min_delta_l": round(d, 2),
            "closest_pair": [colors[i].label, colors[j].label],
        }

    contrasts = []
    for c in colors:
        ratio = contrast_ratio(c.rgb, bg_rgb)
        contrasts.append(
            {
                "label": c.label,
                "hex": c.source_hex,
                "contrast": round(ratio, 2),
                "passed": ratio >= min_contrast,
            }
        )
    contrast_results = {
        "passed": all(x["passed"] for x in contrasts),
        "min_contrast": min_contrast,
        "values": contrasts,
        "failures": [x for x in contrasts if not x["passed"]],
    }
    passed = (
        all(v["passed"] for v in views.values())
        and grayscale["passed"]
        and contrast_results["passed"]
    )
    suggestions: list[str] = []
    if not views["normal"]["passed"]:
        suggestions.append(
            "正常色觉下已有颜色过于接近：先去掉重复色或明显拉开色相/深浅，再复检色觉模拟。"
        )
    if any(not views[v]["passed"] for v in CVD_MATRICES):
        suggestions.append(
            "色觉模拟下有颜色靠得太近：同时用点形、线型、纹理或直接标注，不要只靠颜色区分；或改用 --palette okabe-ito-deep 后在自己的背景上复检。"
        )
    if not grayscale["passed"]:
        suggestions.append(
            "黑白打印时明度差不足：把接近的颜色拉开明度（一深一浅），或增加形状/线型/标签冗余编码。"
        )
    if not contrast_results["passed"]:
        suggestions.append(
            f"部分颜色在背景 {bg} 上对比度低于 {min_contrast:g}:1：加描边、改深色或换背景；浅色细线和小标记尤其要检查。"
        )
    if passed:
        suggestions.append(
            "启发式筛查通过；仍请在最终输出尺寸、最小线宽/点径和实际导出格式（PNG/PDF/灰度打印）下目视复核。"
        )

    return {
        "tool": "colorproof",
        "version": __version__,
        "passed": passed,
        "background": normalize_hex(bg),
        "thresholds": {"min_delta_e": min_delta, "min_contrast": min_contrast},
        "colors": [
            {
                "label": c.label,
                "hex": c.source_hex,
                "composited_hex": "#%02x%02x%02x" % c.rgb,
                "alpha": round(c.alpha, 3),
            }
            for c in colors
        ],
        "views": views,
        "grayscale": grayscale,
        "contrast": contrast_results,
        "suggestions": suggestions,
    }


def format_report(r: dict) -> str:
    t = r["thresholds"]
    lines = [
        f"colorproof {r['version']} · 配色可读性预检（启发式筛查，非临床诊断）",
        f"背景 {r['background']} · 两两区分阈值 ΔE/L* ≥ {t['min_delta_e']:g} · 背景对比度 ≥ {t['min_contrast']:g}:1",
        "颜色: "
        + ", ".join(
            f"{c['label']}={c['hex']}"
            + (f"→{c['composited_hex']}" if c["alpha"] < 1 else "")
            for c in r["colors"]
        ),
        "",
    ]
    for view in ("normal", *CVD_MATRICES.keys()):
        v = r["views"][view]
        tag = "PASS" if v["passed"] else "FAIL"
        detail = (
            "至少 2 个颜色才做两两检查"
            if v["min_delta_e"] is None
            else (
                f"最接近的一对 {v['closest_pair'][0]} / {v['closest_pair'][1]}：ΔE {v['min_delta_e']:.2f}"
            )
        )
        lines.append(f"[{tag}] {VIEW_LABELS[view]}: {detail}")
    g = r["grayscale"]
    gd = (
        "至少 2 个颜色才做两两检查"
        if g["min_delta_l"] is None
        else (
            f"最接近的一对 {g['closest_pair'][0]} / {g['closest_pair'][1]}：ΔL* {g['min_delta_l']:.2f}"
        )
    )
    lines.append(f"[{'PASS' if g['passed'] else 'FAIL'}] 灰度/黑白打印: {gd}")
    c = r["contrast"]
    if c["failures"]:
        lines.append(f"[FAIL] 背景对比度（阈值 {t['min_contrast']:g}:1）:")
        for f in c["failures"]:
            lines.append(f"       {f['label']} {f['hex']}: {f['contrast']:.2f}:1")
    else:
        lines.append(f"[PASS] 背景对比度（阈值 {t['min_contrast']:g}:1）")
    lines.append("")
    lines.append(
        "结论: "
        + (
            "通过（启发式预检；仍需在最终尺寸目视复核）"
            if r["passed"]
            else "未通过：有颜色区分或对比度风险，需复核"
        )
    )
    if not r["passed"]:
        lines.append("建议:")
        lines.extend(f"- {s}" for s in r["suggestions"])
    return "\n".join(lines)


def _collect_from_file(path: str) -> list[tuple[str, str]]:
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise InputError(f"读不了 {path}: {e}") from e
    out: list[tuple[str, str]] = []
    for n, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith(";") or line.startswith("//"):
            continue
        m = FILE_HEX_RX.search(line)
        if not m:
            raise InputError(f"{path} 第 {n} 行没有十六进制颜色: {raw!r}")
        label = line[: m.start()].strip(" \t:=,-")
        out.append((label, m.group(0)))
    if not out:
        raise InputError(f"{path} 里没有颜色")
    return out


def _parse_positional(tokens: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for tok in tokens:
        for part in re.split(r"[,\uFF0C\s]+", tok.strip()):
            if not part:
                continue
            label = ""
            value = part
            if "=" in part:
                label, value = part.split("=", 1)
            out.append((label, value))
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="colorproof",
        description="投稿前给图表配色做可读性预检：色觉缺陷模拟、灰度打印明度差、背景对比度（零依赖、离线）。",
    )
    p.add_argument(
        "colors",
        nargs="*",
        help="颜色：#rrggbb / #rgb / #rrggbbaa，可逗号或空格分隔；也可写 名称=#rrggbb",
    )
    p.add_argument("--palette", choices=sorted(PALETTES), help="使用内置参考调色板")
    p.add_argument(
        "--file",
        help="从文本文件读颜色（每行一个；可用 '名称 #rrggbb'；; 或 // 开头为注释）",
    )
    p.add_argument(
        "--bg",
        default=DEFAULT_BG,
        help=f"图表背景色（默认 {DEFAULT_BG}）；带 alpha 的颜色会先合成到它",
    )
    p.add_argument(
        "--min-delta",
        type=float,
        default=DEFAULT_MIN_DELTA,
        help=f"两两区分阈值：CIELAB ΔE76 与灰度 ΔL* 共用（默认 {DEFAULT_MIN_DELTA:g}，启发式）",
    )
    p.add_argument(
        "--min-contrast",
        type=float,
        default=DEFAULT_MIN_CONTRAST,
        help=f"每个颜色对背景的 WCAG 对比度下限（默认 {DEFAULT_MIN_CONTRAST:g}:1）",
    )
    p.add_argument("--json", action="store_true", help="输出机读 JSON（适合 CI）")
    p.add_argument("--list-palettes", action="store_true", help="列出内置调色板与色值")
    p.add_argument("--version", action="version", version=f"colorproof {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_intermixed_args(argv)
    if args.list_palettes:
        for name, items in PALETTES.items():
            print(
                f"{name} ({len(items)} 色): "
                + ", ".join(f"{label}={hexv}" for label, hexv in items)
            )
        return 0
    try:
        sources = (
            int(bool(args.colors)) + int(bool(args.palette)) + int(bool(args.file))
        )
        if sources == 0:
            raise InputError("请提供颜色，或用 --palette / --file / --list-palettes")
        if sources > 1:
            raise InputError("颜色位置参数、--palette、--file 只能选一种")
        if args.palette:
            raw_colors = list(PALETTES[args.palette])
        elif args.file:
            raw_colors = _collect_from_file(args.file)
        else:
            raw_colors = _parse_positional(args.colors)
        result = evaluate_colors(
            raw_colors,
            bg=args.bg,
            min_delta=args.min_delta,
            min_contrast=args.min_contrast,
        )
    except InputError as e:
        print(f"colorproof: 输入错误: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
