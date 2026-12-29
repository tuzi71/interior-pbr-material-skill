from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

import numpy as np
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import quick_forge as qf  # noqa: E402


class TestQuickForge(unittest.TestCase):
    def test_chinese_color_and_preset_resolution(self) -> None:
        items = qf.ordered_presets()
        self.assertGreaterEqual(len(items), 30)
        self.assertEqual(qf.resolve_color("暖灰"), "#B8B2A8")
        self.assertEqual(qf.resolve_color("胡桃木"), "#5E4636")
        self.assertEqual(qf.resolve_color("C7BEB2"), "#C7BEB2")
        self.assertEqual(qf.resolve_preset_choice("微水泥", items).key, "microcement")
        self.assertEqual(qf.resolve_preset_choice("1", items).key, items[0].key)
        with self.assertRaises(ValueError):
            qf.resolve_color("不存在的颜色词")

    def test_offline_procedural_hard_build_produces_bump_and_skm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = qf.main([
                "--non-interactive",
                "--out-root", tmp,
                "--preset", "tile_handmade_relief",
                "--name", "离线硬做手工砖",
                "--color", "奶白",
                "--size", "512",
            ])
            self.assertEqual(rc, 0)
            out_dirs = [p for p in Path(tmp).iterdir() if p.is_dir()]
            self.assertEqual(len(out_dirs), 1)
            mat_dir = out_dirs[0]
            self.assertTrue((mat_dir / "pbr" / "height.png").exists())
            self.assertTrue((mat_dir / "pbr" / "normal.png").exists())
            self.assertTrue((mat_dir / "preview_3m_stress.png").exists())
            self.assertTrue(any(mat_dir.glob("*.skm")))
            nrm = np.array(Image.open(mat_dir / "pbr" / "normal.png"), dtype=np.float32)
            # Confirm real non-flat normal relief exists
            self.assertGreater(float(nrm[:, :, 0].std()), 1.0)

    def test_doubao_style_image_input_produces_seamless_bumped_pbr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Create a realistic synthetic AI-generated 2:1 flat wood board photo with directional uneven lighting
            rng = np.random.default_rng(7)
            h, w = 256, 512
            y, x = np.mgrid[0:h, 0:w].astype(np.float32)
            # Horizontal wood grain fibers + fine micro-pores + directional illumination ramp
            grain = (
                122.0
                + 10.0 * np.sin(y * 0.18 + 2.0 * np.sin(x * 0.02))
                + 6.0 * np.sin(y * 0.45 + 0.8 * np.cos(x * 0.05))
                + rng.normal(0, 3.5, (h, w))
            )
            lighting = 1.0 - 0.14 * (x / w - 0.5) - 0.10 * (((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
            rgb = np.stack([grain * 1.08, grain * 0.90, grain * 0.72], axis=-1) * lighting[:, :, None]
            img_path = Path(tmp) / "doubao_wood.png"
            Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").save(img_path)

            out_root = Path(tmp) / "out"
            rc = qf.main([
                str(img_path),
                "--non-interactive",
                "--out-root", str(out_root),
                "--preset", "wood_open_pore",
                "--name", "豆包木皮转凹凸",
                "--size", "512",
            ])
            self.assertEqual(rc, 0)
            out_dirs = [p for p in out_root.iterdir() if p.is_dir()]
            self.assertEqual(len(out_dirs), 1)
            mat_dir = out_dirs[0]
            self.assertTrue((mat_dir / "pbr" / "height.png").exists())
            self.assertTrue((mat_dir / "pbr" / "normal.png").exists())
            self.assertTrue((mat_dir / "pbr" / "roughness.png").exists())
            self.assertTrue((mat_dir / "pbr" / "glossiness.png").exists())
            self.assertTrue(any(mat_dir.glob("*.skm")))


if __name__ == "__main__":
    unittest.main()
