#!/usr/bin/env python3
"""Zero-friction interactive PBR material wizard for Interior PBR Material Skill.

Supports:
1. Drag-and-drop / image input (from Doubao, Jimeng, ChatGPT, Midjourney, or phone photos)
   -> automatically generates seamless Albedo, Height/Bump, Normal, Roughness, Glossiness,
      Reflection, AO, Metallic, SketchUp 2025 .skm, and 3m×3m stress preview.
2. Offline procedural mode (no image required!)
   -> generates realistic bumped PBR materials purely from category + color + mm size.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import material_forge as mf  # noqa: E402

COLOR_SHORTCUTS: Dict[str, str] = {
    "奶白": "#E5DFD5",
    "米白": "#E0D7C8",
    "暖白": "#DDD6CA",
    "暖灰": "#B8B2A8",
    "浅灰": "#C8C6C2",
    "高级灰": "#8E8D8A",
    "深灰": "#5B5C5E",
    "深炭灰": "#44464A",
    "燕麦色": "#C9BFB1",
    "奶茶色": "#C6B099",
    "原木色": "#B8946B",
    "橡木色": "#A9855D",
    "浅橡木": "#C4A682",
    "意式暖咖": "#7D624C",
    "胡桃木": "#5E4636",
    "深胡桃": "#4A382B",
    "烟熏黑橡": "#3E3733",
    "焦糖棕": "#8C5A3C",
    "复古砖红": "#9B5644",
    "雾霾蓝": "#7C8F9C",
    "鼠尾草绿": "#8D9B87",
    "香槟金": "#D6C4A5",
    "拉丝银": "#D4D6D9",
    "拉丝黑钢": "#B8BAC0",
    "做旧古铜": "#7A5D46",
    "鱼肚白": "#E2DFD9",
}

PRESET_GROUPS: List[Tuple[str, List[str]]] = [
    (
        "木饰面与木地板",
        ["wood_open_pore", "wood_veneer_smooth", "wood_lacquer", "wood_floor_plank", "wood_floor_matte", "wood_matte", "wood_semi_gloss"],
    ),
    (
        "墙面涂料与微水泥",
        ["microcement", "latex_paint"],
    ),
    (
        "瓷砖与手工凹凸砖",
        ["tile_handmade_relief", "tile_multiface_soft", "tile_multiface_antique", "tile_soft_gloss", "tile_glossy", "tile_matte"],
    ),
    (
        "大理石、岩板与奢石",
        ["stone_marble", "sintered_stone", "translucent_stone"],
    ),
    (
        "布艺、粗花呢、丝绒、真皮与地毯",
        ["fabric_boucle_chenille", "fabric_linen", "velvet_fabric", "leather_matte", "carpet"],
    ),
    (
        "金属、玻璃、纱帘与灯罩",
        ["metal_brushed", "metal_chrome", "metal_hammered", "glass_clear", "glass_frosted", "sheer_curtain", "linen_lampshade", "emissive_gradient"],
    ),
]


def ordered_presets() -> List[mf.MaterialPreset]:
    seen = set()
    result: List[mf.MaterialPreset] = []
    for _, keys in PRESET_GROUPS:
        for k in keys:
            if k in mf.PRESETS and k not in seen:
                result.append(mf.PRESETS[k])
                seen.add(k)
    for k, p in mf.PRESETS.items():
        if k not in seen:
            result.append(p)
            seen.add(k)
    return result


def resolve_color(raw: str) -> Optional[str]:
    val = raw.strip()
    if not val:
        return None
    if val in COLOR_SHORTCUTS:
        return COLOR_SHORTCUTS[val]
    if re.fullmatch(r"#?[0-9A-Fa-f]{6}", val):
        return val if val.startswith("#") else f"#{val}"
    for name, hex_code in COLOR_SHORTCUTS.items():
        if val in name or name in val:
            return hex_code
    raise ValueError(f"无法识别颜色 '{val}'。请直接输入如 暖灰/胡桃木/奶白/香槟金 或 6 位十六进制色号如 #C9BFB1。")


def resolve_preset_choice(raw: str, items: List[mf.MaterialPreset]) -> mf.MaterialPreset:
    token = raw.strip()
    if not token:
        return mf.PRESETS["microcement"]
    if token.isdigit():
        idx = int(token)
        if 1 <= idx <= len(items):
            return items[idx - 1]
        raise ValueError(f"编号超出范围（请输入 1-{len(items)}）。")
    if token in mf.PRESETS:
        return mf.PRESETS[token]
    low = token.lower()
    matches = [p for p in items if low in p.key.lower() or token in p.label_zh]
    if matches:
        return matches[0]
    raise ValueError(f"未找到匹配的材质品类 '{token}'。")


def recommended_tile_mode(preset_key: str) -> str:
    if preset_key in ("wood_floor_plank", "wood_floor_matte", "wood_semi_gloss"):
        return "plank_h"
    if preset_key in ("tile_matte", "tile_soft_gloss", "tile_glossy", "tile_handmade_relief", "tile_multiface_soft", "tile_multiface_antique"):
        return "border_blend"
    return "min_cut"


def recommended_delight(preset_key: str) -> Optional[float]:
    if preset_key in ("stone_marble", "sintered_stone", "translucent_stone", "tile_glossy"):
        return 0.20
    # Use material_forge default (0.90) for robust vignette/shadow removal on AI & phone photos
    return None


def print_menu(items: List[mf.MaterialPreset]) -> None:
    key_to_idx = {p.key: i + 1 for i, p in enumerate(items)}
    print("\n================ 30 类室内凹凸 PBR 材质菜单 ================")
    for group_name, keys in PRESET_GROUPS:
        print(f"\n【{group_name}】")
        row: List[str] = []
        for k in keys:
            if k not in key_to_idx:
                continue
            p = mf.PRESETS[k]
            row.append(f"  {key_to_idx[k]:2d}. {p.label_zh} ({p.key})")
            if len(row) == 2:
                print(f"{row[0]:<36}{row[1]}")
                row = []
        if row:
            print(row[0])
    print("============================================================\n")


def run_forge(
    name: str,
    preset: mf.MaterialPreset,
    out_dir: Path,
    input_path: Optional[Path] = None,
    hex_color: Optional[str] = None,
    width_mm: Optional[int] = None,
    height_mm: Optional[int] = None,
    size: int = 1024,
    tile_mode: Optional[str] = None,
    delight: Optional[float] = None,
    tile_grid: Optional[str] = None,
    preserve_grid_faces: bool = False,
) -> Dict[str, object]:
    w = width_mm or preset.default_width_mm
    h = height_mm or preset.default_height_mm
    tmode = tile_mode or (recommended_tile_mode(preset.key) if input_path else "none")
    dl = delight if delight is not None else (recommended_delight(preset.key) if input_path else 0.0)
    grid = tile_grid
    if not input_path and not grid and preset.key in ("tile_handmade_relief", "tile_multiface_soft", "tile_multiface_antique"):
        grid = "4x4"

    return mf.build_material(
        name=name,
        preset_key=preset.key,
        out_dir=out_dir,
        input_path=input_path,
        hex_color=hex_color,
        width_mm=w,
        height_mm=h,
        size=size,
        tile_mode=tmode,
        delight_strength=dl,
        tile_grid=grid,
        preserve_grid_faces=preserve_grid_faces,
    )


def interactive_main(initial_image: Optional[str], out_root: Path) -> int:
    print("============================================================")
    print("  Interior PBR Material Skill · 通用室内凹凸材质一键工坊")
    print("  【开发者直接免费开源 · MIT License · 无阉割不收费】")
    print("  支持：豆包/即梦/ChatGPT/手机拍图直转凹凸 PBR + 离线无图硬做")
    print("============================================================")

    input_path: Optional[Path] = None
    if initial_image:
        cand = Path(initial_image.strip().strip('"').strip("'"))
        if cand.is_file():
            input_path = cand
            print(f"\n[已识别输入底图] {input_path.name}")
        else:
            print(f"\n[提示] 找不到图片：{cand}，将转为重新选择。")

    if input_path is None:
        raw_img = input(
            "\n第 1 步｜请拖入豆包/AI/实拍底图路径（直接按回车 = 无图离线硬做凹凸材质）：\n> "
        ).strip().strip('"').strip("'")
        if raw_img:
            cand = Path(raw_img)
            if not cand.is_file():
                print(f"[错误] 文件不存在：{cand}")
                return 1
            input_path = cand

    items = ordered_presets()
    print_menu(items)

    preset: Optional[mf.MaterialPreset] = None
    while preset is None:
        raw_p = input("第 2 步｜请输入品类编号或关键词（如 1 / 8 / 微水泥 / 手工 / 粗花呢，回车默认微水泥）：\n> ")
        try:
            preset = resolve_preset_choice(raw_p, items)
        except ValueError as exc:
            print(f"[提示] {exc}")

    print(f"已选品类：{preset.label_zh}（默认实寸 {preset.default_width_mm}×{preset.default_height_mm} mm）")

    hex_color: Optional[str] = None
    if input_path is None:
        print("常用色名快捷词：奶白 / 暖灰 / 燕麦色 / 原木色 / 意式暖咖 / 胡桃木 / 焦糖棕 / 香槟金 / 做旧古铜")
        while True:
            raw_c = input("第 3 步｜请输入主色调（中文色名或 #RRGGBB，回车用默认色）：\n> ")
            try:
                hex_color = resolve_color(raw_c)
                break
            except ValueError as exc:
                print(f"[提示] {exc}")
    else:
        print("第 3 步｜已使用输入底图原色（自动双阶段去光照 + 无缝平铺 + 反推全通道凹凸）。")

    default_name = (input_path.stem if input_path else preset.label_zh)
    raw_name = input(f"\n第 4 步｜请输入材质名称（回车默认「{default_name}」）：\n> ").strip()
    mat_name = raw_name or default_name

    raw_size = input(
        f"第 5 步｜请输入真实毫米尺寸 宽x高（回车默认 {preset.default_width_mm}x{preset.default_height_mm}）：\n> "
    ).strip()
    width_mm, height_mm = preset.default_width_mm, preset.default_height_mm
    if raw_size:
        m = re.match(r"^\s*(\d+)\s*[xX×*,\s]\s*(\d+)\s*$", raw_size)
        if m:
            width_mm, height_mm = int(m.group(1)), int(m.group(2))
        else:
            print(f"[提示] 尺寸格式未识别，已使用默认 {width_mm}×{height_mm} mm。")

    raw_res = input("第 6 步｜输出分辨率长边（1024 快 / 2048 高清，回车默认 1024）：\n> ").strip()
    res = 2048 if raw_res == "2048" else 1024

    slug = mf.sanitize_slug(mat_name, preset_key=preset.key, width_mm=width_mm, height_mm=height_mm)
    out_dir = out_root / slug
    print(f"\n正在生成全套凹凸 PBR + SketchUp .skm + 3m×3m 压测图，请稍候...\n目标目录：{out_dir}\n")

    result = run_forge(
        name=mat_name,
        preset=preset,
        out_dir=out_dir,
        input_path=input_path,
        hex_color=hex_color,
        width_mm=width_mm,
        height_mm=height_mm,
        size=res,
    )

    all_pass = bool(result.get("audit", {}).get("all_pass"))
    print("============================================================")
    print(f"完成！6 项物理硬门禁：{'全部通过 (PASS)' if all_pass else '存在提示，请查看 audit_report.json'}")
    print(f"输出目录：{out_dir}")
    print(f"  - 全套 PBR 凹凸/法线贴图：{out_dir / 'pbr'}")
    print(f"  - SketchUp 2025 原生材质：{result.get('skm')}")
    print(f"  - 3m×3m 实寸压测+光照球 ：{out_dir / 'preview_3m_stress.png'}")
    print(f"  - 多软件挂载参数卡      ：{out_dir / 'material_card.md'}")
    print("============================================================")

    if sys.platform == "win32" and os.environ.get("NO_OPEN_FOLDER") != "1":
        try:
            subprocess.Popen(["explorer", str(out_dir)])
        except Exception:
            pass
    return 0 if all_pass else 2


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="零门槛室内 PBR 凹凸材质一键工坊")
    parser.add_argument("image", nargs="?", default=None, help="可选：拖入的豆包/AI/实拍底图路径")
    parser.add_argument("--out-root", default=str(SCRIPT_DIR.parent / "output"), help="输出根目录")
    parser.add_argument("--non-interactive", action="store_true", help="非交互快速测试模式")
    parser.add_argument("--preset", default="microcement", help="非交互模式品类")
    parser.add_argument("--name", default="测试材质", help="非交互模式名称")
    parser.add_argument("--color", default="", help="非交互模式中文色名或 #HEX")
    parser.add_argument("--width-mm", type=int, default=None)
    parser.add_argument("--height-mm", type=int, default=None)
    parser.add_argument("--size", type=int, default=1024)
    args = parser.parse_args(argv)

    out_root = Path(args.out_root).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    if args.non_interactive:
        items = ordered_presets()
        preset = resolve_preset_choice(args.preset, items)
        hex_color = resolve_color(args.color) if args.color else None
        input_path = Path(args.image).resolve() if args.image else None
        out_dir = out_root / mf.sanitize_slug(
            args.name,
            preset_key=preset.key,
            width_mm=args.width_mm or preset.default_width_mm,
            height_mm=args.height_mm or preset.default_height_mm,
        )
        res = run_forge(
            name=args.name,
            preset=preset,
            out_dir=out_dir,
            input_path=input_path,
            hex_color=hex_color,
            width_mm=args.width_mm,
            height_mm=args.height_mm,
            size=args.size,
        )
        print(f"OK all_pass={res.get('audit', {}).get('all_pass')} out={out_dir}")
        return 0 if res.get("audit", {}).get("all_pass") else 2

    return interactive_main(args.image, out_root)


if __name__ == "__main__":
    raise SystemExit(main())
