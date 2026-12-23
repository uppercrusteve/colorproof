import contextlib
import io
import json
import os
import tempfile
import unittest

import colorproof as cp


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cp.main(argv)
    return code, out.getvalue(), err.getvalue()


class ColorproofTest(unittest.TestCase):
    def test_parse_hex_forms_and_invalid(self):
        self.assertEqual(cp.parse_hex("#fff"), ((255, 255, 255), 1.0))
        self.assertEqual(cp.parse_hex("#1f77b4"), ((31, 119, 180), 1.0))
        self.assertEqual(cp.parse_hex("11223380"), ((17, 34, 51), 128 / 255))
        self.assertEqual(cp.normalize_hex("#ABC"), "#aabbcc")
        self.assertEqual(cp.normalize_hex("#0072B280"), "#0072b280")
        for bad in ("", "#12", "#gggggg", "#12345", "red"):
            with self.assertRaises(cp.InputError):
                cp.parse_hex(bad)

    def test_alpha_compositing_over_background(self):
        r = cp.evaluate_colors([("half", "#0072B280"), ("solid", "#D55E00")])
        colors = {c["label"]: c for c in r["colors"]}
        self.assertEqual(colors["solid"]["composited_hex"], "#d55e00")
        # 0.502*#0072B2 + 0.498*#ffffff -> 约 #7fb8d8
        self.assertEqual(colors["half"]["composited_hex"], "#7fb8d8")
        self.assertEqual(colors["half"]["hex"], "#0072b280")
        self.assertAlmostEqual(colors["half"]["alpha"], 0.502, places=3)
        # 换到黑底，半透明色被合成成更深的颜色
        rb = cp.evaluate_colors([("half", "#0072B280")], bg="#000000")
        self.assertEqual(rb["colors"][0]["composited_hex"], "#003959")
        with self.assertRaises(cp.InputError):
            cp.evaluate_colors([("x", "#000000")], bg="#ffffff80")

    def test_lab_luminance_and_contrast_reference_values(self):
        self.assertAlmostEqual(cp.rgb_to_lab((255, 255, 255))[0], 100.0, places=3)
        self.assertAlmostEqual(cp.rgb_to_lab((100, 100, 100))[0], 42.3746, places=3)
        self.assertAlmostEqual(cp.rgb_to_lab((0, 0, 0))[0], 0.0, places=5)
        self.assertAlmostEqual(
            cp.contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0, places=3
        )
        self.assertAlmostEqual(
            cp.contrast_ratio(cp.parse_hex("#777777")[0], (255, 255, 255)),
            4.478,
            places=3,
        )
        self.assertAlmostEqual(
            cp.grayscale_lightness(cp.parse_hex("#777777")[0]), 50.034, places=2
        )
        self.assertEqual(cp.grayscale_lightness((0, 0, 0)), 0.0)
        self.assertAlmostEqual(cp.grayscale_lightness((255, 255, 255)), 100.0, places=3)

    def test_machado_matrix_invariants_and_preview(self):
        self.assertEqual(
            set(cp.CVD_MATRICES), {"protanopia", "deuteranopia", "tritanopia"}
        )
        for name, m in cp.CVD_MATRICES.items():
            for row in m:
                self.assertAlmostEqual(sum(row), 1.0, places=4, msg=name)
            white = cp.apply_matrix((1.0, 1.0, 1.0), m)
            black = cp.apply_matrix((0.0, 0.0, 0.0), m)
            for v in white:
                self.assertAlmostEqual(v, 1.0, places=4, msg=name)
            for v in black:
                self.assertAlmostEqual(v, 0.0, places=4, msg=name)
            preview = cp.cvd_rgb(cp.parse_hex("#d62728")[0], name)
            self.assertEqual(len(preview), 3)
            self.assertTrue(all(isinstance(x, int) and 0 <= x <= 255 for x in preview))

    def test_safe_three_color_palette_passes(self):
        raw = [("black", "#000000"), ("blue", "#0072B2"), ("green", "#009E73")]
        r = cp.evaluate_colors(raw)
        self.assertTrue(r["passed"])
        for view in ("normal", "protanopia", "deuteranopia", "tritanopia"):
            self.assertTrue(r["views"][view]["passed"], view)
            self.assertGreaterEqual(r["views"][view]["min_delta_e"], 10.0)
        self.assertTrue(r["grayscale"]["passed"])
        self.assertTrue(r["contrast"]["passed"])
        code, out, _ = run_cli(["#000000", "#0072B2", "#009E73"])
        self.assertEqual(code, 0)
        self.assertIn("[PASS]", out)

    def test_red_green_pair_fails_deuteranopia(self):
        r = cp.evaluate_colors([("red", "#d62728"), ("green", "#2ca02c")])
        self.assertFalse(r["passed"])
        self.assertTrue(r["views"]["normal"]["passed"])
        self.assertFalse(r["views"]["deuteranopia"]["passed"])
        self.assertLess(r["views"]["deuteranopia"]["min_delta_e"], 10.0)
        self.assertEqual(r["views"]["deuteranopia"]["closest_pair"], ["red", "green"])
        self.assertTrue(any("色觉" in s for s in r["suggestions"]))
        code, out, _ = run_cli(["--json", "#d62728", "#2ca02c"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["passed"])
        self.assertEqual(data["tool"], "colorproof")

    def test_threshold_controls_findings(self):
        raw = [("red", "#d62728"), ("green", "#2ca02c")]
        self.assertTrue(cp.evaluate_colors(raw, min_delta=7.0)["passed"])
        self.assertFalse(cp.evaluate_colors(raw, min_delta=8.0)["passed"])
        blue_vermilion = [("blue", "#0072B2"), ("vermilion", "#D55E00")]
        default = cp.evaluate_colors(blue_vermilion)
        self.assertTrue(all(v["passed"] for v in default["views"].values()))
        self.assertFalse(default["grayscale"]["passed"])
        self.assertAlmostEqual(default["grayscale"]["min_delta_l"], 8.21, places=2)
        relaxed = cp.evaluate_colors(blue_vermilion, min_delta=8.0)
        self.assertTrue(relaxed["grayscale"]["passed"])
        self.assertTrue(relaxed["passed"])

    def test_tab10_style_palette_reports_multiple_risks(self):
        raw = [
            (f"C{i}", h)
            for i, h in enumerate(
                [
                    "#1f77b4",
                    "#ff7f0e",
                    "#2ca02c",
                    "#d62728",
                    "#9467bd",
                    "#8c564b",
                    "#e377c2",
                    "#7f7f7f",
                    "#bcbd22",
                    "#17becf",
                ],
                1,
            )
        ]
        r = cp.evaluate_colors(raw)
        self.assertFalse(r["passed"])
        self.assertFalse(r["views"]["protanopia"]["passed"])
        self.assertFalse(r["views"]["deuteranopia"]["passed"])
        self.assertFalse(r["grayscale"]["passed"])
        self.assertFalse(r["contrast"]["passed"])
        self.assertGreaterEqual(len(r["suggestions"]), 3)
        code, out, _ = run_cli(["--json"] + [h for _, h in raw])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["contrast"]["passed"])

    def test_okabe_ito_is_cvd_safe_but_needs_grayscale_contrast_review(self):
        r = cp.evaluate_colors(cp.PALETTES["okabe-ito"])
        for view in ("normal", "protanopia", "deuteranopia", "tritanopia"):
            self.assertTrue(r["views"][view]["passed"], view)
        # 全 8 色并非自动通过：亮色白底对比度、灰度明度差都要如实报
        self.assertFalse(r["passed"])
        self.assertFalse(r["grayscale"]["passed"])
        self.assertFalse(r["contrast"]["passed"])
        failing = {x["label"] for x in r["contrast"]["failures"]}
        self.assertIn("yellow", failing)
        self.assertIn("orange", failing)
        self.assertNotIn("black", failing)

    def test_okabe_ito_deep_cvd_and_contrast_pass_grayscale_fails(self):
        r = cp.evaluate_colors(cp.PALETTES["okabe-ito-deep"])
        for view in ("normal", "protanopia", "deuteranopia", "tritanopia"):
            self.assertTrue(r["views"][view]["passed"], view)
        self.assertTrue(r["contrast"]["passed"])
        self.assertFalse(r["grayscale"]["passed"])
        self.assertFalse(r["passed"])

    def test_contrast_uses_background_and_threshold(self):
        yellow = [("yellow", "#F0E442")]
        on_white = cp.evaluate_colors(yellow)
        self.assertFalse(on_white["passed"])
        self.assertEqual(on_white["contrast"]["failures"][0]["label"], "yellow")
        self.assertAlmostEqual(
            on_white["contrast"]["values"][0]["contrast"], 1.32, places=2
        )
        on_black = cp.evaluate_colors(yellow, bg="#000000")
        self.assertTrue(on_black["passed"])
        self.assertAlmostEqual(
            on_black["contrast"]["values"][0]["contrast"], 15.88, places=2
        )
        relaxed = cp.evaluate_colors(yellow, min_contrast=1.0)
        self.assertTrue(relaxed["passed"])
        self.assertTrue(any("对比度" in s for s in on_white["suggestions"]))

    def test_single_color_skips_pairwise(self):
        r = cp.evaluate_colors([("only", "#0072B2")])
        self.assertTrue(r["passed"])
        for v in r["views"].values():
            self.assertIsNone(v["min_delta_e"])
            self.assertIsNone(v["closest_pair"])
        self.assertIsNone(r["grayscale"]["min_delta_l"])
        self.assertIn("至少 2 个颜色", cp.format_report(r))

    def test_duplicate_labels_are_disambiguated(self):
        r = cp.evaluate_colors([("a", "#000000"), ("a", "#0072B2"), ("", "#009E73")])
        self.assertEqual([c["label"] for c in r["colors"]], ["a", "a (2)", "C3"])
        self.assertEqual(r["views"]["normal"]["closest_pair"], ["a", "a (2)"])

    def test_file_input_labels_and_comments(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "palette.txt")
            with open(p, "w", encoding="utf-8-sig", newline="\n") as f:
                f.write(
                    "; 注释\n// 另一个注释\n\ncontrol = #000000\ntreatment: #0072B2\n#009E73\n"
                )
            code, out, _ = run_cli(["--file", p, "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(
            [c["label"] for c in data["colors"]], ["control", "treatment", "C3"]
        )
        self.assertTrue(data["passed"])

    def test_invalid_inputs_return_2(self):
        cases = [
            [],
            ["#zzzzzz"],
            ["--palette", "okabe-ito", "#000000"],
            ["--palette", "nope"],
            ["#000000", "--min-delta", "-1"],
            ["--bg", "#xyz", "#000000"],
        ]
        for argv in cases:
            if argv and argv[0] == "--palette" and argv[1] == "nope":
                with (
                    self.assertRaises(SystemExit) as cm,
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    cp.main(argv)
                self.assertEqual(cm.exception.code, 2)
                continue
            code, _out, err = run_cli(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("输入错误", err)
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "bad.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("no color here\n")
            self.assertEqual(run_cli(["--file", p])[0], 2)
            self.assertEqual(run_cli(["--file", os.path.join(td, "missing.txt")])[0], 2)

    def test_list_palettes_and_json_shape(self):
        code, out, _ = run_cli(["--list-palettes"])
        self.assertEqual(code, 0)
        self.assertIn("okabe-ito", out)
        self.assertIn("okabe-ito-deep", out)
        code, out, _ = run_cli(["--json", "--palette", "okabe-ito-deep"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        for key in (
            "tool",
            "version",
            "passed",
            "background",
            "thresholds",
            "colors",
            "views",
            "grayscale",
            "contrast",
            "suggestions",
        ):
            self.assertIn(key, data)
        self.assertEqual(data["background"], "#ffffff")
        self.assertEqual(len(data["colors"]), 4)
        self.assertEqual(data["thresholds"], {"min_delta_e": 10.0, "min_contrast": 3.0})
        # JSON 输出可再次被解析、无 NaN/Infinity
        self.assertEqual(
            json.loads(json.dumps(data, allow_nan=False))["tool"], "colorproof"
        )

    def test_report_has_required_sections(self):
        r = cp.evaluate_colors([("red", "#d62728"), ("green", "#2ca02c")])
        text = cp.format_report(r)
        for needle in (
            "正常色觉",
            "红色盲模拟",
            "绿色盲模拟",
            "蓝色盲模拟",
            "灰度/黑白打印",
            "结论:",
            "建议:",
        ):
            self.assertIn(needle, text)
        self.assertIn("FAIL", text)


if __name__ == "__main__":
    unittest.main()
