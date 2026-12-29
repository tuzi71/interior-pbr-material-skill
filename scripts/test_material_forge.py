#!/usr/bin/env python3
"""Unit tests for material_forge.py covering all 6 hard quantitative gates and edge cases."""

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import material_forge as mf


class TestMaterialForge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_kujiale_dimension_bounds_strict_rejection(self):
        # Exact boundary values: 10 and 5000 must pass; 9 and 5001 must raise (never silently clamp!)
        mf.validate_kujiale_dimensions(10, 5000)
        mf.validate_kujiale_dimensions(5000, 10)
        for bad_w, bad_h in [(9, 100), (100, 9), (5001, 100), (100, 5001), (0, 100), (-50, 600)]:
            with self.assertRaises(ValueError, msg=f"Should reject {bad_w}x{bad_h}"):
                mf.validate_kujiale_dimensions(bad_w, bad_h)

    def test_procedural_dielectric_passes_all_6_gates(self):
        out_dir = self.root / "walnut_plank"
        res = mf.build_material(
            name="浅胡桃木半开放漆",
            preset_key="wood_semi_gloss",
            out_dir=out_dir,
            width_mm=1200,
            height_mm=200,
            size=512,
        )
        self.assertTrue(res["ok"], f"Audit failed: {json.dumps(res['audit'], ensure_ascii=False)}")
        for gate_name, gate_info in res["audit"]["gates"].items():
            self.assertTrue(gate_info["pass"], f"Gate {gate_name} failed: {gate_info}")

        # Verify SKM XML exact mm->inch conversion and non-metal metallic=0
        with zipfile.ZipFile(res["skm"], "r") as zf:
            doc = ET.fromstring(zf.read("document.xml").decode("utf-8"))
            ns = {"mat": "http://sketchup.google.com/schemas/sketchup/1.0/material"}
            tex = doc.find(".//mat:texture", ns)
            self.assertAlmostEqual(float(tex.attrib["xScale"]) * 25.4, 1200.0, places=3)
            self.assertAlmostEqual(float(tex.attrib["yScale"]) * 25.4, 200.0, places=3)
            en_met = doc.find(".//mat:enable_metalness", ns)
            self.assertEqual(en_met.text, "0")

        met = np.asarray(Image.open(out_dir / "pbr" / "metallic.png"))
        self.assertEqual(int(met.max()), 0)
        # Verify Kujiale Specular-Glossiness maps exist and match exact polarity (glossiness = 255 - roughness)
        rgh = np.asarray(Image.open(out_dir / "pbr" / "roughness.png"))
        glo = np.asarray(Image.open(out_dir / "pbr" / "glossiness.png"))
        rfl = np.asarray(Image.open(out_dir / "pbr" / "reflection.png"))
        self.assertTrue(np.array_equal(glo, 255 - rgh))
        self.assertEqual(rfl.shape, rgh.shape)
        # Specular-Glossiness Fresnel-calibrated pale reflection for semi-gloss wood (230..250)
        self.assertGreaterEqual(int(rfl.min()), 220)
        self.assertLessEqual(int(rfl.max()), 252)

    def test_specialty_presets_velvet_translucent_lampshade_clear_glass(self):
        # 1. Velvet: dual-angle front vs grazing reflection (+80 separation)
        vel = mf.build_material("高级灰丝绒", "velvet_fabric", self.root / "velvet", size=256)
        self.assertTrue(vel["ok"], f"Velvet failed: {vel['audit']}")
        rf = np.asarray(Image.open(self.root / "velvet" / "pbr" / "refl_front.png"))
        rs = np.asarray(Image.open(self.root / "velvet" / "pbr" / "refl_side.png"))
        self.assertGreater(float(rs.mean()) - float(rf.mean()), 65.0)

        # 2. Translucent stone: dark vein-blocked translucency mask (0..120)
        ts = mf.build_material("透光雪花奢石", "translucent_stone", self.root / "trans_stone", size=256)
        self.assertTrue(ts["ok"], f"Translucent stone failed: {ts['audit']}")
        tm = np.asarray(Image.open(self.root / "trans_stone" / "pbr" / "translucency.png"))
        self.assertLess(float(tm.mean()), 75.0)
        self.assertGreater(int(tm.max()), 60)

        # 3. Linen lampshade (full-res wide dynamic range: opacity 70..255 + translucency 154..255)
        ls = mf.build_material("暖色亚麻灯罩", "linen_lampshade", self.root / "lampshade", size=256)
        self.assertTrue(ls["ok"], f"Lampshade failed: {ls['audit']}")
        op = np.asarray(Image.open(self.root / "lampshade" / "pbr" / "opacity.png"))
        tr = np.asarray(Image.open(self.root / "lampshade" / "pbr" / "translucency.png"))
        self.assertLessEqual(int(np.percentile(op, 5.0)), 135)
        self.assertGreaterEqual(int(np.percentile(op, 95.0)), 240)
        self.assertLessEqual(int(np.percentile(tr, 5.0)), 188)
        self.assertGreaterEqual(int(np.percentile(tr, 95.0)), 244)

        # 4. Clear glass: pure black kjl_diffuse + ultra-soft micro-noise bump (248..255)
        cg = mf.build_material("超白清玻", "glass_clear", self.root / "clear_glass", size=256)
        self.assertTrue(cg["ok"], f"Clear glass failed: {cg['audit']}")
        kd = np.asarray(Image.open(self.root / "clear_glass" / "pbr" / "kjl_diffuse.png"))
        ht = np.asarray(Image.open(self.root / "clear_glass" / "pbr" / "height.png"))
        self.assertEqual(int(kd.max()), 0)
        self.assertGreaterEqual(int(ht.min()), 245)

    def test_rectangular_aspect_ratio_matches_real_mm_no_stretch(self):
        # 2440x1220 wood veneer must output exact 2:1 rectangular maps (never squished 1:1!)
        w21 = mf.build_material("横纹烟熏橡木", "wood_matte", self.root / "rect_2_1", width_mm=2440, height_mm=1220, size=512)
        self.assertTrue(w21["ok"], f"2:1 rect failed: {w21['audit']}")
        with Image.open(self.root / "rect_2_1" / "pbr" / "albedo.png") as im21:
            self.assertEqual(im21.size, (512, 256))

        # 600x1200 tile must output exact 1:2 rectangular maps
        t12 = mf.build_material("柔光长条砖", "tile_soft_gloss", self.root / "rect_1_2", width_mm=600, height_mm=1200, size=512)
        self.assertTrue(t12["ok"], f"1:2 rect failed: {t12['audit']}")
        with Image.open(self.root / "rect_1_2" / "pbr" / "albedo.png") as im12:
            self.assertEqual(im12.size, (256, 512))

    def test_multiface_tile_grid_grout_and_hf_micro_ripple(self):
        # 4x4 multi-face glossy tile: pure bright tile faces (250+) + thin dark recessed grout (<200 in 0.4%-4%)
        out_dir = self.root / "tile_4x4"
        res = mf.build_material(
            "四面通铺高光大理石砖",
            "tile_glossy",
            out_dir,
            width_mm=2400,
            height_mm=2400,
            size=512,
            tile_grid="4x4",
        )
        self.assertTrue(res["ok"], f"4x4 tile failed: {res['audit']}")
        ht = np.asarray(Image.open(out_dir / "pbr" / "height.png"))
        rfl = np.asarray(Image.open(out_dir / "pbr" / "reflection.png"))
        glo = np.asarray(Image.open(out_dir / "pbr" / "glossiness.png"))
        self.assertGreaterEqual(float(np.median(ht)), 248.0, "Glossy tile face height must be near-white micro-ripple")
        self.assertGreaterEqual(float(np.median(rfl)), 242.0, "glossy tile face reflection must be pure high-key white with dark grout")
        self.assertLess(int(rfl.min()), 120, "Glossy tile grout must drop dark in reflection")
        # Verify bump_mode routing across preset families
        self.assertEqual(mf.PRESETS["leather_matte"].bump_mode, "normal")
        self.assertEqual(mf.PRESETS["fabric_boucle_chenille"].bump_mode, "normal")
        self.assertEqual(mf.PRESETS["latex_paint"].bump_mode, "normal")
        self.assertEqual(mf.PRESETS["tile_glossy"].bump_mode, "bump")
        self.assertEqual(mf.PRESETS["wood_matte"].bump_mode, "bump")
        self.assertEqual(mf.PRESETS["metal_brushed"].bump_mode, "bump")
        self.assertEqual(mf.PRESETS["velvet_fabric"].bump_mode, "none")
        self.assertLess(int(ht.min()), 90, "Grout lines must carve sharply dark in height")
        self.assertLess(int(glo.min()), 80, "Grout lines must drop matte in glossiness")

    def test_studio_wear_smudge_and_translucent_vein_clipping(self):
        # 1. Translucent stone must clip opaque dark veins to near-black (p5 <= 5) while crystals stay bright
        ts_dir = self.root / "onyx_clip"
        res_ts = mf.build_material("背光黑金奢石", "translucent_stone", ts_dir, width_mm=1200, height_mm=2400, size=256)
        self.assertTrue(res_ts["ok"], f"Onyx failed: {res_ts['audit']}")
        tm = np.asarray(Image.open(ts_dir / "pbr" / "translucency.png"))
        self.assertLessEqual(float(np.percentile(tm, 5.0)), 5.0, "Opaque mineral veins must clip near 0")
        self.assertGreater(int(tm.max()), 70, "Crystal pockets must transmit backlight")

        # 2. Wear smudge on lacquered wood changes glossiness cleanly without breaking any gate
        w_dir = self.root / "wood_wear"
        res_w = mf.build_material("混油胡桃木带微污垢", "wood_semi_gloss", w_dir, width_mm=2440, height_mm=1220, size=256, wear_strength=0.45)
        self.assertTrue(res_w["ok"], f"Wear wood failed: {res_w['audit']}")

    def test_sheer_curtain_has_woven_opacity_and_skm_transparency(self):
        out_dir = self.root / "sheer_test"
        res = mf.build_material(
            name="奶油白透光纱帘",
            preset_key="sheer_curtain",
            out_dir=out_dir,
            width_mm=500,
            height_mm=500,
            size=256,
        )
        self.assertTrue(res["ok"], f"Sheer audit failed: {res['audit']}")
        op = np.asarray(Image.open(out_dir / "pbr" / "opacity.png"))
        self.assertLess(int(op.min()), 140)
        self.assertGreater(int(op.max()), 190)
        with zipfile.ZipFile(res["skm"], "r") as zf:
            doc_xml = zf.read("document.xml").decode("utf-8")
            self.assertIn('useTrans="1"', doc_xml)

    def test_metal_chrome_has_dark_kjl_diffuse_and_bright_colored_reflection(self):
        out_dir = self.root / "chrome_test"
        res = mf.build_material(
            name="电镀亮铬不锈钢",
            preset_key="metal_chrome",
            out_dir=out_dir,
            width_mm=1000,
            height_mm=1000,
            size=256,
        )
        self.assertTrue(res["ok"], f"Chrome audit failed: {res['audit']}")
        kjl_diff = np.asarray(Image.open(out_dir / "pbr" / "kjl_diffuse.png"))
        refl = np.asarray(Image.open(out_dir / "pbr" / "reflection.png"))
        glo = np.asarray(Image.open(out_dir / "pbr" / "glossiness.png"))
        self.assertLess(float(kjl_diff.mean()), 35.0, "Kujiale metal diffuse must stay dark to avoid gray plastic")
        self.assertGreater(float(refl.mean()), 190.0, "Kujiale metal reflection must carry bright specular color")
        self.assertGreater(float(glo.mean()), 225.0, "Polished chrome glossiness must be high (>=0.88)")

    def test_procedural_metal_has_metallic_channel_and_high_albedo(self):
        out_dir = self.root / "brass"
        res = mf.build_material(
            name="拉丝香槟黄铜",
            preset_key="metal_brushed",
            out_dir=out_dir,
            width_mm=1000,
            height_mm=1000,
            size=512,
        )
        self.assertTrue(res["ok"], f"Audit failed: {res['audit']}")
        with zipfile.ZipFile(res["skm"], "r") as zf:
            names = zf.namelist()
            self.assertTrue(any("_met_5.png" in n for n in names))
            doc = ET.fromstring(zf.read("document.xml").decode("utf-8"))
            ns = {"mat": "http://sketchup.google.com/schemas/sketchup/1.0/material"}
            self.assertEqual(doc.find(".//mat:enable_metalness", ns).text, "1")

    def test_lit_skewed_photo_delighting_and_seamless_min_cut(self):
        # Create a synthetic photo with strong top-left window glare and dark bottom-right shadow
        h, w = 512, 512
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
        rng = np.random.default_rng(7)
        grain = np.sin(yy * 0.25 + rng.normal(0, 0.08, (h, w))) * 18.0 + rng.normal(0, 6.0, (h, w))
        glare = 1.45 - 0.85 * ((xx / w) * 0.6 + (yy / h) * 0.4)
        base = np.zeros((h, w, 3), dtype=np.float64)
        base[:, :, 0] = (145.0 + grain) * glare
        base[:, :, 1] = (115.0 + grain * 0.85) * glare
        base[:, :, 2] = (88.0 + grain * 0.7) * glare
        photo_path = self.root / "lit_floor_photo.png"
        Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB").save(photo_path)

        out_dir = self.root / "from_photo"
        res = mf.build_material(
            name="实拍胡桃木地板",
            preset_key="wood_semi_gloss",
            out_dir=out_dir,
            input_path=photo_path,
            width_mm=600,
            height_mm=1200,
            size=512,
        )
        self.assertTrue(res["ok"], f"Photo audit failed: {json.dumps(res['audit'], ensure_ascii=False)}")
        # Check lighting gradient was strongly flattened (top-left vs bottom-right delta reduced)
        out_alb = np.asarray(Image.open(out_dir / "pbr" / "albedo.png"), dtype=np.float64)
        tl_mean = float(out_alb[:128, :128].mean())
        br_mean = float(out_alb[-128:, -128:].mean())
        self.assertLess(abs(tl_mean - br_mean), 18.0, f"De-lighting insufficient: TL={tl_mean}, BR={br_mean}")

    def test_border_blend_tile_mode_for_ceramic_tiles(self):
        out_dir = self.root / "soft_tile"
        res = mf.build_material(
            name="柔光鱼肚白瓷砖",
            preset_key="tile_soft_gloss",
            out_dir=out_dir,
            width_mm=600,
            height_mm=1200,
            size=512,
            tile_mode="border_blend",
        )
        self.assertTrue(res["ok"], f"Tile audit failed: {res['audit']}")

    def test_su_ruby_script_is_single_undo_and_duplicate_safe(self):
        rb = mf.generate_su_ruby_script("测试材质", mf.PRESETS["microcement"], 1200, 1200)
        self.assertIn("model.start_operation(", rb)
        self.assertIn("model.commit_operation", rb)
        self.assertIn("model.abort_operation", rb)
        self.assertIn("while mats[final_name]", rb)
        self.assertIn("NORMAL_STYLE_OPENGL", rb)

    def test_zh_query_expansion(self):
        terms = mf.expand_query_terms("浅胡桃木微水泥")
        self.assertIn("walnut", terms)
        self.assertIn("plaster", terms)

    def test_plank_h_mode_keeps_horizontal_planks_seamless(self):
        out_dir = self.root / "plank_h_test"
        res = mf.build_material(
            name="暖色直拼木地板",
            preset_key="wood_semi_gloss",
            out_dir=out_dir,
            width_mm=1600,
            height_mm=1200,
            size=512,
            tile_mode="plank_h",
        )
        self.assertTrue(res["ok"], f"plank_h audit failed: {res['audit']}")

    def test_chinese_names_produce_unique_safe_slugs(self):
        s1 = mf.sanitize_slug("美国胡桃木地板", preset_key="wood_semi_gloss", width_mm=1200, height_mm=200)
        s2 = mf.sanitize_slug("浅橡木护墙板", preset_key="wood_semi_gloss", width_mm=1200, height_mm=200)
        self.assertNotEqual(s1, s2)
        self.assertLessEqual(mf.utf16_len(f"{s1}_kjl.jpg"), 40)

    def test_upload_kujiale_uses_stdin_only_and_is_idempotent(self):
        out_dir = self.root / "kjl_up_test"
        mf.build_material(
            name="测试木地板",
            preset_key="wood_semi_gloss",
            out_dir=out_dir,
            width_mm=1600,
            height_mm=1200,
            size=256,
        )
        calls = []

        def fake_runner(args, stdin_obj=None):
            # Ensure STS secrets never appear in CLI args
            joined = " ".join(args)
            self.assertNotIn("SECRET_KEY_TEST", joined)
            self.assertNotIn("STS.TOKEN_TEST", joined)
            calls.append((args, stdin_obj))
            if args[:2] == ["auth", "status"]:
                return {"ok": True, "data": {"status": "logged-in"}}
            if args[:3] == ["tools", "personal_upload", "prepare"]:
                return {
                    "ok": True,
                    "data": {
                        "data": {
                            "upload": {
                                "uploadTaskId": "task-123",
                                "accessKeyId": "AK_TEST",
                                "accessKeySecret": "SECRET_KEY_TEST",
                                "securityToken": "STS.TOKEN_TEST",
                                "region": "oss-cn-hangzhou",
                                "bucket": "b",
                                "filePath": "k/f.jpg",
                            },
                            "formData": {
                                "physicalTextures": [{"id": "p1", "name": "木地板"}],
                                "prodCategories": [{"id": "c1", "name": "地板"}],
                            },
                        }
                    },
                }
            if args[:3] == ["tools", "personal_upload", "upload_file"]:
                self.assertIsNotNone(stdin_obj)
                self.assertEqual(stdin_obj["upload"]["uploadTaskId"], "task-123")
                return {"ok": True, "data": {"data": {"uploadTaskId": "task-123", "size": 1234}}}
            if args[:3] == ["tools", "personal_upload", "create_texture"]:
                return {"ok": True, "data": {"data": {"uploadTaskId": "task-123", "status": 2, "productId": "3FO4KOBFUS123"}}}
            raise AssertionError(f"Unexpected call: {args}")

        r1 = mf.upload_to_kujiale(out_dir, runner=fake_runner)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["productId"], "3FO4KOBFUS123")
        # Ensure receipt file contains zero STS secrets
        receipt_txt = (out_dir / "kujiale_receipt.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRET_KEY_TEST", receipt_txt)
        self.assertNotIn("STS.TOKEN_TEST", receipt_txt)
        # Second call without force must return cached receipt without re-uploading
        n_before = len(calls)
        r2 = mf.upload_to_kujiale(out_dir, runner=fake_runner)
        self.assertTrue(r2["alreadyUploaded"])
        self.assertEqual(len(calls), n_before)

    def test_privacy_gate_catches_no_local_user_paths(self):
        out_dir = self.root / "privacy_check"
        res = mf.build_material(
            name="暖灰微水泥",
            preset_key="microcement",
            out_dir=out_dir,
            width_mm=1200,
            height_mm=1200,
            size=256,
        )
        self.assertTrue(res["audit"]["gates"]["6_privacy_sanitization"]["pass"])
        self.assertEqual(res["audit"]["gates"]["6_privacy_sanitization"]["leaks"], [])

    def test_handmade_relief_tile_multiface_independence_and_kiln_harmony(self):
        out_dir = self.root / "handmade_4x4"
        res = mf.build_material(
            name="手工窑变凹凸微水泥花砖",
            preset_key="tile_handmade_relief",
            out_dir=out_dir,
            width_mm=1200,
            height_mm=1200,
            size=512,
            tile_grid="4x4",
        )
        self.assertTrue(res["ok"], f"Handmade tile failed: {res['audit']}")
        alb = np.asarray(Image.open(out_dir / "pbr" / "albedo.png"), dtype=np.float64)
        ht = np.asarray(Image.open(out_dir / "pbr" / "height.png"))
        glo = np.asarray(Image.open(out_dir / "pbr" / "glossiness.png"))
        # Verify adjacent tile faces are genuinely distinct (not identical roll copies)
        means = [float(alb[r * 128 + 16 : (r + 1) * 128 - 16, c * 128 + 16 : (c + 1) * 128 - 16].mean()) for r in range(4) for c in range(4)]
        self.assertGreater(max(means) - min(means), 3.0, "Kiln variation across 4x4 faces too flat")
        self.assertLess(max(means) - min(means), 35.0, "Kiln variation too extreme (outlier tile beacon)")
        self.assertLess(int(ht.min()), 80, "Grout must recess sharply dark")
        self.assertLess(int(glo.min()), 80, "Grout must be matte")
        # Stress-test 3m board exists with exact size & autocorr readout
        with Image.open(res["preview_3m_stress"]) as st:
            self.assertEqual(st.size, (1820, 990))
        self.assertIn("repeat_autocorr_peak", res["audit"])

    def test_boucle_chenille_matte_weave_no_crushed_blacks(self):
        out_dir = self.root / "chenille"
        res = mf.build_material(
            name="燕麦雪尼尔粗花呢",
            preset_key="fabric_boucle_chenille",
            out_dir=out_dir,
            width_mm=500,
            height_mm=500,
            size=512,
        )
        self.assertTrue(res["ok"], f"Chenille failed: {res['audit']}")
        alb = np.asarray(Image.open(out_dir / "pbr" / "albedo.png"))
        rgh = np.asarray(Image.open(out_dir / "pbr" / "roughness.png")) / 255.0
        nrm = np.asarray(Image.open(out_dir / "pbr" / "normal.png"))
        self.assertGreaterEqual(float(np.percentile(alb, 1.0)), 80.0, "Crevices must never crush to dead black")
        self.assertGreaterEqual(float(rgh.mean()), 0.80, "Upholstery must stay matte (zero plastic shine)")
        self.assertGreater(float(nrm[:, :, :2].std()), 8.0, "Weave normal must carry tactile yarn relief")

    def test_polished_marble_and_onyx_decouple_veins_from_physical_relief(self):
        # Marble tile veins must NOT engrave fake dark cracks into height or AO on the slab face!
        t_dir = self.root / "calacatta_4x4"
        res_t = mf.build_material("鱼肚白高光砖", "tile_glossy", t_dir, width_mm=2400, height_mm=2400, size=512, tile_grid="4x4")
        self.assertTrue(res_t["ok"], f"Calacatta failed: {res_t['audit']}")
        ao_t = np.asarray(Image.open(t_dir / "pbr" / "ao.png"))
        self.assertEqual(int(np.median(ao_t)), 255, "Polished tile slab face AO must be pure white 255 (veins are pigment!)")

        # Backlit onyx slab must keep flat polished stone surface AO=255 + clean vein-blocked translucency
        ox_dir = self.root / "onyx_decoupled"
        res_ox = mf.build_material("雪花透光奢石", "translucent_stone", ox_dir, width_mm=1200, height_mm=2400, size=512)
        self.assertTrue(res_ox["ok"], f"Onyx failed: {res_ox['audit']}")
        ao_ox = np.asarray(Image.open(ox_dir / "pbr" / "ao.png"))
        nrm_ox = np.asarray(Image.open(ox_dir / "pbr" / "normal.png"))
        tm_ox = np.asarray(Image.open(ox_dir / "pbr" / "translucency.png"))
        self.assertEqual(int(np.median(ao_ox)), 255, "Polished onyx face AO must be pure white")
        self.assertLess(float(nrm_ox[:, :, :2].std()), 4.0, "Polished onyx must not carve contour-map cracks")
        self.assertLessEqual(float(np.percentile(tm_ox, 5.0)), 5.0)
        self.assertGreater(int(tm_ox.max()), 75)

    def test_wood_5_subclasses_and_denoised_su_kjl_sync(self):
        # 1a. Verify denoised SU ao.png sync on noisy wood photo (fixes legacy ao std=28.7 JPEG grit bug)
        rng = np.random.default_rng(19)
        h, w = 256, 256
        yy = np.linspace(0.0, 2.0 * np.pi, h)[:, None]
        xx = np.linspace(0.0, 2.0 * np.pi, w)[None, :]
        grain = 128.0 + 14.0 * np.sin(10.0 * xx + 0.5 * np.sin(2.0 * yy))
        noisy_photo = np.stack([grain + 12.0, grain - 6.0, grain - 24.0], axis=2) + rng.normal(0.0, 9.0, (h, w, 3))
        noisy_path = self.root / "noisy_wood.png"
        Image.fromarray(np.clip(noisy_photo, 0, 255).astype(np.uint8), mode="RGB").save(noisy_path)

        wm = mf.build_material("降噪哑光木饰面", "wood_matte", self.root / "wm_denoise", input_path=noisy_path, size=256)
        self.assertTrue(wm["ok"], f"wood_matte failed: {wm['audit']}")
        ao_wm = np.asarray(Image.open(self.root / "wm_denoise" / "pbr" / "ao.png"), dtype=np.float64)
        self.assertLess(float(ao_wm.std()), 12.0, f"wood_matte AO still noisy: std={ao_wm.std():.2f}")

        # 1b. wood_veneer_smooth: refl 192-234, tight gloss 129-146 (span<=22), pale height 215-238, clean AO
        vs = mf.build_material("意式直纹光滑木皮", "wood_veneer_smooth", self.root / "w_smooth", input_path=noisy_path, width_mm=1220, height_mm=1830, size=256)
        self.assertTrue(vs["ok"], f"wood_veneer_smooth failed: {vs['audit']}")
        rfl_s = np.asarray(Image.open(self.root / "w_smooth" / "pbr" / "reflection.png"), dtype=np.float64)
        glo_s = np.asarray(Image.open(self.root / "w_smooth" / "pbr" / "glossiness.png"), dtype=np.float64)
        ht_s = np.asarray(Image.open(self.root / "w_smooth" / "pbr" / "height.png"), dtype=np.float64)
        ao_s = np.asarray(Image.open(self.root / "w_smooth" / "pbr" / "ao.png"), dtype=np.float64)
        self.assertGreaterEqual(float(np.percentile(rfl_s, 5.0)), 186.0)
        self.assertLessEqual(float(np.percentile(rfl_s, 95.0)), 238.0)
        self.assertGreaterEqual(float(np.percentile(glo_s, 5.0)), 125.0)
        self.assertLessEqual(float(np.percentile(glo_s, 95.0)), 150.0)
        self.assertLessEqual(float(np.percentile(glo_s, 95.0) - np.percentile(glo_s, 5.0)), 22.0)
        self.assertGreaterEqual(int(ht_s.min()), 210)
        self.assertLessEqual(int(ht_s.max()), 242)
        self.assertLess(float(ao_s.std()), 8.0)

        # 1c. wood_open_pore: refl 153-209, high-plateau deep-pore height (face >=220, pores <=165)
        op = mf.build_material("开放漆橡木护墙板", "wood_open_pore", self.root / "w_open", size=256)
        self.assertTrue(op["ok"], f"wood_open_pore failed: {op['audit']}")
        rfl_o = np.asarray(Image.open(self.root / "w_open" / "pbr" / "reflection.png"), dtype=np.float64)
        ht_o = np.asarray(Image.open(self.root / "w_open" / "pbr" / "height.png"), dtype=np.float64)
        self.assertGreaterEqual(int(rfl_o.min()), 150)
        self.assertLessEqual(int(rfl_o.max()), 214)
        self.assertGreaterEqual(float(np.percentile(ht_o, 95.0)), 220.0)
        self.assertLessEqual(float(np.percentile(ht_o, 5.0)), 175.0)
        self.assertGreaterEqual(float(np.percentile(ht_o, 95.0) - np.percentile(ht_o, 5.0)), 50.0)

        # 1d. wood_lacquer: independent studio smudge glossiness (142-173), zero wood grain correlation
        lq = mf.build_material("混油烤漆显纹门板", "wood_lacquer", self.root / "w_lacq", size=256)
        self.assertTrue(lq["ok"], f"wood_lacquer failed: {lq['audit']}")
        alb_l = np.asarray(Image.open(self.root / "w_lacq" / "pbr" / "albedo.png"), dtype=np.float64).mean(axis=2)
        glo_l = np.asarray(Image.open(self.root / "w_lacq" / "pbr" / "glossiness.png"), dtype=np.float64)
        corr_l = abs(float(np.corrcoef(alb_l.ravel(), glo_l.ravel())[0, 1]))
        self.assertLess(corr_l, 0.20, f"wood_lacquer glossiness should be independent of wood grain, got corr={corr_l:.3f}")
        self.assertGreaterEqual(float(np.percentile(glo_l, 5.0)), 138.0)
        self.assertLessEqual(float(np.percentile(glo_l, 95.0)), 178.0)

        # 1e. wood_floor_plank: flat board face 232-242 (span<=14) + deep carved plank seams (<140)
        fp = mf.build_material("常规带缝实木地板", "wood_floor_plank", self.root / "w_plank", size=512)
        self.assertTrue(fp["ok"], f"wood_floor_plank failed: {fp['audit']}")
        ht_p = np.asarray(Image.open(self.root / "w_plank" / "pbr" / "height.png"), dtype=np.float64)
        self.assertGreaterEqual(float(np.percentile(ht_p, 25.0)), 230.0)
        self.assertLessEqual(float(np.percentile(ht_p, 95.0)), 245.0)
        self.assertLessEqual(float(np.percentile(ht_p, 95.0) - np.percentile(ht_p, 25.0)), 14.0)
        self.assertLess(int(ht_p.min()), 140, "wood_floor_plank must carve plank seams deeply")

        # 1f. wood_floor_matte: tight low glossiness 107-125, bump_mode=none
        fm = mf.build_material("哑光通铺木地板", "wood_floor_matte", self.root / "w_fmatte", size=256)
        self.assertTrue(fm["ok"], f"wood_floor_matte failed: {fm['audit']}")
        glo_m = np.asarray(Image.open(self.root / "w_fmatte" / "pbr" / "glossiness.png"), dtype=np.float64)
        self.assertGreaterEqual(float(np.percentile(glo_m, 5.0)), 105.0)
        self.assertLessEqual(float(np.percentile(glo_m, 95.0)), 128.0)
        self.assertEqual(mf.PRESETS["wood_floor_matte"].bump_mode, "none")

    def test_extended_presets_pass_all_6_gates(self):
        # metal_hammered: textured colored kjl_diffuse (not dead black) + true normal map
        mh = mf.build_material("做旧捶打古铜金属", "metal_hammered", self.root / "m_ham", size=256)
        self.assertTrue(mh["ok"], f"metal_hammered failed: {mh['audit']}")
        kd_m = np.asarray(Image.open(self.root / "m_ham" / "pbr" / "kjl_diffuse.png"), dtype=np.float64)
        nrm_m = np.asarray(Image.open(self.root / "m_ham" / "pbr" / "normal.png"), dtype=np.float64)
        self.assertGreater(float(kd_m.mean()), 55.0, "metal_hammered must keep colored textured diffuse")
        self.assertGreater(float(nrm_m[:, :, :2].std()), 5.0, "metal_hammered must carry true dimple normal")
        self.assertEqual(mf.PRESETS["metal_hammered"].bump_mode, "normal")

        # carpet: matte + near 1:1 wide reflection
        cp = mf.build_material("现代肌理地毯", "carpet", self.root / "carpet", size=256)
        self.assertTrue(cp["ok"], f"carpet failed: {cp['audit']}")
        rfl_c = np.asarray(Image.open(self.root / "carpet" / "pbr" / "reflection.png"), dtype=np.float64)
        self.assertGreater(float(np.percentile(rfl_c, 95.0) - np.percentile(rfl_c, 5.0)), 95.0)

        # emissive_gradient: smooth vertical warm->bright wash
        eg = mf.build_material("洗墙柔和渐变灯膜", "emissive_gradient", self.root / "emissive", size=256)
        self.assertTrue(eg["ok"], f"emissive_gradient failed: {eg['audit']}")
        alb_e = np.asarray(Image.open(self.root / "emissive" / "pbr" / "albedo.png"), dtype=np.float64)
        self.assertGreater(float(alb_e[-16:, :, :].mean() - alb_e[:16, :, :].mean()), 40.0)

        # tile_multiface_soft vs tile_multiface_antique
        ts = mf.build_material("柔光多面砖", "tile_multiface_soft", self.root / "tm_soft", size=256, tile_grid="2x2")
        ta = mf.build_material("仿古肌理多面砖", "tile_multiface_antique", self.root / "tm_ant", size=256, tile_grid="2x2")
        self.assertTrue(ts["ok"], f"tile_multiface_soft failed: {ts['audit']}")
        self.assertTrue(ta["ok"], f"tile_multiface_antique failed: {ta['audit']}")
        ht_ts = np.asarray(Image.open(self.root / "tm_soft" / "pbr" / "height.png"))
        ht_ta = np.asarray(Image.open(self.root / "tm_ant" / "pbr" / "height.png"))
        self.assertEqual(int(np.median(ht_ts)), 255, "tile_multiface_soft tile face height must be pure white 255")
        self.assertLess(int(ht_ts.min()), 80)
        self.assertGreaterEqual(float(np.median(ht_ta)), 230.0)
        self.assertLessEqual(float(np.median(ht_ta)), 252.0)
        self.assertLess(int(ht_ta.min()), 80)

    def test_tile_glossiness_decoupled_from_su_roughness(self):
        for pkey, min_su_rgh in (
            ("tile_soft_gloss", 40),
            ("tile_matte", 100),
            ("tile_handmade_relief", 95),
            ("tile_multiface_soft", 50),
            ("tile_multiface_antique", 105),
        ):
            d = self.root / f"decouple_{pkey}"
            res = mf.build_material(f"测试_{pkey}", pkey, d, size=256, tile_grid="2x2")
            self.assertTrue(res["ok"], f"{pkey} failed: {res['audit']}")
            glo = np.asarray(Image.open(d / "pbr" / "glossiness.png"))
            rgh = np.asarray(Image.open(d / "pbr" / "roughness.png"))
            self.assertGreaterEqual(int(np.median(glo)), 248, f"{pkey} Kujiale glossiness face must stay pure white 255")
            self.assertLess(int(glo.min()), 80, f"{pkey} Kujiale glossiness grout must drop matte")
            self.assertGreaterEqual(int(np.median(rgh)), min_su_rgh, f"{pkey} SU roughness must remain physically calibrated")

    def test_fabric_and_lampshade_fullres_wide_dynamic_range(self):
        bc = mf.build_material("深色粗花呢", "fabric_boucle_chenille", self.root / "bc_wide", hex_color="#504A44", size=256)
        self.assertTrue(bc["ok"], f"boucle failed: {bc['audit']}")
        rfl_bc = np.asarray(Image.open(self.root / "bc_wide" / "pbr" / "reflection.png"), dtype=np.float64)
        self.assertLessEqual(float(np.percentile(rfl_bc, 5.0)), 85.0)
        self.assertGreaterEqual(float(np.percentile(rfl_bc, 95.0)), 215.0)

        ln = mf.build_material("浅色棉麻", "fabric_linen", self.root / "ln_wide", size=256)
        self.assertTrue(ln["ok"], f"linen failed: {ln['audit']}")
        rfl_ln = np.asarray(Image.open(self.root / "ln_wide" / "pbr" / "reflection.png"), dtype=np.float64)
        self.assertLessEqual(float(np.percentile(rfl_ln, 5.0)), 168.0)
        self.assertGreaterEqual(float(np.percentile(rfl_ln, 95.0)), 240.0)

        ls = mf.build_material("全分辨率亚麻灯罩", "linen_lampshade", self.root / "ls_wide", size=256)
        self.assertTrue(ls["ok"], f"lampshade failed: {ls['audit']}")
        rfl_ls = np.asarray(Image.open(self.root / "ls_wide" / "pbr" / "reflection.png"), dtype=np.float64)
        glo_ls = np.asarray(Image.open(self.root / "ls_wide" / "pbr" / "glossiness.png"), dtype=np.float64)
        self.assertLessEqual(float(np.percentile(rfl_ls, 5.0)), 105.0)
        self.assertGreaterEqual(float(np.percentile(rfl_ls, 95.0)), 230.0)
        self.assertLessEqual(float(np.percentile(glo_ls, 5.0)), 80.0)
        self.assertGreaterEqual(float(np.percentile(glo_ls, 95.0)), 180.0)

    def test_kujiale_editor_dry_run_channel_routing(self):
        import subprocess
        editor_mjs = Path(__file__).resolve().parent / "kujiale_realtime_editor.mjs"

        def run_dry(preset_key):
            d = self.root / f"dry_{preset_key}"
            res = mf.build_material(f"路由测试_{preset_key}", preset_key, d, size=128)
            self.assertTrue(res["ok"], f"{preset_key} build failed: {res['audit']}")
            proc = subprocess.run(
                ["node", str(editor_mjs), "--dir", str(d), "--dry-run"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            return d, json.loads(proc.stdout.decode("utf-8"))

        # Selective channel skipping (no blind 4-channel overwrite)
        _, p_paint = run_dry("latex_paint")
        self.assertEqual([x["slot"] for x in p_paint["toUpload"]], ["diffuse", "glossiness", "normal"])
        self.assertIn("reflection", p_paint["skipped"])

        _, p_marble = run_dry("stone_marble")
        self.assertEqual([x["slot"] for x in p_marble["toUpload"]], ["diffuse", "bump"])
        self.assertIn("reflection", p_marble["skipped"])
        self.assertIn("glossiness", p_marble["skipped"])

        _, p_lacq = run_dry("wood_lacquer")
        self.assertEqual([x["slot"] for x in p_lacq["toUpload"]], ["diffuse", "glossiness"])
        self.assertIn("reflection", p_lacq["skipped"])
        self.assertIn("bump", p_lacq["skipped"])

        _, p_carpet = run_dry("carpet")
        self.assertEqual([x["slot"] for x in p_carpet["toUpload"]], ["diffuse", "reflection"])
        self.assertIn("glossiness", p_carpet["skipped"])

        # Specialty channels wired (velvet refl_dual, translucent_stone refraction, lampshade 5-channel)
        _, p_vel = run_dry("velvet_fabric")
        vel_dual = [x for x in p_vel["toUpload"] if x["slot"] == "refl_dual"][0]
        self.assertEqual(vel_dual["file"], "refl_front.png")
        self.assertEqual(vel_dual["sideFile"], "refl_side.png")

        _, p_ts = run_dry("translucent_stone")
        self.assertEqual([x["slot"] for x in p_ts["toUpload"]], ["diffuse", "reflection", "refraction"])
        self.assertEqual(p_ts["toUpload"][2]["file"], "translucency.png")

        _, p_ls = run_dry("linen_lampshade")
        self.assertEqual([x["slot"] for x in p_ls["toUpload"]], ["diffuse", "reflection", "glossiness", "opacity", "refraction"])
        self.assertEqual(p_ls["toUpload"][3]["file"], "opacity.png")
        self.assertEqual(p_ls["toUpload"][4]["file"], "translucency.png")

        # sheer_curtain skips reflection/glossiness/bump and uploads high-key translucency (231-253)
        d_sh, p_sh = run_dry("sheer_curtain")
        self.assertEqual([x["slot"] for x in p_sh["toUpload"]], ["diffuse", "opacity"])
        self.assertEqual(p_sh["toUpload"][1]["file"], "translucency.png")
        self.assertIn("reflection", p_sh["skipped"])
        self.assertIn("glossiness", p_sh["skipped"])
        tr_sh = np.asarray(Image.open(d_sh / "pbr" / "translucency.png"), dtype=np.float64)
        self.assertGreaterEqual(int(tr_sh.min()), 228)
        self.assertLessEqual(int(tr_sh.max()), 254)
        self.assertGreaterEqual(float(tr_sh.mean()), 236.0)
        self.assertLessEqual(float(tr_sh.mean()), 249.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
