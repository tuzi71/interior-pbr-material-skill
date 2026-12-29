#!/usr/bin/env python3
"""
material_forge.py — Dual-target (SketchUp 2025 PBR .skm + Kujiale) interior material forge.

Pure Python 3 + Pillow + NumPy (zero extra dependencies, MIT/BSD clean stack).
Implements:
  - Low-frequency periodic FFT de-lighting & physical PBR albedo calibration
  - Seamless tiling via half-shift + Efros-Freeman minimum error boundary cut (or border blend)
  - Multi-scale periodic PBR channel synthesis (Albedo, Roughness, Normal, Height, AO, Metallic)
  - Authentic SketchUp 2025 native PBR .skm archive packaging + safe Ruby MCP injection script
  - Kujiale personal_upload payload spec (strict 10..5000mm bounds, <=40 UTF-16 filename) + editor card
  - 3x3 tiling & 6-channel visual contact sheet previews
  - Built-in 6-gate quantitative self-audit
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

MM_PER_INCH = 25.4
KUJIALE_MIN_MM = 10
KUJIALE_MAX_MM = 5000
KUJIALE_MAX_FILENAME_UTF16 = 40
USER_AGENT = "material-forge-su-kujiale/1.0 (CC0 PBR client)"

ZH_TO_EN_KEYWORDS: Dict[str, str] = {
    "胡桃木": "walnut wood",
    "橡木": "oak wood",
    "木地板": "wood floor planks",
    "木纹": "wood",
    "木饰面": "wood veneer",
    "微水泥": "plaster concrete",
    "艺术漆": "plaster stucco",
    "水泥": "concrete",
    "乳胶漆": "plaster wall",
    "大理石": "marble",
    "洞石": "travertine stone",
    "石材": "stone",
    "岩板": "slate stone",
    "瓷砖": "tiles ceramic",
    "柔光砖": "marble tiles",
    "哑光砖": "tiles floor",
    "水磨石": "terrazzo",
    "棉麻": "fabric linen",
    "布艺": "fabric cloth",
    "亚麻": "linen fabric",
    "绒布": "velvet fabric",
    "丝绒": "velvet fabric",
    "皮革": "leather",
    "透光石": "onyx marble stone",
    "奢石": "marble luxury stone",
    "灯罩": "linen fabric",
    "玻璃": "glass",
    "黄铜": "brass metal",
    "不锈钢": "brushed metal steel",
    "金属": "metal",
    "拉丝": "brushed metal",
}


@dataclasses.dataclass(frozen=True)
class MaterialPreset:
    key: str
    label_zh: str
    category_en: str
    is_metal: bool
    default_width_mm: int
    default_height_mm: int
    albedo_min_srgb: int
    albedo_max_srgb: int
    roughness_min: float
    roughness_max: float
    reflection_min: float
    reflection_max: float
    normal_scale: float
    ao_strength: float
    ior: Optional[float]
    default_tile_mode: str
    default_hex: str
    kujiale_physical_keywords: Tuple[str, ...]
    kujiale_reflection: str
    kujiale_roughness: str
    kujiale_bump: str
    kujiale_metallic: str
    renderer_notes: str
    bump_mode: str = "bump"  # "normal" (tangent normal: paint/leather/fabric/relief-tile/hammered-metal), "bump" (grayscale height: wood/tile/marble/metal), "none" (velvet/sheer/glass/lacquer/carpet/emissive)
    kujiale_channels: Tuple[str, ...] = ("diffuse", "reflection", "glossiness", "bump")  # Exact Kujiale tabs to upload (skip unmapped tabs to preserve template optics!)


PRESETS: Dict[str, MaterialPreset] = {
    "wood_matte": MaterialPreset(
        key="wood_matte",
        label_zh="哑光/木蜡油木饰面",
        category_en="Wood Matte",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=1200,
        albedo_min_srgb=48,
        albedo_max_srgb=215,
        roughness_min=0.36,
        roughness_max=0.43,
        reflection_min=0.85,
        reflection_max=0.93,
        normal_scale=0.28,
        ao_strength=0.55,
        ior=1.50,
        default_tile_mode="min_cut",
        default_hex="#A98B6E",
        kujiale_physical_keywords=("木纹", "实木", "地板", "木质"),
        kujiale_reflection="0.85 - 0.93（极浅白灰 217-237，极低对比度）",
        kujiale_roughness="0.36 - 0.43（酷家乐光泽度 146-162，均值≈154）",
        kujiale_bump="酷家乐凹凸强度 = 3（极浅白灰 217-237，与反射同浅度零砂纸感）",
        kujiale_metallic="0.00",
        renderer_notes="酷家乐木饰面精髓：反射与凹凸贴图都必须很浅（217-237 极淡白灰、极低对比度），配合凹凸强度 3 与丝滑中灰光泽度（~154）最显高级真实木皮。",
    ),
    "wood_semi_gloss": MaterialPreset(
        key="wood_semi_gloss",
        label_zh="半开放漆/清漆实木（胡桃木/橡木）",
        category_en="Wood Semi-Gloss",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=200,
        albedo_min_srgb=42,
        albedo_max_srgb=210,
        roughness_min=0.26,
        roughness_max=0.33,
        reflection_min=0.91,
        reflection_max=0.97,
        normal_scale=0.24,
        ao_strength=0.50,
        ior=1.52,
        default_tile_mode="min_cut",
        default_hex="#73533C",
        kujiale_physical_keywords=("实木", "木地板", "木纹", "胡桃木"),
        kujiale_reflection="0.91 - 0.97（极浅近白 232-247，极柔和木纹）",
        kujiale_roughness="0.26 - 0.33（酷家乐光泽度 170-188，均值≈179）",
        kujiale_bump="酷家乐凹凸强度 = 3（极浅近白 232-247，与反射同浅度）",
        kujiale_metallic="0.00",
        renderer_notes="半开放漆实木地板核心：高明度反射图 + 紧密柔光光泽度（std<=8）+ 高平台凹凸；菲涅耳设 2.0（最高不超 3.0）。",
    ),
    "microcement": MaterialPreset(
        key="microcement",
        label_zh="微水泥/哑光艺术漆",
        category_en="Microcement",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=1200,
        albedo_min_srgb=60,
        albedo_max_srgb=232,
        roughness_min=0.16,
        roughness_max=0.30,
        reflection_min=0.84,
        reflection_max=0.94,
        normal_scale=0.34,
        ao_strength=0.60,
        ior=1.50,
        default_tile_mode="min_cut",
        default_hex="#CFCAC2",
        kujiale_physical_keywords=("涂料", "水泥", "艺术漆", "墙漆"),
        kujiale_reflection="0.84 - 0.94（灰度图 214-240，配合菲涅耳 1.6）",
        kujiale_roughness="0.16 - 0.30（艺术漆微珠光光泽度 180-214；纯哑光可加 +0.35 bias）",
        kujiale_bump="0.20 - 0.32",
        kujiale_metallic="0.00",
        renderer_notes="大面积墙地严禁低频明暗差，必须大尺寸（>=1200mm）；艺术漆自带柔和批刀微光泽层次。",
    ),
    "latex_paint": MaterialPreset(
        key="latex_paint",
        label_zh="哑光/蛋壳光乳胶漆",
        category_en="Latex Paint",
        is_metal=False,
        default_width_mm=1000,
        default_height_mm=1000,
        albedo_min_srgb=50,
        albedo_max_srgb=238,
        roughness_min=0.33,
        roughness_max=0.43,
        reflection_min=0.72,
        reflection_max=0.84,
        normal_scale=0.14,
        ao_strength=0.30,
        ior=1.48,
        default_tile_mode="min_cut",
        default_hex="#E4E0D8",
        kujiale_physical_keywords=("乳胶漆", "墙漆", "涂料"),
        kujiale_reflection="0.72 - 0.84（柔和灰，菲涅耳 1.4-1.6）",
        kujiale_roughness="0.33 - 0.43（光泽度 147-170，内置极细污垢滚筒层次防死板）",
        kujiale_bump="0.06 - 0.12（微弱滚筒橘皮法线）",
        kujiale_metallic="0.00",
        renderer_notes="白墙 sRGB 绝对不要超过 238；精髓是用轻微滚筒污垢光泽度贴图（147-170，std≈7）+ 细微橘皮法线打破 CG 死板感。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "glossiness", "normal"),
    ),
    "tile_matte": MaterialPreset(
        key="tile_matte",
        label_zh="哑光砖/仿古砖",
        category_en="Matte Tile",
        is_metal=False,
        default_width_mm=600,
        default_height_mm=1200,
        albedo_min_srgb=48,
        albedo_max_srgb=235,
        roughness_min=0.42,
        roughness_max=0.58,
        reflection_min=0.76,
        reflection_max=0.88,
        normal_scale=0.28,
        ao_strength=0.55,
        ior=1.52,
        default_tile_mode="border_blend",
        default_hex="#B9B4AC",
        kujiale_physical_keywords=("瓷砖", "地砖", "哑光砖", "仿古砖"),
        kujiale_reflection="0.76 - 0.88（砖面高亮、砖缝变暗）",
        kujiale_roughness="0.42 - 0.58（光泽度 108-148）",
        kujiale_bump="0.18 - 0.28（砖面高平台 250+，砖缝下凹）",
        kujiale_metallic="0.00",
        renderer_notes="带砖缝的贴图请保持 tile_mode=border_blend 避免切碎留缝；填真实单砖模数（如 600×1200mm）。",
    ),
    "tile_soft_gloss": MaterialPreset(
        key="tile_soft_gloss",
        label_zh="柔光砖/天鹅绒釉面砖",
        category_en="Soft-Gloss Tile",
        is_metal=False,
        default_width_mm=600,
        default_height_mm=1200,
        albedo_min_srgb=55,
        albedo_max_srgb=238,
        roughness_min=0.18,
        roughness_max=0.28,
        reflection_min=0.82,
        reflection_max=0.94,
        normal_scale=0.16,
        ao_strength=0.35,
        ior=1.54,
        default_tile_mode="border_blend",
        default_hex="#DDD9D2",
        kujiale_physical_keywords=("瓷砖", "柔光砖", "地砖", "釉面砖"),
        kujiale_reflection="0.82 - 0.94（灰度 208-240，砖缝压暗）",
        kujiale_roughness="0.18 - 0.28（光泽度 184-210）",
        kujiale_bump="0.06 - 0.12（砖面极微噪波 250-253）",
        kujiale_metallic="0.00",
        renderer_notes="柔光砖精髓是极细微表面噪波（250-253）+ 紧密柔光反射，不刺眼又有窗光倒影；法线强度务必克制。",
    ),
    "tile_glossy": MaterialPreset(
        key="tile_glossy",
        label_zh="亮面抛釉砖/大理石瓷砖",
        category_en="Glossy Tile",
        is_metal=False,
        default_width_mm=750,
        default_height_mm=1500,
        albedo_min_srgb=55,
        albedo_max_srgb=238,
        roughness_min=0.02,
        roughness_max=0.08,
        reflection_min=0.94,
        reflection_max=0.995,
        normal_scale=0.08,
        ao_strength=0.20,
        ior=1.56,
        default_tile_mode="border_blend",
        default_hex="#E2E0DC",
        kujiale_physical_keywords=("瓷砖", "抛釉砖", "亮面砖", "地砖"),
        kujiale_reflection="0.94 - 0.995（高光抛釉砖物理基准：纯白釉面 250-255，仅压暗细砖缝）",
        kujiale_roughness="0.02 - 0.08（砖面光泽度 248-255，砖缝哑光）",
        kujiale_bump="0.03 - 0.06（砖面 250-253 极柔和噪波，砖缝清晰下凹）",
        kujiale_metallic="0.00",
        renderer_notes="亮面砖核心：砖面近全白（250-255）配极细柔和噪波（std≈0.7），只靠砖缝线做下凹和消光，绝不把整面砖做出水波纹。",
    ),
    "stone_marble": MaterialPreset(
        key="stone_marble",
        label_zh="天然大理石/洞石",
        category_en="Natural Marble",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=2400,
        albedo_min_srgb=45,
        albedo_max_srgb=235,
        roughness_min=0.08,
        roughness_max=0.22,
        reflection_min=0.84,
        reflection_max=0.97,
        normal_scale=0.20,
        ao_strength=0.45,
        ior=1.55,
        default_tile_mode="min_cut",
        default_hex="#D9D5CE",
        kujiale_physical_keywords=("石材", "大理石", "天然石"),
        kujiale_reflection="0.84 - 0.97（高明度 215-248，配合菲涅耳 1.6）",
        kujiale_roughness="0.08 - 0.22（光泽度 200-235，带极柔和微噪波）",
        kujiale_bump="0.10 - 0.20（250-253 柔和噪波）",
        kujiale_metallic="0.00",
        renderer_notes="抛光石材用 250-253 极柔和微噪波打破绝对镜面，纹理处略粗糙；菲涅耳保持 1.6（严禁超 3.0 变金属）。",
        kujiale_channels=("diffuse", "bump"),
    ),
    "sintered_stone": MaterialPreset(
        key="sintered_stone",
        label_zh="哑光/自然面岩板与石英石台面",
        category_en="Sintered Stone",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=2400,
        albedo_min_srgb=45,
        albedo_max_srgb=235,
        roughness_min=0.26,
        roughness_max=0.42,
        reflection_min=0.76,
        reflection_max=0.90,
        normal_scale=0.20,
        ao_strength=0.42,
        ior=1.53,
        default_tile_mode="min_cut",
        default_hex="#C8C4BC",
        kujiale_physical_keywords=("石材", "岩板", "台面"),
        kujiale_reflection="0.76 - 0.90（高明度灰度 194-230，菲涅耳 1.6）",
        kujiale_roughness="0.26 - 0.42（光泽度 148-189）",
        kujiale_bump="0.10 - 0.18",
        kujiale_metallic="0.00",
        renderer_notes="台面岩板多为 1200×2400 或 800×2600mm 大板，确保长宽不压缩拉伸。",
    ),
    "fabric_linen": MaterialPreset(
        key="fabric_linen",
        label_zh="棉麻/雪尼尔布艺",
        category_en="Linen Fabric",
        is_metal=False,
        default_width_mm=500,
        default_height_mm=500,
        albedo_min_srgb=45,
        albedo_max_srgb=228,
        roughness_min=0.68,
        roughness_max=0.82,
        reflection_min=0.584,
        reflection_max=0.996,
        normal_scale=0.52,
        ao_strength=0.78,
        ior=1.45,
        default_tile_mode="min_cut",
        default_hex="#BEB7AA",
        kujiale_physical_keywords=("布艺", "布料", "织物", "棉麻"),
        kujiale_reflection="0.58 - 0.996（全分辨率宽跨度去色提对比 149-254，corr=+0.998）",
        kujiale_roughness="面板拉低光泽防塑料（酷家乐跳过自定义光泽图，SU 保留 0.68-0.82）",
        kujiale_bump="0.35 - 0.50（经纬法线 normal.png 效果最佳）",
        kujiale_metallic="0.00",
        renderer_notes="布艺核心是宽动态高对比反射图（149-254）+ 面板低光泽 + 细腻经纬法线（normal.png），不强塞黑灰光泽图。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "reflection", "normal"),
    ),
    "leather_matte": MaterialPreset(
        key="leather_matte",
        label_zh="纳帕皮/磨砂头层皮",
        category_en="Matte Leather",
        is_metal=False,
        default_width_mm=600,
        default_height_mm=600,
        albedo_min_srgb=38,
        albedo_max_srgb=212,
        roughness_min=0.36,
        roughness_max=0.50,
        reflection_min=0.65,
        reflection_max=0.89,
        normal_scale=0.45,
        ao_strength=0.62,
        ior=1.50,
        default_tile_mode="min_cut",
        default_hex="#8A6146",
        kujiale_physical_keywords=("皮革", "皮", "软包"),
        kujiale_reflection="0.65 - 0.89（近 1:1 去色同源 166-225，corr=+0.997）",
        kujiale_roughness="面板调中光泽控油润感（酷家乐跳过光泽图，SU 保留 0.36-0.50）",
        kujiale_bump="0.35 - 0.48（强锐度皮纹法线 normal.png）",
        kujiale_metallic="0.00",
        renderer_notes="皮革毛孔纹路极细，尺寸一般 500-600mm；强锐度皮纹法线（normal.png）+ 166-225 同源反射图最显真皮高级感。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "reflection", "normal"),
    ),
    "metal_brushed": MaterialPreset(
        key="metal_brushed",
        label_zh="拉丝金属（不锈钢/黄铜/香槟金）",
        category_en="Brushed Metal",
        is_metal=True,
        default_width_mm=1000,
        default_height_mm=1000,
        albedo_min_srgb=180,
        albedo_max_srgb=248,
        roughness_min=0.18,
        roughness_max=0.36,
        reflection_min=0.86,
        reflection_max=0.96,
        normal_scale=0.22,
        ao_strength=0.45,
        ior=None,
        default_tile_mode="min_cut",
        default_hex="#D2C19E",
        kujiale_physical_keywords=("金属", "不锈钢", "拉丝", "黄铜"),
        kujiale_reflection="0.85 - 0.95",
        kujiale_roughness="0.20 - 0.32",
        kujiale_bump="0.10 - 0.18",
        kujiale_metallic="0.95 - 1.00",
        renderer_notes="金属底色代表 F0 反射色（必须高亮度 sRGB 180-248），金属度须拉满 0.95-1.0；酷家乐实时制作器用暗底漫反射+亮色反射图+关菲涅耳。",
    ),
    "metal_chrome": MaterialPreset(
        key="metal_chrome",
        label_zh="电镀亮铬/镜面不锈钢",
        category_en="Polished Chrome",
        is_metal=True,
        default_width_mm=1000,
        default_height_mm=1000,
        albedo_min_srgb=195,
        albedo_max_srgb=248,
        roughness_min=0.04,
        roughness_max=0.10,
        reflection_min=0.90,
        reflection_max=0.97,
        normal_scale=0.05,
        ao_strength=0.15,
        ior=None,
        default_tile_mode="min_cut",
        default_hex="#DCE0E4",
        kujiale_physical_keywords=("镜面不锈钢", "不锈钢", "金属", "亮铬"),
        kujiale_reflection="0.90 - 0.97（反射色 #DCE0E4）",
        kujiale_roughness="0.04 - 0.10（光泽度 0.90 - 0.96）",
        kujiale_bump="0.03 - 0.05（酷家乐凹凸比例 0.5）",
        kujiale_metallic="1.00（酷家乐关菲涅耳）",
        renderer_notes="电镀亮铬/镜面不锈钢精髓：极高光泽度(0.90-0.96)、极弱微凹凸、SU2025 金属度=1.0；酷家乐实时制作器选镜面不锈钢模板（关菲涅耳+暗漫反射+亮银反射图）。",
    ),
    "sheer_curtain": MaterialPreset(
        key="sheer_curtain",
        label_zh="奶油棉麻透光纱帘（不透明度通道）",
        category_en="Sheer Curtain",
        is_metal=False,
        default_width_mm=500,
        default_height_mm=500,
        albedo_min_srgb=175,
        albedo_max_srgb=238,
        roughness_min=0.84,
        roughness_max=0.96,
        reflection_min=0.02,
        reflection_max=0.06,
        normal_scale=0.35,
        ao_strength=0.45,
        ior=1.42,
        default_tile_mode="min_cut",
        default_hex="#ECE7DE",
        kujiale_physical_keywords=("纯色纱", "窗纱", "纱帘", "布艺"),
        kujiale_reflection="0.02 - 0.06（极弱，防塑料反光）",
        kujiale_roughness="0.85 - 0.96（光泽度 0.04 - 0.15）",
        kujiale_bump="0.25 - 0.40",
        kujiale_metallic="0.00（菲涅耳调低或关闭）",
        renderer_notes="纱帘光线穿过经纬网孔不发生折射变形；酷家乐端跳过反射与光泽度贴图，透光通道使用高明度细腻纱纹（231-253），严禁挂全黑反射或深洞网孔。",
        bump_mode="none",
        kujiale_channels=("diffuse", "opacity"),
    ),
    "glass_frosted": MaterialPreset(
        key="glass_frosted",
        label_zh="磨砂玻璃/长虹雾面玻璃（折射通道）",
        category_en="Frosted Glass",
        is_metal=False,
        default_width_mm=1000,
        default_height_mm=1000,
        albedo_min_srgb=185,
        albedo_max_srgb=238,
        roughness_min=0.22,
        roughness_max=0.36,
        reflection_min=0.75,
        reflection_max=0.88,
        normal_scale=0.14,
        ao_strength=0.10,
        ior=1.52,
        default_tile_mode="min_cut",
        default_hex="#D9E4E2",
        kujiale_physical_keywords=("玻璃", "磨砂玻璃", "长虹玻璃"),
        kujiale_reflection="0.75 - 0.88（全白/浅灰反射）",
        kujiale_roughness="折射光泽度 0.50 - 0.65（清玻 1.0）",
        kujiale_bump="0.08 - 0.15",
        kujiale_metallic="0.00（菲涅耳 1.6，最高不超 3.0）",
        renderer_notes="玻璃光线穿过会偏折，必须走「折射」通道（非不透明度）；折射全白时漫反射不起作用，靠折射光泽度 0.50 控制雾面透影模糊度。",
        bump_mode="none",
        kujiale_channels=("diffuse",),
    ),
    "velvet_fabric": MaterialPreset(
        key="velvet_fabric",
        label_zh="绒布/丝绒软包（双角度泛白衰减）",
        category_en="Velvet Fabric",
        is_metal=False,
        default_width_mm=600,
        default_height_mm=600,
        albedo_min_srgb=45,
        albedo_max_srgb=210,
        roughness_min=0.58,
        roughness_max=0.69,
        reflection_min=0.50,
        reflection_max=0.58,
        normal_scale=0.22,
        ao_strength=0.55,
        ior=1.45,
        default_tile_mode="min_cut",
        default_hex="#8E7968",
        kujiale_physical_keywords=("绒布", "丝绒", "布艺", "软包"),
        kujiale_reflection="双角度衰减：正面反射 refl_front (123-151) + 侧面反射 refl_side (194-243)",
        kujiale_roughness="0.58 - 0.69（光泽度 80-106，紧区间柔绒光）",
        kujiale_bump="不挂凹凸/法线（bump_mode=none）",
        kujiale_metallic="0.00",
        renderer_notes="丝绒/绒布高级感核心在双角度反射衰减（正面暗 137、掠射侧面泛白 218，差值约 +80）+ 柔和低光泽（~93），不挂凹凸。",
        bump_mode="none",
        kujiale_channels=("diffuse", "refl_dual", "glossiness"),
    ),
    "translucent_stone": MaterialPreset(
        key="translucent_stone",
        label_zh="透光奢石/背光雪花石（折射透光通道）",
        category_en="Translucent Stone",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=2400,
        albedo_min_srgb=42,
        albedo_max_srgb=232,
        roughness_min=0.14,
        roughness_max=0.28,
        reflection_min=0.286,
        reflection_max=0.906,
        normal_scale=0.16,
        ao_strength=0.35,
        ior=1.54,
        default_tile_mode="min_cut",
        default_hex="#C6A984",
        kujiale_physical_keywords=("透光石", "奢石", "玉石", "大理石"),
        kujiale_reflection="0.29 - 0.91（大跨度去色 73-231，正相关石纹）",
        kujiale_roughness="面板高光泽（抛光玉感，酷家乐跳过光泽图）",
        kujiale_bump="不挂强凹凸（或极微噪波）",
        kujiale_metallic="0.00（translucency.png 挂载至折射/透光槽，矿脉裁黑 0、晶区 80-126）",
        renderer_notes="透光奢石核心是暗底透光遮罩（translucency.png：不透矿脉纯黑 0，透光晶区 80-126）直连酷家乐折射/透光槽，不挂强凹凸。",
        bump_mode="none",
        kujiale_channels=("diffuse", "reflection", "refraction"),
    ),
    "linen_lampshade": MaterialPreset(
        key="linen_lampshade",
        label_zh="亚麻灯罩布（5通道不透明+透光）",
        category_en="Linen Lampshade",
        is_metal=False,
        default_width_mm=250,
        default_height_mm=250,
        albedo_min_srgb=65,
        albedo_max_srgb=225,
        roughness_min=0.204,
        roughness_max=0.820,
        reflection_min=0.290,
        reflection_max=0.984,
        normal_scale=0.34,
        ao_strength=0.55,
        ior=1.45,
        default_tile_mode="min_cut",
        default_hex="#D4C5AE",
        kujiale_physical_keywords=("灯罩", "亚麻", "布艺", "透光布"),
        kujiale_reflection="0.29 - 0.98（全分辨率宽跨度提亮 74-251，m≈178）",
        kujiale_roughness="0.20 - 0.82（全分辨率宽跨度光泽度 46-203，m≈115）",
        kujiale_bump="不挂凹凸（5 通道满配走不透明+透光）",
        kujiale_metallic="0.00（不透明度 70-255 + 透光度 154-255）",
        renderer_notes="全分辨率物理标定：5 通道满配（漫反射+反射 74-251+光泽 46-203+不透明 70-255+透光 154-255），严禁压扁动态范围。",
        bump_mode="none",
        kujiale_channels=("diffuse", "reflection", "glossiness", "opacity", "refraction"),
    ),
    "glass_clear": MaterialPreset(
        key="glass_clear",
        label_zh="超白清玻/透明亚克力（纯黑漫反+微噪波）",
        category_en="Clear Glass",
        is_metal=False,
        default_width_mm=1000,
        default_height_mm=1000,
        albedo_min_srgb=200,
        albedo_max_srgb=240,
        roughness_min=0.01,
        roughness_max=0.03,
        reflection_min=0.97,
        reflection_max=0.995,
        normal_scale=0.03,
        ao_strength=0.05,
        ior=1.52,
        default_tile_mode="min_cut",
        default_hex="#DCE6E4",
        kujiale_physical_keywords=("玻璃", "超白玻璃", "清玻", "亚克力"),
        kujiale_reflection="面板纯白（菲涅耳 1.52-1.6，酷家乐跳过反射图）",
        kujiale_roughness="面板满值（磨砂靠折射光泽 0.50）",
        kujiale_bump="极微柔和噪波 249-253（m≈251.2, sd≈1.3）",
        kujiale_metallic="0.00（酷家乐漫反射用纯黑 kjl_diffuse.png=0）",
        renderer_notes="酷家乐清玻/亚克力漫反射必须用纯黑（0），折射全白，凹凸挂 249-253 极柔和微噪波破假镜面。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "bump"),
    ),
    "tile_handmade_relief": MaterialPreset(
        key="tile_handmade_relief",
        label_zh="手工凹凸花砖/微水泥砖（窑变+釉面微起伏）",
        category_en="Handmade Relief Tile",
        is_metal=False,
        default_width_mm=2400,
        default_height_mm=2400,
        albedo_min_srgb=52,
        albedo_max_srgb=232,
        roughness_min=0.38,
        roughness_max=0.62,
        reflection_min=0.65,
        reflection_max=0.88,
        normal_scale=0.34,
        ao_strength=0.45,
        ior=1.52,
        default_tile_mode="border_blend",
        default_hex="#CFC7BA",
        kujiale_physical_keywords=("仿古砖", "手工砖", "哑光砖", "瓷砖"),
        kujiale_reflection="0.65 - 0.88（165-225 含枕面与砖缝，极细砖缝压暗）",
        kujiale_roughness="酷家乐砖面纯白 255 + 暗砖缝（面板统一控柔光）；SU 保留 0.38-0.62",
        kujiale_bump="两步法平滑枕面蓝紫法线 normal.png（零碎沙噪点，极细砖缝下凹）",
        kujiale_metallic="0.00",
        renderer_notes="微水泥砖/手工花砖默认 2400×2400mm 配 --tile-grid 4x4；酷家乐 glossiness 砖面保持纯白 255 仅压暗砖缝，法线平滑枕面零碎噪。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "reflection", "glossiness", "normal"),
    ),
    "fabric_boucle_chenille": MaterialPreset(
        key="fabric_boucle_chenille",
        label_zh="粗花呢/雪尼尔沙发面料（立体经纬+绒面无塑料光）",
        category_en="Boucle Chenille",
        is_metal=False,
        default_width_mm=300,
        default_height_mm=300,
        albedo_min_srgb=48,
        albedo_max_srgb=226,
        roughness_min=0.80,
        roughness_max=0.95,
        reflection_min=0.165,
        reflection_max=0.976,
        normal_scale=0.48,
        ao_strength=0.58,
        ior=1.42,
        default_tile_mode="min_cut",
        default_hex="#C4B8A8",
        kujiale_physical_keywords=("雪尼尔", "粗花呢", "布艺", "沙发面料"),
        kujiale_reflection="0.165 - 0.976（全分辨率宽动态跨度 42-249，大幅拉开经纬受光层次）",
        kujiale_roughness="面板调低光泽+弱/关菲涅耳（酷家乐跳过光泽图；SU 保留 0.80-0.95）",
        kujiale_bump="0.38 - 0.48（强清晰经纬法线 normal.png）",
        kujiale_metallic="0.00",
        renderer_notes="粗花呢物理标定：反射图保留 42-249 宽动态跨度，跳过光泽度贴图由面板拉低，配强清晰经纬法线 normal.png。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "reflection", "normal"),
    ),
    # --- 精细室内品类预设（对齐 pbr-channel-recipes.md 全品类光学参数）---
    "wood_open_pore": MaterialPreset(
        key="wood_open_pore",
        label_zh="开放漆木纹（明显木孔·护墙板/橡木/胡桃木）",
        category_en="Wood Open-Pore",
        is_metal=False,
        default_width_mm=2440,
        default_height_mm=1220,
        albedo_min_srgb=45,
        albedo_max_srgb=215,
        roughness_min=0.40,
        roughness_max=0.52,
        reflection_min=0.60,
        reflection_max=0.82,
        normal_scale=0.34,
        ao_strength=0.55,
        ior=1.50,
        default_tile_mode="min_cut",
        default_hex="#5E564F",
        kujiale_physical_keywords=("开放漆", "木饰面", "木纹", "橡木"),
        kujiale_reflection="0.60 - 0.82（开放漆木纹标定：去色提亮不糊 153-209，span≈56，木孔 133/木面 209）",
        kujiale_roughness="面板直控半哑（或极柔中灰；SU 保留 0.40-0.52）",
        kujiale_bump="高平台深木孔凹凸：木面亮白 222-238、木孔深挖 121-157（P5-P95: 157-234，span≈77）",
        kujiale_metallic="0.00",
        renderer_notes="开放漆核心：凹凸比反射平台更白且木孔挖得更深，不能做成两张同跨度白纸；normal/ao 与去噪物理木孔高度同源。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "reflection", "bump"),
    ),
    "wood_veneer_smooth": MaterialPreset(
        key="wood_veneer_smooth",
        label_zh="直纹半透光滑木皮（现代意式柜门·无明显凹孔）",
        category_en="Wood Smooth Veneer",
        is_metal=False,
        default_width_mm=1220,
        default_height_mm=2440,
        albedo_min_srgb=48,
        albedo_max_srgb=215,
        roughness_min=0.427,
        roughness_max=0.494,
        reflection_min=0.753,
        reflection_max=0.918,
        normal_scale=0.18,
        ao_strength=0.30,
        ior=1.50,
        default_tile_mode="min_cut",
        default_hex="#826756",
        kujiale_physical_keywords=("木饰面", "木皮", "直纹木", "木纹"),
        kujiale_reflection="0.75 - 0.92（直纹光滑木皮标定：同源提亮浅白灰 192-234，m≈213，span≈42）",
        kujiale_roughness="0.43 - 0.49（紧致平滑中灰光泽度 129-146，m≈137，span≈17）",
        kujiale_bump="极浅低噪白灰柔纹 215-238（配酷家乐凹凸强度=3；ao/normal 同步去高频噪点）",
        kujiale_metallic="0.00",
        renderer_notes="现代极简直纹柜门首选：高级感来自浅亮反射（192-234）+ 紧致低跨度中灰光泽（129-146，span≈17），绝不加粗糙重凹凸。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "reflection", "glossiness", "bump"),
    ),
    "wood_lacquer": MaterialPreset(
        key="wood_lacquer",
        label_zh="混油/覆漆显纹木饰面（烤漆门板·污垢微光泽）",
        category_en="Wood Lacquer",
        is_metal=False,
        default_width_mm=1220,
        default_height_mm=2440,
        albedo_min_srgb=42,
        albedo_max_srgb=220,
        roughness_min=0.32,
        roughness_max=0.44,
        reflection_min=0.82,
        reflection_max=0.92,
        normal_scale=0.06,
        ao_strength=0.12,
        ior=1.52,
        default_tile_mode="min_cut",
        default_hex="#5A4537",
        kujiale_physical_keywords=("混油", "烤漆木", "木饰面", "清漆木"),
        kujiale_reflection="面板控值 + 菲涅耳 2.0（酷家乐跳过自定义反射图）",
        kujiale_roughness="通用云状污垢光泽图（与木纹无关：142-173，m≈159，sd≈9.5）",
        kujiale_bump="不挂木纹凹凸（油漆已填平木孔，bump_mode=none）",
        kujiale_metallic="0.00",
        renderer_notes="混油木纹标定：覆漆面已平整，绝不拿木纹算凹凸；挂通用柔和云状污垢图做光泽微起伏最像高定烤漆门板。",
        bump_mode="none",
        kujiale_channels=("diffuse", "glossiness"),
    ),
    "wood_floor_plank": MaterialPreset(
        key="wood_floor_plank",
        label_zh="常规带缝实木/复合木地板（面平缝深）",
        category_en="Wood Floor Plank",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=2400,
        albedo_min_srgb=48,
        albedo_max_srgb=220,
        roughness_min=0.20,
        roughness_max=0.38,
        reflection_min=0.757,
        reflection_max=0.973,
        normal_scale=0.26,
        ao_strength=0.52,
        ior=1.52,
        default_tile_mode="plank_h",
        default_hex="#C3A179",
        kujiale_physical_keywords=("木地板", "实木地板", "柔光地板", "地板"),
        kujiale_reflection="0.76 - 0.97（常规带缝地板标定：高明度同源 193-248，m≈231）",
        kujiale_roughness="0.20 - 0.38（柔光偏亮光泽度 158-204，m≈190）",
        kujiale_bump="板面平整拼缝下凹：90% 板面保持浅灰 232-242（span=10），独立拼缝深挖至 80-169",
        kujiale_metallic="0.00",
        renderer_notes="常规木地板标定：菲涅耳 2.0（上限 3.0）；板面必须保持极平（232-242），仅独立拼缝掩码深挖压暗。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "reflection", "glossiness", "bump"),
    ),
    "wood_floor_matte": MaterialPreset(
        key="wood_floor_matte",
        label_zh="哑光/柔光通铺木地板（低光泽紧致消油光）",
        category_en="Wood Floor Matte",
        is_metal=False,
        default_width_mm=2400,
        default_height_mm=1500,
        albedo_min_srgb=45,
        albedo_max_srgb=215,
        roughness_min=0.51,
        roughness_max=0.58,
        reflection_min=0.655,
        reflection_max=0.831,
        normal_scale=0.14,
        ao_strength=0.28,
        ior=1.50,
        default_tile_mode="plank_h",
        default_hex="#9A7858",
        kujiale_physical_keywords=("哑光地板", "木地板", "柔光地板", "地板"),
        kujiale_reflection="0.66 - 0.83（哑光通铺地板标定：中高明度同源 167-212，m≈191）",
        kujiale_roughness="0.51 - 0.58（压暗紧致低跨度光泽度 107-125，m≈116，span≈18）",
        kujiale_bump="不挂强凹凸（bump_mode=none，避免大面木地板起砂）",
        kujiale_metallic="0.00",
        renderer_notes="哑光木地板标定：靠低均值紧致光泽图（107-125, span≈18）消油光，绝不靠粗噪凹凸降反光。",
        bump_mode="none",
        kujiale_channels=("diffuse", "reflection", "glossiness"),
    ),
    "metal_hammered": MaterialPreset(
        key="metal_hammered",
        label_zh="凹凸捶打/肌理古铜艺术金属（真法线）",
        category_en="Hammered Metal",
        is_metal=True,
        default_width_mm=1000,
        default_height_mm=1200,
        albedo_min_srgb=42,
        albedo_max_srgb=225,
        roughness_min=0.28,
        roughness_max=0.46,
        reflection_min=0.78,
        reflection_max=0.96,
        normal_scale=0.42,
        ao_strength=0.45,
        ior=None,
        default_tile_mode="min_cut",
        default_hex="#8C6D46",
        kujiale_physical_keywords=("古铜", "艺术金属", "铜", "金属"),
        kujiale_reflection="0.78 - 0.96（凹凸肌理金属标定：保留金属本色彩色反射图，同源提亮）",
        kujiale_roughness="面板中低光泽（酷家乐跳过光泽图，关菲涅耳）",
        kujiale_bump="蓝紫凹凸法线 normal.png（sd≈10，bump_mode=normal，非灰度 bump）",
        kujiale_metallic="0.95 - 1.00（保留金属彩色肌理漫反，不压成死黑）",
        renderer_notes="凹凸肌理金属标定：捶打/波纹金属靠蓝紫真法线扭曲高光，漫反射保留彩色肌理（m≈105）不压死黑。",
        bump_mode="normal",
        kujiale_channels=("diffuse", "reflection", "normal"),
    ),
    "carpet": MaterialPreset(
        key="carpet",
        label_zh="印花/肌理地毯（极简双图流）",
        category_en="Carpet",
        is_metal=False,
        default_width_mm=1600,
        default_height_mm=2200,
        albedo_min_srgb=48,
        albedo_max_srgb=236,
        roughness_min=0.84,
        roughness_max=0.96,
        reflection_min=0.384,
        reflection_max=0.961,
        normal_scale=0.22,
        ao_strength=0.40,
        ior=1.42,
        default_tile_mode="min_cut",
        default_hex="#D4CFC7",
        kujiale_physical_keywords=("地毯", "布艺", "毛绒", "软装"),
        kujiale_reflection="0.38 - 0.96（地毯物理标定：近 1:1 略提亮去色 98-245，m≈216，corr=+0.996）",
        kujiale_roughness="面板极低光泽 + 弱/关菲涅耳（酷家乐跳过光泽图）",
        kujiale_bump="不挂凹凸（极简双图流，bump_mode=none）",
        kujiale_metallic="0.00",
        renderer_notes="地毯物理标定：极简漫反射 + 近 1:1 去色反射双图流，面板极低光泽并弱化/关闭菲涅耳防塑料反光。",
        bump_mode="none",
        kujiale_channels=("diffuse", "reflection"),
    ),
    "emissive_gradient": MaterialPreset(
        key="emissive_gradient",
        label_zh="柔和渐变发光灯膜/洗墙灯箱",
        category_en="Emissive Gradient",
        is_metal=False,
        default_width_mm=1000,
        default_height_mm=2400,
        albedo_min_srgb=120,
        albedo_max_srgb=248,
        roughness_min=0.35,
        roughness_max=0.45,
        reflection_min=0.10,
        reflection_max=0.18,
        normal_scale=0.02,
        ao_strength=0.0,
        ior=1.45,
        default_tile_mode="none",
        default_hex="#F4E6D2",
        kujiale_physical_keywords=("发光体", "灯膜", "发光材质", "灯箱"),
        kujiale_reflection="不挂反射图（自发光材质）",
        kujiale_roughness="不挂光泽图",
        kujiale_bump="不挂凹凸（bump_mode=none）",
        kujiale_metallic="0.00（挂载至发光颜色/亮度槽）",
        renderer_notes="渐变发光材质标定：超平滑暖棕（162）→ 米白（246）渐变（grad≈0.08），营造见光不见灯的洗墙高级层次。",
        bump_mode="none",
        kujiale_channels=("diffuse", "emissive"),
    ),
    "tile_multiface_soft": MaterialPreset(
        key="tile_multiface_soft",
        label_zh="柔光花纹多面砖（纯白光泽面+暗砖缝）",
        category_en="Soft Multiface Tile",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=1200,
        albedo_min_srgb=55,
        albedo_max_srgb=238,
        roughness_min=0.22,
        roughness_max=0.34,
        reflection_min=0.706,
        reflection_max=0.906,
        normal_scale=0.14,
        ao_strength=0.22,
        ior=1.54,
        default_tile_mode="border_blend",
        default_hex="#E2DFD9",
        kujiale_physical_keywords=("柔光砖", "多面砖", "瓷砖", "地砖"),
        kujiale_reflection="0.71 - 0.91（柔光多面砖标定：保留砖面灰度纹 180-231 + 暗砖缝）",
        kujiale_roughness="酷家乐砖面纯白 255 仅压暗砖缝（面板控柔光）；SU 保留 0.22-0.34",
        kujiale_bump="砖面纯白 255，仅压暗砖缝（零虚假凹凸纹）",
        kujiale_metallic="0.00",
        renderer_notes="柔光多面砖标定：反射保留砖面细腻灰度纹（180-231），光泽度与凹凸砖面保持纯白 255 仅压暗砖缝。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "reflection", "glossiness", "bump"),
    ),
    "tile_multiface_antique": MaterialPreset(
        key="tile_multiface_antique",
        label_zh="仿古/哑光肌理多面砖（强灰度反射+浅肌理凹凸）",
        category_en="Antique Multiface Tile",
        is_metal=False,
        default_width_mm=1200,
        default_height_mm=2160,
        albedo_min_srgb=48,
        albedo_max_srgb=232,
        roughness_min=0.45,
        roughness_max=0.62,
        reflection_min=0.486,
        reflection_max=0.945,
        normal_scale=0.24,
        ao_strength=0.40,
        ior=1.52,
        default_tile_mode="border_blend",
        default_hex="#A7A39B",
        kujiale_physical_keywords=("仿古砖", "多面砖", "哑光砖", "微水泥砖"),
        kujiale_reflection="0.49 - 0.95（仿古多面砖标定：保留强灰度肌理 124-241 + 暗砖缝）",
        kujiale_roughness="酷家乐砖面纯白 255 仅压暗砖缝（面板控低光泽）；SU 保留 0.45-0.62",
        kujiale_bump="极浅肌理底 229-252（m≈241）+ 深暗砖缝",
        kujiale_metallic="0.00",
        renderer_notes="仿古多面砖标定：反射保留强灰度肌理（124-241），光泽度砖面纯白 255 仅压暗缝，凹凸保持 229-252 浅肌理不挖深坑。",
        bump_mode="bump",
        kujiale_channels=("diffuse", "reflection", "glossiness", "bump"),
    ),
}


def parse_hex_color(hex_str: str) -> Tuple[int, int, int]:
    cleaned = hex_str.strip().lstrip("#")
    if len(cleaned) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError(f"Invalid hex color: {hex_str!r} (expected #RRGGBB)")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def sanitize_slug(name: str, preset_key: str = "mat", width_mm: Optional[int] = None, height_mm: Optional[int] = None, max_len: int = 28) -> str:
    ascii_only = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_-")
    if ascii_only and re.search(r"[A-Za-z0-9]", ascii_only):
        return ascii_only[:max_len]
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:4]
    dim_part = f"_{width_mm}x{height_mm}" if (width_mm and height_mm) else ""
    prefix = preset_key[: max(6, max_len - len(dim_part) - 5)]
    return f"{prefix}{dim_part}_{digest}"[:max_len]


def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def validate_kujiale_dimensions(width_mm: int, height_mm: int) -> None:
    if not isinstance(width_mm, int) or not isinstance(height_mm, int):
        raise ValueError(f"Kujiale dimensions must be integers (mm), got {width_mm!r} x {height_mm!r}")
    if width_mm < KUJIALE_MIN_MM or width_mm > KUJIALE_MAX_MM:
        raise ValueError(
            f"width_mm={width_mm} out of Kujiale strict bounds [{KUJIALE_MIN_MM}, {KUJIALE_MAX_MM}] mm "
            "(refused; never silently clamped)"
        )
    if height_mm < KUJIALE_MIN_MM or height_mm > KUJIALE_MAX_MM:
        raise ValueError(
            f"height_mm={height_mm} out of Kujiale strict bounds [{KUJIALE_MIN_MM}, {KUJIALE_MAX_MM}] mm "
            "(refused; never silently clamped)"
        )


def fft_gaussian_blur(arr: np.ndarray, sigma: float) -> np.ndarray:
    """Exact periodic Gaussian blur via 2D real FFT. Supports (H, W) or (H, W, C)."""
    if sigma <= 0.0:
        return arr.copy()
    h, w = arr.shape[:2]
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.rfftfreq(w)[None, :]
    kernel = np.exp(-2.0 * (math.pi ** 2) * (sigma ** 2) * (fy * fy + fx * fx))
    if arr.ndim == 2:
        return np.fft.irfft2(np.fft.rfft2(arr) * kernel, s=(h, w))
    out = np.empty_like(arr, dtype=np.float64)
    for c in range(arr.shape[2]):
        out[:, :, c] = np.fft.irfft2(np.fft.rfft2(arr[:, :, c]) * kernel, s=(h, w))
    return out


def periodic_fbm(h: int, w: int, rng: np.random.Generator, octaves: List[Tuple[float, float]], aniso: Tuple[float, float] = (1.0, 1.0)) -> np.ndarray:
    """Generate natively seamless 2D fractional Brownian motion via periodic FFT spectral shaping."""
    white = rng.standard_normal((h, w))
    spec = np.fft.rfft2(white)
    fy = np.fft.fftfreq(h)[:, None] * h / max(aniso[0], 1e-6)
    fx = np.fft.rfftfreq(w)[None, :] * w / max(aniso[1], 1e-6)
    freq = np.hypot(fy, fx)

    result = np.zeros((h, w), dtype=np.float64)
    for cutoff, weight in octaves:
        band = np.exp(-0.5 * (freq / max(cutoff, 1e-3)) ** 2)
        band[0, 0] = 0.0
        comp = np.fft.irfft2(spec * band, s=(h, w))
        std = float(comp.std())
        if std > 1e-8:
            comp /= std
        result += comp * weight
    std_total = float(result.std())
    if std_total > 1e-8:
        result /= std_total
    return result


def compute_target_pixel_size(width_mm: int, height_mm: int, max_dim: int = 1024) -> Tuple[int, int]:
    """Compute (px_w, px_h) matching real physical width_mm:height_mm aspect ratio without stretching.

    Matches master studio workflow (e.g., 1220x2440 -> 1024x2048, 2440x1220 -> 2048x1024,
    600x1200 -> 1024x2048, 1600x1200 -> 2048x1536, 1000x1000 -> 2048x2048).
    """
    max_dim = max(128, int(max_dim))
    min_side = max(128, max_dim // 4)
    if width_mm == height_mm:
        return max_dim, max_dim
    if width_mm > height_mm:
        px_w = max_dim
        raw_h = max(min_side, int(round(max_dim * (height_mm / float(width_mm)))))
        px_h = max(min_side, (raw_h // 8) * 8)
    else:
        px_h = max_dim
        raw_w = max(min_side, int(round(max_dim * (width_mm / float(height_mm)))))
        px_w = max(min_side, (raw_w // 8) * 8)
    return px_w, px_h


def fit_image_to_aspect(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center-crop to match target_w:target_h aspect ratio (zero stretching!) then LANCZOS resize."""
    src_w, src_h = im.size
    target_ratio = target_w / float(target_h)
    src_ratio = src_w / float(src_h)
    if abs(src_ratio - target_ratio) > 0.02:
        if src_ratio > target_ratio:
            new_w = max(1, int(round(src_h * target_ratio)))
            left = (src_w - new_w) // 2
            im = im.crop((left, 0, left + new_w, src_h))
        else:
            new_h = max(1, int(round(src_w / target_ratio)))
            top = (src_h - new_h) // 2
            im = im.crop((0, top, src_w, top + new_h))
    if im.size != (target_w, target_h):
        im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return im


def _periodic_sample_bilinear(arr: np.ndarray, ys: np.ndarray, xs: np.ndarray) -> np.ndarray:
    """Strictly periodic bilinear sampler (2D or 3D) for artifact-free domain warping."""
    h, w = arr.shape[:2]
    y_mod = np.mod(ys, float(h))
    x_mod = np.mod(xs, float(w))
    y0 = np.floor(y_mod).astype(np.int32)
    x0 = np.floor(x_mod).astype(np.int32)
    y1 = (y0 + 1) % h
    x1 = (x0 + 1) % w
    fy = y_mod - y0
    fx = x_mod - x0
    if arr.ndim == 3:
        fy = fy[:, :, None]
        fx = fx[:, :, None]
    v00 = arr[y0, x0]
    v01 = arr[y0, x1]
    v10 = arr[y1, x0]
    v11 = arr[y1, x1]
    return (v00 * (1.0 - fx) + v01 * fx) * (1.0 - fy) + (v10 * (1.0 - fx) + v11 * fx) * fy


def _periodic_domain_warp(arr: np.ndarray, dx_px: np.ndarray, dy_px: np.ndarray) -> np.ndarray:
    """Warp a periodic 2D/3D field using periodic displacement fields (in pixels)."""
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    return _periodic_sample_bilinear(arr, yy + dy_px, xx + dx_px)


def _periodic_ridged_fbm(
    h: int,
    w: int,
    rng: np.random.Generator,
    octaves: List[Tuple[float, float]],
    aniso: Tuple[float, float] = (1.0, 1.0),
    sharpness: float = 2.6,
) -> np.ndarray:
    """Periodic ridged multifractal in [0..1] for organic non-looping mineral veins & branching fissures."""
    out = np.zeros((h, w), dtype=np.float64)
    w_sum = 0.0
    for cutoff, weight in octaves:
        band = periodic_fbm(h, w, rng, [(cutoff, 1.0)], aniso=aniso)
        ridge = np.power(np.clip(1.0 - np.abs(band), 0.0, 1.0), sharpness)
        out += ridge * weight
        w_sum += weight
    out /= max(w_sum, 1e-6)
    return out


def _synth_flowing_marble(
    h: int,
    w: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
    vein_strength: float = 34.0,
    calm_ratio: float = 0.55,
    warm_vein: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """Synthesize commercial-grade flowing Calacatta/porcelain marble (zero closed potato contour loops!).

    Returns (albedo_rgb, crystal_calm_mask) using domain-warped directional ridged fissures
    multiplied by soft spatial envelopes so veins branch, taper, and vanish into calm expanses.
    """
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    ref = float(min(h, w))

    # Multi-scale curl-like domain warp fields (anisotropic flow along gentle diagonal)
    wx1 = periodic_fbm(h, w, rng, [(2.5, 0.65), (7.5, 0.25), (20.0, 0.10)], aniso=(0.9, 1.3))
    wy1 = periodic_fbm(h, w, rng, [(2.5, 0.65), (7.5, 0.25), (20.0, 0.10)], aniso=(1.1, 0.9))
    wx2 = periodic_fbm(h, w, rng, [(6.0, 0.6), (18.0, 0.4)])
    wy2 = periodic_fbm(h, w, rng, [(6.0, 0.6), (18.0, 0.4)])

    # Random dominant diagonal orientation per face (via 45/135/gentle periodic harmonics)
    diag_sign = -1.0 if rng.random() < 0.5 else 1.0
    dx = wx1 * (ref * 0.13) + wx2 * (ref * 0.032)
    dy = wy1 * (ref * 0.11) + wy2 * (ref * 0.028)

    # Broad translucent body cloud (whisper-subtle porcelain depth, clean serene expanses!)
    body_cloud = _periodic_domain_warp(
        periodic_fbm(h, w, rng, [(2.2, 0.55), (6.5, 0.30), (18.0, 0.15)], aniso=(0.75, 1.35)),
        dx * 0.35,
        dy * 0.35,
    )
    # Soft spatial envelope so generous calm alabaster porcelain zones breathe around sleek veins
    env_raw = _periodic_domain_warp(
        periodic_fbm(h, w, rng, [(1.8, 0.72), (4.8, 0.28)], aniso=(0.7, 1.5)),
        wx1 * (ref * 0.05),
        wy1 * (ref * 0.05),
    )
    vein_env = np.clip((env_raw + (0.62 - calm_ratio)) * 1.55, 0.0, 1.0)
    vein_env = vein_env * vein_env * (3.0 - 2.0 * vein_env)

    # Primary sleek diagonal/flowing mineral fissures (clean Calacatta ribbons, NOT mottled clouds!)
    aniso_flow = (0.45, 2.6) if diag_sign > 0 else (2.4, 0.48)
    ridge_raw = _periodic_ridged_fbm(h, w, rng, [(2.2, 0.58), (5.5, 0.28), (14.0, 0.14)], aniso=aniso_flow, sharpness=7.4)
    primary_core = _periodic_domain_warp(ridge_raw, dx * 0.90, dy * 0.90)
    primary_halo = fft_gaussian_blur(primary_core, max(2.2, ref * 0.020))

    # Secondary delicate hairline tributary veins branching gently off primary ribbon
    sec_raw = _periodic_ridged_fbm(h, w, rng, [(5.5, 0.45), (14.0, 0.35), (32.0, 0.20)], aniso=(aniso_flow[1] * 0.65, aniso_flow[0] * 1.35), sharpness=10.5)
    secondary = _periodic_domain_warp(sec_raw, dx * 1.15 + wx2 * (ref * 0.018), dy * 1.15 + wy2 * (ref * 0.018))
    sec_env = np.clip(primary_halo * 2.4 + 0.10 * vein_env, 0.0, 1.0)

    # Ultra-fine crystalline micro-speckle
    micro = periodic_fbm(h, w, rng, [(55.0, 0.45), (135.0, 0.55)])

    vein_main = np.clip(primary_core * vein_env * 1.48, 0.0, 1.0)
    vein_soft = np.clip(primary_halo * vein_env * 0.72, 0.0, 1.0)
    vein_hair = np.clip(secondary * sec_env * 0.80, 0.0, 1.0)

    if warm_vein:
        main_tint = np.array([0.82, 0.94, 1.12])
        hair_tint = np.array([0.65, 0.80, 1.05])
    else:
        main_tint = np.array([0.92, 0.95, 1.00])
        hair_tint = np.array([0.80, 0.84, 0.92])

    img = (
        base_rgb[None, None, :]
        + body_cloud[:, :, None] * np.array([3.2, 3.0, 2.8])
        - vein_soft[:, :, None] * (vein_strength * 0.30) * main_tint[None, None, :]
        - vein_main[:, :, None] * (vein_strength * 0.92) * main_tint[None, None, :]
        - vein_hair[:, :, None] * (vein_strength * 0.52) * hair_tint[None, None, :]
        + micro[:, :, None] * 1.05
    )
    vein_mask = np.clip(vein_main + 0.5 * vein_hair, 0.0, 1.0)
    return img, vein_mask


def _synth_handmade_relief_tile_face(
    ch: int,
    cw: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray]:
    """Synthesize ONE handcrafted microcement/zellige relief tile face (albedo, relief_height [0..1]).

    Features authentic wabi-sabi craft details:
      - Hand-troweled microcement plaster clouds & subtle mineral sand flecks
      - Subtle kiln-fired glaze color pooling (slightly warmer/richer near pressed edges)
      - Organic pillowed edge bevel + subtle undulating hand-pressed surface bow
      - Whisper-subtle botanical/linear combed artisanal plaster movement (zero plastic CG look)
    """
    yy = np.linspace(-1.0, 1.0, ch)[:, None]
    xx = np.linspace(-1.0, 1.0, cw)[None, :]
    ref = float(min(ch, cw))

    # Per-tile balanced kiln firing shift (+/- 2.8% luminance + subtle warm/cool drift -> NO outlier tile beacon!)
    kiln_val = float(rng.uniform(0.972, 1.028))
    warm_drift = float(rng.uniform(-2.1, 2.1))
    tile_base = base_rgb * kiln_val + np.array([warm_drift, warm_drift * 0.45, -warm_drift * 0.55])

    # Hand-troweled fine microcement plaster (realistic 600mm tile scale, NOT oversized marble swirls!)
    wx = periodic_fbm(ch, cw, rng, [(3.0, 0.65), (9.0, 0.35)])
    wy = periodic_fbm(ch, cw, rng, [(3.0, 0.65), (9.0, 0.35)])
    plaster_base = periodic_fbm(ch, cw, rng, [(3.8, 0.40), (11.0, 0.32), (30.0, 0.18), (78.0, 0.10)])
    plaster = _periodic_domain_warp(plaster_base, wx * (ref * 0.045), wy * (ref * 0.045))
    sand = periodic_fbm(ch, cw, rng, [(65.0, 0.4), (150.0, 0.6)])

    # Organic mineral glaze pinholes / warm iron-oxide flecks (ultra sparse & natural!)
    speck_raw = periodic_fbm(ch, cw, rng, [(90.0, 1.0)])
    flecks = np.clip(speck_raw - 2.35, 0.0, 1.5)

    # Subtle handcrafted artisan comb/linen relief impression (crisp tactile catchlight!)
    style_roll = float(rng.random())
    if style_roll < 0.40:
        relief_tex = plaster * 0.55 + sand * 0.22
    elif style_roll < 0.78:
        u = xx if rng.random() < 0.5 else yy
        n_ribs = int(rng.integers(5, 9))
        comb = np.sin(u * math.pi * n_ribs + wx * 0.35) * 0.46
        relief_tex = plaster * 0.42 + comb * 0.44 + sand * 0.16
    else:
        rad = np.hypot(xx * 0.9, yy * 0.9)
        ripple = np.cos(rad * math.pi * 2.5 + wx * 0.30) * 0.34
        relief_tex = plaster * 0.46 + ripple * 0.38 + sand * 0.16

    # Organic pillowed ceramic bevel + slight hand-warped edge thickness ("窑变积釉")
    edge_dist = np.minimum(1.0 - np.abs(xx), 1.0 - np.abs(yy))
    edge_wobble = wx * 0.022
    ed_eff = np.clip((edge_dist + edge_wobble) / 0.17, 0.0, 1.0)
    pillow = np.power(ed_eff, 0.52) * 0.80 + 0.20
    rim_pool = np.exp(-((edge_dist - 0.10) / 0.08) ** 2) * (0.6 + 0.4 * np.clip(plaster + 0.5, 0.0, 1.0))

    tilt_x = float(rng.uniform(-0.06, 0.06))
    tilt_y = float(rng.uniform(-0.06, 0.06))
    height = np.clip(0.62 + relief_tex * 0.24 + (pillow - 1.0) * 0.54 + xx * tilt_x + yy * tilt_y, 0.12, 0.97)

    # Combine into calm high-end wabi-sabi ceramic albedo (NO muddy blotches, NO flat sticker!)
    alb = (
        tile_base[None, None, :]
        + plaster[:, :, None] * np.array([7.5, 6.8, 6.0])
        + sand[:, :, None] * 1.9
        - rim_pool[:, :, None] * np.array([5.5, 6.5, 8.2])
        - flecks[:, :, None] * np.array([14.0, 17.0, 20.0])
        + (pillow - 0.85)[:, :, None] * 4.5
    )
    return alb, height


def _synth_boucle_chenille_fabric(
    h: int,
    w: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray]:
    """Synthesize commercial-grade 2/2 twill boucle/chenille sofa fabric (albedo, yarn_height [0..1]).

    Eliminates robotic checkerboard sine weaves & black dead crevices:
      - Slightly organically warped warp/weft yarn grid sized realistically for 500x500mm sofa upholstery
      - Individual heathered melange thread tone variation (natural oat/linen/taupe flecks)
      - Rounded multi-ply yarn crown profiles + chenille fuzzy micro-loops / nubs
      - Soft low-frequency brushed upholstery cloud (~4%) so 3m x 3m views never tile robotically
      - Bright crevice floor (>=65% of ridge luminance) so dark areas never crush to dead black
    """
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    # Realistic fine-to-medium sofa upholstery pitch: ~108 repeats across 500mm (~4.6mm boucle yarn cluster)
    n_threads = max(32, int(round(min(h, w) / 9.5)))
    n_threads = max(32, (n_threads // 4) * 4)

    # Organic hand-loomed yarn drift (zero large-scale grid shift!)
    warp_disp = periodic_fbm(h, w, rng, [(7.0, 0.65), (22.0, 0.35)]) * 0.15
    weft_disp = periodic_fbm(h, w, rng, [(7.0, 0.65), (22.0, 0.35)]) * 0.15
    fuzz_x = periodic_fbm(h, w, rng, [(40.0, 0.5), (105.0, 0.5)], aniso=(1.8, 0.5)) * 0.07
    fuzz_y = periodic_fbm(h, w, rng, [(40.0, 0.5), (105.0, 0.5)], aniso=(0.5, 1.8)) * 0.07

    u = (xx / float(w)) * n_threads + warp_disp + fuzz_x
    v = (yy / float(h)) * n_threads + weft_disp + fuzz_y
    iu = np.floor(u).astype(np.int32) % n_threads
    iv = np.floor(v).astype(np.int32) % n_threads
    fu = np.mod(u, 1.0)
    fv = np.mod(v, 1.0)

    def _zero_band_thread_noise(n: int, std_val: float) -> np.ndarray:
        raw = rng.normal(0.0, 1.0, size=(n,))
        # High-pass filter per-thread tones so adjacent threads NEVER cluster into repeating plaid stripes at 3m!
        k = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 9.0
        padded = np.concatenate([raw[-2:], raw, raw[:2]])
        low = np.convolve(padded, k, mode="valid")
        hp = raw - low
        s = float(hp.std())
        return (hp / max(s, 1e-6)) * std_val

    warp_tone = _zero_band_thread_noise(n_threads, 0.85)
    weft_tone = _zero_band_thread_noise(n_threads, 0.85)
    warp_warm = _zero_band_thread_noise(n_threads, 0.75)
    weft_warm = _zero_band_thread_noise(n_threads, 0.75)
    warp_thick = np.clip(0.40 + rng.normal(0.0, 0.025, size=(n_threads,)), 0.34, 0.45)
    weft_thick = np.clip(0.40 + rng.normal(0.0, 0.025, size=(n_threads,)), 0.34, 0.45)

    # Classic 2/2 twill upholstery matrix (gentle weave irregularity, zero repeating plaid blotches!)
    phase = (iu + iv) % 4
    warp_on_top = phase < 2
    swap_noise = periodic_fbm(h, w, rng, [(14.0, 0.55), (36.0, 0.45)])
    warp_on_top = np.where(np.abs(swap_noise) > 1.75, ~warp_on_top, warp_on_top)

    du = np.abs(fu - 0.5) / warp_thick[iu]
    dv = np.abs(fv - 0.5) / weft_thick[iv]
    prof_warp = np.sqrt(np.clip(1.0 - du * du, 0.0, 1.0))
    prof_weft = np.sqrt(np.clip(1.0 - dv * dv, 0.0, 1.0))

    arch_warp = 0.74 + 0.26 * np.sin((np.mod(u + v, 2.0) / 2.0) * math.pi)
    arch_weft = 0.74 + 0.26 * np.sin((np.mod(v + u, 2.0) / 2.0) * math.pi)

    ply_warp = 0.5 + 0.5 * np.sin(2.0 * math.pi * (v * 3.0 + fu * 2.0))
    ply_weft = 0.5 + 0.5 * np.sin(2.0 * math.pi * (u * 3.0 + fv * 2.0))
    nub_noise = periodic_fbm(h, w, rng, [(38.0, 0.55), (92.0, 0.45)])
    fuzzy_fiber = periodic_fbm(h, w, rng, [(90.0, 0.45), (170.0, 0.55)])

    h_warp = prof_warp * arch_warp * (0.86 + 0.14 * ply_warp)
    h_weft = prof_weft * arch_weft * (0.86 + 0.14 * ply_weft)
    boucle_nub = np.clip(nub_noise - 0.90, 0.0, 1.5) * 0.14
    yarn_h = np.where(warp_on_top, np.maximum(h_warp, h_weft * 0.54), np.maximum(h_weft, h_warp * 0.54))
    yarn_h = np.clip(yarn_h + boucle_nub + fuzzy_fiber * 0.05, 0.0, 1.0)

    t_warp = warp_tone[iu] * 6.8 + warp_warm[iu] * 2.4
    t_weft = weft_tone[iv] * 7.2 + weft_warm[iv] * 2.8
    thread_delta = np.where(warp_on_top, t_warp + 3.2, t_weft - 2.6)
    warm_shift = np.where(warp_on_top, -warp_warm[iu] * 1.8, weft_warm[iv] * 2.6 + 1.8)

    # Whisper-subtle micro-pile breathing ONLY (zero 500mm plaid repeat!)
    pile_cloud = periodic_fbm(h, w, rng, [(8.0, 0.45), (22.0, 0.55)])

    shade = 0.74 + 0.26 * np.power(yarn_h, 0.75)
    alb = base_rgb[None, None, :] * shade[:, :, None]
    alb += thread_delta[:, :, None]
    alb[:, :, 0] += warm_shift + boucle_nub * 15.0 + pile_cloud * 1.2 + fuzzy_fiber * 2.8
    alb[:, :, 1] += warm_shift * 0.45 + boucle_nub * 13.5 + pile_cloud * 1.1 + fuzzy_fiber * 2.6
    alb[:, :, 2] += -warm_shift * 0.55 + boucle_nub * 11.0 + pile_cloud * 1.0 + fuzzy_fiber * 2.3
    return alb, yarn_h


def _synth_natural_linen_weave(
    h: int,
    w: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
    is_sheer: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthesize natural flax linen lampshade or sheer curtain fabric (albedo, height, soft_scatter_openness).

    Eliminates blurry vertical rain streaks & hard aliased grid holes:
      - Fine crisp plain-weave warp & weft flax yarns sized to 400x600mm real scale
      - Authentic short organic flax slubs (sparse thickened fiber segments in BOTH directions)
      - Gaussian-scattered optical openness map so backlight diffuses softly through fabric
    """
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    # Fine natural linen thread density: ~92-128 yarns across 400-500mm (soft, crisp, zero hard pixel dots)
    n_x = max(48, (int(round(w / 6.2)) // 2) * 2)
    n_y = max(48, (int(round(h / 6.2)) // 2) * 2)

    drift_x = periodic_fbm(h, w, rng, [(8.0, 0.6), (22.0, 0.4)]) * 0.11
    drift_y = periodic_fbm(h, w, rng, [(8.0, 0.6), (22.0, 0.4)]) * 0.11
    u = (xx / float(w)) * n_x + drift_x
    v = (yy / float(h)) * n_y + drift_y
    iu = np.floor(u).astype(np.int32) % n_x
    iv = np.floor(v).astype(np.int32) % n_y
    fu = np.mod(u, 1.0)
    fv = np.mod(v, 1.0)

    # Fine natural organic flax slubs (even & calm at 3m x 3m, zero repeating 5cm polka dimples!)
    slub_seg_h = np.clip(periodic_fbm(h, w, rng, [(42.0, 0.55), (96.0, 0.45)], aniso=(3.2, 0.35)) - 0.95, 0.0, 1.4)
    slub_seg_v = np.clip(periodic_fbm(h, w, rng, [(42.0, 0.55), (96.0, 0.45)], aniso=(0.35, 3.2)) - 0.95, 0.0, 1.4)

    def _hp_thread(n: int, std_val: float) -> np.ndarray:
        raw = rng.normal(0.0, 1.0, size=(n,))
        k = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 9.0
        low = np.convolve(np.concatenate([raw[-2:], raw, raw[:2]]), k, mode="valid")
        hp = raw - low
        return (hp / max(float(hp.std()), 1e-6)) * std_val

    w_thick_base = 0.35 if is_sheer else 0.41
    wt_u = np.clip(w_thick_base + _hp_thread(n_x, 0.018)[iu] + slub_seg_v * 0.032, 0.29, 0.46)
    wt_v = np.clip(w_thick_base + _hp_thread(n_y, 0.018)[iv] + slub_seg_h * 0.032, 0.29, 0.46)

    prof_u = np.sqrt(np.clip(1.0 - ((fu - 0.5) / wt_u) ** 2, 0.0, 1.0))
    prof_v = np.sqrt(np.clip(1.0 - ((fv - 0.5) / wt_v) ** 2, 0.0, 1.0))

    over_warp = ((iu + iv) % 2) == 0
    yarn_h = np.where(over_warp, np.maximum(prof_u, prof_v * 0.62), np.maximum(prof_v, prof_u * 0.62))
    micro = periodic_fbm(h, w, rng, [(72.0, 0.5), (155.0, 0.5)])
    yarn_h = np.clip(yarn_h + micro * 0.035, 0.0, 1.0)

    tone_u = _hp_thread(n_x, 3.2)[iu]
    tone_v = _hp_thread(n_y, 3.2)[iv]
    fiber_tone = np.where(over_warp, tone_u, tone_v)

    shade = 0.90 + 0.10 * yarn_h
    alb = base_rgb[None, None, :] * shade[:, :, None]
    alb += fiber_tone[:, :, None] * np.array([1.04, 0.96, 0.85])
    alb += (slub_seg_h + slub_seg_v)[:, :, None] * np.array([1.5, 1.2, 0.7])

    raw_solid = np.clip(np.maximum(prof_u, prof_v) * 0.86 + 0.14 * np.minimum(prof_u, prof_v), 0.0, 1.0)
    scatter_blur = fft_gaussian_blur(raw_solid, 1.35 if is_sheer else 1.75)
    solid_soft = np.clip(0.25 * raw_solid + 0.75 * scatter_blur, 0.0, 1.0)
    return alb, yarn_h, solid_soft


def _synth_velvet_plush(
    h: int,
    w: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthesize plush isotropic velvet (zero blurry vertical rain smear, zero bark-gouged height!).

    Returns (albedo, micro_pile_height, soft_nap_cloud [0..1]).
    Calibrated velvet optical stats: tight low-variance diffuse (std ~5.8-7.5),
    silky peach-skin brushed swirl, soft cloud driving dual-angle refl_front (~137) / refl_side (~217).
    """
    ref = float(min(h, w))
    wx = periodic_fbm(h, w, rng, [(2.4, 0.72), (6.5, 0.28)])
    wy = periodic_fbm(h, w, rng, [(2.4, 0.72), (6.5, 0.28)])
    swirl_raw = periodic_fbm(h, w, rng, [(2.8, 0.62), (7.5, 0.28), (18.0, 0.10)], aniso=(0.95, 1.08))
    # Gentle plush brushing warp (half amplitude -> silky velvet clouds, NOT marble fingerprint loops!)
    swirl = _periodic_domain_warp(swirl_raw, wx * (ref * 0.068), wy * (ref * 0.068))
    swirl = fft_gaussian_blur(swirl, max(4.0, ref * 0.016))
    swirl /= max(float(swirl.std()), 1e-6)
    nap_cloud = np.clip(0.5 + swirl * 0.20, 0.0, 1.0)

    pile_fine = periodic_fbm(h, w, rng, [(72.0, 0.35), (155.0, 0.65)])
    pile_mid = periodic_fbm(h, w, rng, [(28.0, 0.55), (62.0, 0.45)])
    pile_h = np.clip(0.5 + pile_fine * 0.15 + pile_mid * 0.05, 0.18, 0.82)

    tone = (nap_cloud - 0.5) * 11.5 + pile_fine * 2.0
    img = base_rgb[None, None, :] + tone[:, :, None] * np.array([1.02, 1.00, 0.98])
    return img, pile_h, nap_cloud


def _synth_translucent_onyx(
    h: int,
    w: int,
    base_rgb: np.ndarray,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthesize luminous backlit layered alabaster / honey onyx (zero contour-map loops!).

    Returns (albedo, subtle_flat_surface_height, translucency_driver [0..1]).
    Uses domain-warped diagonal geological crystal strata + glowing milky alabaster clouds
    + sparse opaque bronze mineral veins (cleanly clipped to 0-2 in translucency.png).
    """
    ref = float(min(h, w))
    # FFT frequency anisotropy reminder: freq = hypot(fy/aniso[0], fx/aniso[1]).
    # Therefore LARGE aniso[0] + SMALL aniso[1] allows high fy & low fx -> LONG HORIZONTAL alabaster strata!
    wx = periodic_fbm(h, w, rng, [(2.0, 0.70), (5.5, 0.22), (14.0, 0.08)], aniso=(1.8, 0.65))
    wy = periodic_fbm(h, w, rng, [(2.0, 0.70), (5.5, 0.22), (14.0, 0.08)], aniso=(2.2, 0.55))
    dx = wx * (ref * 0.12)
    dy = wy * (ref * 0.085)

    # Flowing luminous horizontal alabaster / snow-onyx strata across 1200x2400mm vertical slab!
    strata_raw = periodic_fbm(h, w, rng, [(2.6, 0.52), (6.0, 0.30), (14.0, 0.13), (32.0, 0.05)], aniso=(2.6, 0.48))
    strata = _periodic_domain_warp(strata_raw, dx * 0.85, dy * 0.90)
    crystal_raw = periodic_fbm(h, w, rng, [(2.8, 0.62), (9.0, 0.26), (26.0, 0.12)], aniso=(1.4, 0.75))
    crystal = _periodic_domain_warp(crystal_raw, dx * 0.55, dy * 0.55)
    # Sparse delicate smoky-bronze mineral veins flowing along horizontal sedimentary seams
    vein_raw = _periodic_ridged_fbm(h, w, rng, [(2.6, 0.55), (7.0, 0.30), (18.0, 0.15)], aniso=(2.5, 0.52), sharpness=7.8)
    vein_warped = _periodic_domain_warp(vein_raw, dx * 1.05, dy * 1.05)
    vein_env = np.clip((0.30 - strata) * 1.25 + 0.18, 0.0, 1.0)
    opaque_vein = np.clip(vein_warped * vein_env * 1.25, 0.0, 1.0)

    frost = periodic_fbm(h, w, rng, [(52.0, 0.4), (125.0, 0.6)])

    # Dreamy luxury snow-jade & warm champagne backlit alabaster palette (NOT dark brown plywood!)
    g1 = np.clip(0.54 + 0.44 * strata + 0.22 * crystal, 0.0, 1.0)
    g2 = np.clip(0.5 + 0.35 * crystal - 0.22 * strata, 0.0, 1.0)
    cream_alabaster = np.clip(base_rgb * 1.18 + np.array([24.0, 26.0, 26.0]), 202.0, 234.0)
    champagne_jade = np.clip(base_rgb * 1.04 + np.array([8.0, 10.0, 8.0]), 162.0, 214.0)
    amber_band = np.clip(base_rgb * 0.84 + np.array([10.0, 2.0, -8.0]), 118.0, 182.0)
    bronze_vein = np.clip(base_rgb * 0.52 + np.array([-2.0, -4.0, -6.0]), 66.0, 108.0)

    t_mid = np.clip(g1 * 1.75, 0.0, 1.0)
    t_hi = np.clip((g1 - 0.42) * 1.9, 0.0, 1.0)
    img = amber_band[None, None, :] * (1.0 - t_mid[:, :, None]) + champagne_jade[None, None, :] * t_mid[:, :, None]
    img = img * (1.0 - t_hi[:, :, None]) + cream_alabaster[None, None, :] * t_hi[:, :, None]
    img += (g2 - 0.5)[:, :, None] * np.array([8.0, 10.0, 11.0])
    img = img * (1.0 - opaque_vein[:, :, None] * 0.72) + bronze_vein[None, None, :] * (opaque_vein[:, :, None] * 0.72)
    img += frost[:, :, None] * 1.5

    flat_h = np.clip(0.5 + frost * 0.03 - opaque_vein * 0.035, 0.42, 0.58)
    # Translucency: glowing milky/champagne strata bright (90..124), opaque bronze mineral veins crushed cleanly to 0..2!
    trans_drv = np.clip(np.power(np.clip(g1 - 0.22, 0.0, 1.0) / 0.78, 1.2) * 1.10 - opaque_vein * 1.65, 0.0, 1.0)
    return img, flat_h, trans_drv


def generate_procedural_albedo(
    preset: MaterialPreset,
    size: int = 1024,
    hex_color: Optional[str] = None,
    seed: int = 42,
    px_size: Optional[Tuple[int, int]] = None,
    skip_perimeter_grout: bool = False,
) -> np.ndarray:
    """Generate high-quality natively seamless architectural albedo (float64 RGB in 0..255)."""
    alb, _ = generate_procedural_surface(
        preset,
        size=size,
        hex_color=hex_color,
        seed=seed,
        px_size=px_size,
        skip_perimeter_grout=skip_perimeter_grout,
    )
    return alb


def generate_procedural_surface(
    preset: MaterialPreset,
    size: int = 1024,
    hex_color: Optional[str] = None,
    seed: int = 42,
    px_size: Optional[Tuple[int, int]] = None,
    skip_perimeter_grout: bool = False,
) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
    """Generate natively seamless architectural albedo + optional physically decoupled surface maps.

    Extras may contain:
      - 'surface_height' (float64 [0..1]): true physical surface relief decoupled from pigment color
      - 'nap_cloud' (float64 [0..1]): soft brushed velvet cloud for dual-angle reflection
      - 'solid_soft' (float64 [0..1]): optically scattered linen fiber density for opacity/translucency
      - 'trans_driver' (float64 [0..1]): onyx crystal transmission mask (veins -> 0, crystal -> 1)
    """
    rng = np.random.default_rng(seed)
    base_rgb = np.array(parse_hex_color(hex_color or preset.default_hex), dtype=np.float64)
    if px_size is not None:
        w, h = int(px_size[0]), int(px_size[1])
    else:
        h = w = int(size)
    extras: Dict[str, np.ndarray] = {}

    if preset.key in ("microcement", "latex_paint"):
        octaves = [(5.0, 0.50), (16.0, 0.30), (50.0, 0.14), (115.0, 0.06)] if preset.key == "microcement" else [(12.0, 0.25), (90.0, 0.75)]
        n1 = periodic_fbm(h, w, rng, octaves)
        wx = periodic_fbm(h, w, rng, [(3.5, 0.7), (10.0, 0.3)]) * (min(h, w) * 0.06)
        wy = periodic_fbm(h, w, rng, [(3.5, 0.7), (10.0, 0.3)]) * (min(h, w) * 0.06)
        trowel = np.tanh(_periodic_domain_warp(n1, wx, wy) * 0.80)
        amp = 11.5 if preset.key == "microcement" else 3.8
        img = base_rgb[None, None, :] + trowel[:, :, None] * np.array([amp, amp * 0.96, amp * 0.92])
        if preset.key == "microcement":
            speck = periodic_fbm(h, w, rng, [(140.0, 1.0)])
            img += speck[:, :, None] * 2.2
            extras["surface_height"] = np.clip(0.5 + trowel * 0.16 + speck * 0.05, 0.1, 0.9)
        else:
            peel = periodic_fbm(h, w, rng, [(110.0, 0.5), (185.0, 0.5)])
            extras["surface_height"] = np.clip(0.5 + peel * 0.06, 0.3, 0.7)
        return img, extras

    if preset.key == "tile_handmade_relief":
        alb, tile_h = _synth_handmade_relief_tile_face(h, w, base_rgb, rng)
        extras["surface_height"] = tile_h
        if not skip_perimeter_grout:
            grout_px = max(2, min(h, w) // 256)
            grout_mask = np.zeros((h, w), dtype=np.float64)
            grout_mask[:grout_px, :] = 1.0
            grout_mask[-grout_px:, :] = 1.0
            grout_mask[:, :grout_px] = 1.0
            grout_mask[:, -grout_px:] = 1.0
            grout_mask = fft_gaussian_blur(grout_mask, 0.85)
            grout_color = np.clip(base_rgb * 0.78, 52.0, 196.0)
            alb = alb * (1.0 - grout_mask[:, :, None]) + grout_color[None, None, :] * grout_mask[:, :, None]
            extras["surface_height"] = tile_h * (1.0 - grout_mask) + 0.08 * grout_mask
        return alb, extras

    if preset.key in ("wood_matte", "wood_semi_gloss", "wood_open_pore", "wood_veneer_smooth", "wood_lacquer", "wood_floor_plank", "wood_floor_matte"):
        # Orient wood grain along the longer physical axis (vertical for 1220x2440 sheets, horizontal for 2440x1220 / planks)
        vertical_grain = (h > w) and (preset.key in ("wood_veneer_smooth", "wood_lacquer"))
        gh, gw = (w, h) if vertical_grain else (h, w)
        y = np.linspace(0.0, 2.0 * math.pi, gh, endpoint=False)[:, None]
        x = np.linspace(0.0, 2.0 * math.pi, gw, endpoint=False)[None, :]

        if preset.key == "wood_veneer_smooth":
            # Fine modern Italian straight-grain veneer (minimal cathedral arcs, crisp gentle vertical fibers)
            warp = periodic_fbm(gh, gw, rng, [(2.5, 0.75), (7.5, 0.25)], aniso=(1.0, 8.0))
            ring_phase = 22.0 * y + 0.85 * warp + 0.12 * np.sin(2.0 * x)
            rings = np.power(0.5 + 0.5 * np.sin(ring_phase), 1.35)
            fibers = periodic_fbm(gh, gw, rng, [(24.0, 0.45), (85.0, 0.55)], aniso=(0.25, 9.0))
            tone = (rings - 0.5) * 14.0 + fibers * 5.2
            img = base_rgb[None, None, :] + tone[:, :, None] * np.array([1.04, 0.96, 0.86])
            if vertical_grain:
                img = np.transpose(img, (1, 0, 2)).copy()
            return img, extras

        if preset.key == "wood_lacquer":
            # Smooth coated/painted wood with subtle under-lacquer grain and flat physical surface
            warp = periodic_fbm(gh, gw, rng, [(3.0, 0.7), (8.0, 0.3)], aniso=(1.0, 6.0))
            ring_phase = 16.0 * y + 1.2 * warp + 0.18 * np.sin(2.0 * x)
            rings = np.power(0.5 + 0.5 * np.sin(ring_phase), 1.5)
            fibers = periodic_fbm(gh, gw, rng, [(22.0, 0.5), (70.0, 0.5)], aniso=(0.30, 7.0))
            tone = (rings - 0.5) * 18.0 + fibers * 4.5
            img = base_rgb[None, None, :] + tone[:, :, None] * np.array([1.03, 0.96, 0.88])
            if vertical_grain:
                img = np.transpose(img, (1, 0, 2)).copy()
            extras["surface_height"] = np.full((h, w), 0.5, dtype=np.float64)
            return img, extras

        if preset.key == "wood_open_pore":
            # Distinct open-pore oak/walnut with crisp dark vessel grooves
            warp = periodic_fbm(gh, gw, rng, [(3.0, 0.7), (9.0, 0.3)], aniso=(1.0, 5.0))
            ring_phase = 14.0 * y + 2.0 * warp + 0.32 * np.sin(2.0 * x)
            rings = np.power(0.5 + 0.5 * np.sin(ring_phase), 1.65)
            fibers = periodic_fbm(gh, gw, rng, [(18.0, 0.4), (70.0, 0.6)], aniso=(0.32, 6.0))
            pore_field = periodic_fbm(gh, gw, rng, [(65.0, 0.45), (130.0, 0.55)], aniso=(0.18, 5.5))
            pores = np.clip((pore_field - 0.72) * 1.45, 0.0, 1.8)
            tone = (rings - 0.5) * 24.0 + fibers * 7.5 - pores * 28.0
            img = base_rgb[None, None, :] + tone[:, :, None] * np.array([1.06, 0.95, 0.82])
            extras["pore_mask"] = np.clip(pores / 1.5, 0.0, 1.0)
            return img, extras

        if preset.key in ("wood_floor_plank", "wood_floor_matte"):
            # Multi-plank staggered wood floor with explicit physical plank_seam_mask (staggered wood planks)
            n_rows = 6 if h >= 512 else 4
            row_edges = [int(round(i * h / n_rows)) for i in range(n_rows + 1)]
            img = np.empty((h, w, 3), dtype=np.float64)
            seam_mask = np.zeros((h, w), dtype=np.float64)
            seam_px = max(2, min(h, w) // 256)
            for r_idx in range(n_rows):
                y0, y1 = row_edges[r_idx], row_edges[r_idx + 1]
                rh = y1 - y0
                plank_rng = np.random.default_rng(seed + 307 + r_idx * 53)
                # Build row plank grain
                py = np.linspace(0.0, 2.0 * math.pi, rh, endpoint=False)[:, None]
                px_arr = np.linspace(0.0, 2.0 * math.pi, w, endpoint=False)[None, :]
                pwarp = periodic_fbm(rh, w, plank_rng, [(2.0, 0.7), (6.0, 0.3)], aniso=(1.0, 6.0))
                prings = np.power(0.5 + 0.5 * np.sin(6.5 * py + 1.6 * pwarp + 0.25 * np.sin(2.0 * px_arr)), 1.55)
                pfib = periodic_fbm(rh, w, plank_rng, [(16.0, 0.45), (58.0, 0.55)], aniso=(0.35, 6.5))
                tone_shift = float(plank_rng.uniform(0.95, 1.05))
                ptone = (prings - 0.5) * 20.0 + pfib * 6.0
                row_img = base_rgb[None, None, :] * tone_shift + ptone[:, :, None] * np.array([1.05, 0.96, 0.84])
                # Staggered vertical end-joint per row
                joint_x = int(((r_idx * 0.37 + 0.21) % 1.0) * w)
                # Slight color break across end-joint
                row_img[:, joint_x:, :] *= float(plank_rng.uniform(0.96, 1.04))
                img[y0:y1, :, :] = row_img
                # Horizontal seam at y0 (periodic top/bottom)
                seam_mask[y0 : min(h, y0 + seam_px), :] = 1.0
                if y0 > 0:
                    seam_mask[max(0, y0 - max(1, seam_px // 2)) : y0, :] = 1.0
                else:
                    seam_mask[-max(1, seam_px // 2) :, :] = 1.0
                # Vertical end-joint seam
                seam_mask[y0:y1, max(0, joint_x - 1) : min(w, joint_x + max(1, seam_px - 1))] = 1.0
            seam_mask = np.clip(fft_gaussian_blur(seam_mask, 0.70) * 1.25, 0.0, 1.0)
            seam_col = np.clip(base_rgb * 0.48, 35.0, 120.0)
            img = img * (1.0 - seam_mask[:, :, None]) + seam_col[None, None, :] * seam_mask[:, :, None]
            extras["plank_seam_mask"] = seam_mask
            return img, extras

        # Standard wood_matte / wood_semi_gloss
        warp = periodic_fbm(gh, gw, rng, [(3.0, 0.7), (9.0, 0.3)], aniso=(1.0, 5.0))
        ring_phase = 14.0 * y + 2.2 * warp + 0.35 * np.sin(2.0 * x)
        rings = np.power(0.5 + 0.5 * np.sin(ring_phase), 1.6)
        fibers = periodic_fbm(gh, gw, rng, [(18.0, 0.4), (75.0, 0.6)], aniso=(0.35, 6.0))
        pores = np.clip(periodic_fbm(gh, gw, rng, [(110.0, 1.0)], aniso=(0.25, 4.5)) - 1.35, 0.0, 1.5)
        tone = (rings - 0.5) * 26.0 + fibers * 8.0 - pores * 18.0
        img = base_rgb[None, None, :] + tone[:, :, None] * np.array([1.05, 0.95, 0.82])
        return img, extras

    if preset.key in ("tile_matte", "tile_soft_gloss", "tile_glossy", "stone_marble", "sintered_stone", "tile_multiface_soft", "tile_multiface_antique"):
        is_polished = preset.key in ("tile_glossy", "tile_soft_gloss", "stone_marble", "tile_multiface_soft")
        vein_strength = 36.0 if preset.key == "stone_marble" else (28.0 if preset.key in ("tile_glossy", "tile_soft_gloss", "tile_multiface_soft") else 22.0)
        calm_ratio = 0.62 if preset.key in ("tile_glossy", "tile_soft_gloss", "tile_multiface_soft") else 0.44
        warm_v = preset.key in ("tile_matte", "sintered_stone", "tile_multiface_antique")
        img, vein_mask = _synth_flowing_marble(h, w, base_rgb, rng, vein_strength=vein_strength, calm_ratio=calm_ratio, warm_vein=warm_v)
        if preset.key == "tile_multiface_antique":
            # Rich mottled vintage stone/ceramic patina (wide reflection contrast)
            patina = periodic_fbm(h, w, rng, [(4.5, 0.45), (16.0, 0.35), (52.0, 0.20)])
            img = img + patina[:, :, None] * np.array([18.0, 16.5, 15.0])
        # CRITICAL PBR DECOUPLING: polished marble/tile veins are SUBSURFACE pigment, NOT engraved contour grooves!
        micro = periodic_fbm(h, w, rng, [(55.0, 0.35), (140.0, 0.65)])
        if is_polished:
            extras["surface_height"] = np.clip(0.5 + micro * 0.025 - vein_mask * 0.015, 0.44, 0.56)
        else:
            extras["surface_height"] = np.clip(0.5 + micro * 0.08 - vein_mask * 0.04, 0.32, 0.68)
        # Subtle perimeter grout line for single ceramic tiles (skipped when --tile-grid builds multi-face grout)
        if preset.key.startswith("tile_") and not skip_perimeter_grout:
            grout_px = max(2, min(h, w) // 256)
            grout_mask = np.zeros((h, w), dtype=np.float64)
            grout_mask[:grout_px, :] = 1.0
            grout_mask[-grout_px:, :] = 1.0
            grout_mask[:, :grout_px] = 1.0
            grout_mask[:, -grout_px:] = 1.0
            grout_mask = fft_gaussian_blur(grout_mask, 0.9)
            grout_color = np.clip(base_rgb * 0.80, 50.0, 200.0)
            img = img * (1.0 - grout_mask[:, :, None]) + grout_color[None, None, :] * grout_mask[:, :, None]
            extras["perimeter_grout"] = grout_mask
        return img, extras

    if preset.key == "fabric_boucle_chenille":
        alb, yarn_h = _synth_boucle_chenille_fabric(h, w, base_rgb, rng)
        extras["surface_height"] = yarn_h
        return alb, extras

    if preset.key == "fabric_linen":
        alb, yarn_h, _ = _synth_natural_linen_weave(h, w, base_rgb, rng, is_sheer=False)
        extras["surface_height"] = yarn_h
        return alb, extras

    if preset.key == "leather_matte":
        grain = periodic_fbm(h, w, rng, [(35.0, 0.5), (85.0, 0.5)])
        pebble = np.tanh(grain * 1.4)
        macro = periodic_fbm(h, w, rng, [(5.0, 1.0)])
        img = base_rgb[None, None, :] + pebble[:, :, None] * 9.0 + macro[:, :, None] * 4.5
        extras["surface_height"] = np.clip(0.5 + pebble * 0.25, 0.15, 0.85)
        return img, extras

    if preset.key == "metal_brushed":
        streaks = periodic_fbm(h, w, rng, [(20.0, 0.35), (90.0, 0.65)], aniso=(0.12, 8.0))
        macro = periodic_fbm(h, w, rng, [(4.0, 1.0)], aniso=(0.6, 3.0))
        img = base_rgb[None, None, :] + streaks[:, :, None] * 10.0 + macro[:, :, None] * 4.0
        return img, extras

    if preset.key == "metal_chrome":
        micro = periodic_fbm(h, w, rng, [(8.0, 0.45), (36.0, 0.35), (110.0, 0.20)], aniso=(0.6, 2.5))
        img = base_rgb[None, None, :] + micro[:, :, None] * 2.8
        return img, extras

    if preset.key == "metal_hammered":
        # Hammered antique bronze / rippled art metal with true periodic dimple curvature
        dimples = periodic_fbm(h, w, rng, [(9.0, 0.55), (22.0, 0.35), (52.0, 0.10)])
        ridge = np.tanh(dimples * 1.35)
        patina = periodic_fbm(h, w, rng, [(3.5, 0.65), (14.0, 0.35)])
        img = base_rgb[None, None, :] + ridge[:, :, None] * np.array([28.0, 22.0, 15.0]) + patina[:, :, None] * np.array([18.0, 14.0, 9.0])
        extras["surface_height"] = np.clip(0.5 + ridge * 0.28 + patina * 0.06, 0.12, 0.88)
        return img, extras

    if preset.key == "carpet":
        # Tufted/woven patterned rug with rich marled wool tufts & soft tonal relief
        tuft = periodic_fbm(h, w, rng, [(42.0, 0.35), (110.0, 0.65)])
        weave_x = periodic_fbm(h, w, rng, [(30.0, 0.5), (90.0, 0.5)], aniso=(0.45, 2.2))
        macro_pat = periodic_fbm(h, w, rng, [(3.0, 0.55), (8.5, 0.45)])
        # Subtle organic tonal banding common in architectural area rugs
        band = np.tanh(macro_pat * 1.15)
        img = base_rgb[None, None, :] + band[:, :, None] * np.array([32.0, 30.0, 27.0]) + tuft[:, :, None] * 14.0 + weave_x[:, :, None] * 8.0
        extras["surface_height"] = np.clip(0.5 + tuft * 0.18 + weave_x * 0.08, 0.20, 0.80)
        return img, extras

    if preset.key == "emissive_gradient":
        # Ultra-smooth wall-wash / luminous film gradient (warm top ~162 -> warm-white bottom ~246, grad ~0.08)
        t = np.linspace(0.0, 1.0, h)[:, None]
        # Smooth S-curve vertical transition
        smooth_t = 0.5 - 0.5 * np.cos(t * math.pi)
        top_rgb = np.clip(base_rgb * 0.72, 132.0, 185.0)
        bot_rgb = np.clip(base_rgb * 0.20 + np.array([204.0, 198.0, 190.0]), 228.0, 247.0)
        img = top_rgb[None, None, :] * (1.0 - smooth_t[:, :, None]) + bot_rgb[None, None, :] * smooth_t[:, :, None]
        # Broadcast cleanly across W (zero horizontal seam)
        img = np.broadcast_to(img, (h, w, 3)).copy()
        extras["surface_height"] = np.full((h, w), 0.5, dtype=np.float64)
        return img, extras

    if preset.key == "sheer_curtain":
        alb, yarn_h, solid_soft = _synth_natural_linen_weave(h, w, base_rgb, rng, is_sheer=True)
        extras["surface_height"] = yarn_h
        extras["solid_soft"] = solid_soft
        return alb, extras

    if preset.key == "glass_frosted":
        frost = periodic_fbm(h, w, rng, [(25.0, 0.35), (95.0, 0.65)])
        img = base_rgb[None, None, :] + frost[:, :, None] * 4.0
        extras["surface_height"] = np.clip(0.5 + frost * 0.08, 0.3, 0.7)
        return img, extras

    if preset.key == "velvet_fabric":
        img, pile_h, nap_cloud = _synth_velvet_plush(h, w, base_rgb, rng)
        extras["surface_height"] = pile_h
        extras["nap_cloud"] = nap_cloud
        return img, extras

    if preset.key == "translucent_stone":
        img, flat_h, trans_drv = _synth_translucent_onyx(h, w, base_rgb, rng)
        extras["surface_height"] = flat_h
        extras["trans_driver"] = trans_drv
        return img, extras

    if preset.key == "linen_lampshade":
        alb, yarn_h, solid_soft = _synth_natural_linen_weave(h, w, base_rgb, rng, is_sheer=False)
        extras["surface_height"] = yarn_h
        extras["solid_soft"] = solid_soft
        return alb, extras

    if preset.key == "glass_clear":
        wave = periodic_fbm(h, w, rng, [(4.0, 0.7), (14.0, 0.3)])
        img = base_rgb[None, None, :] + wave[:, :, None] * 1.5
        extras["surface_height"] = np.clip(0.5 + wave * 0.02, 0.45, 0.55)
        return img, extras

    raise ValueError(f"Unsupported procedural preset: {preset.key}")


def delight_albedo(rgb: np.ndarray, strength: float = 0.75, per_channel_flat: bool = False) -> np.ndarray:
    """Remove directional lighting ramps, chromatic casts & vignetting while preserving detail.

    Stage 1: Exact per-channel 2D linear plane detrending (kills both luminance AND warm/cool
             chromatic studio light ramps from top-to-bottom or corner-to-corner!).
    Stage 2: Reflect-padded Gaussian illumination flattening without periodic wrap bleed
             (runs per-channel when per_channel_flat=True, e.g. brushed metals, to kill curved
             chromatic reflection bands while preserving exact global metal color).
    """
    strength = float(np.clip(strength, 0.0, 1.0))
    if strength <= 1e-6:
        return rgb.copy()
    h, w = rgb.shape[:2]
    arr = rgb.astype(np.float64)

    # Stage 1: Exact per-channel 2D linear ramp a*x + b*y + c removal on [-1,1]x[-1,1]
    yy = np.linspace(-1.0, 1.0, h)[:, None]
    xx = np.linspace(-1.0, 1.0, w)[None, :]
    xx_var = max(float(np.mean(xx * xx)), 1e-6)
    yy_var = max(float(np.mean(yy * yy)), 1e-6)
    for ch in range(3):
        c_ch = arr[:, :, ch]
        c_mean = max(float(c_ch.mean()), 1e-3)
        a_val = float(np.mean(c_ch * xx)) / xx_var
        b_val = float(np.mean(c_ch * yy)) / yy_var
        plane = np.maximum(c_mean + a_val * xx + b_val * yy, c_mean * 0.35)
        plane_gain = np.clip(c_mean / plane, 0.55, 1.85)
        arr[:, :, ch] = np.clip(c_ch * (1.0 + strength * (plane_gain - 1.0)), 0.0, 255.0)

    # Stage 2: Reflect-padded Gaussian local illumination flattening
    sigma = max(12.0, min(h, w) * 0.14)
    pad = min(max(int(round(sigma * 2.0)), 16), min(h, w) - 1)
    if per_channel_flat:
        for ch in range(3):
            c_ch = arr[:, :, ch]
            c_mean2 = max(float(c_ch.mean()), 1e-3)
            padded = np.pad(c_ch, ((pad, pad), (pad, pad)), mode="reflect")
            low_ch = fft_gaussian_blur(padded, sigma)[pad : pad + h, pad : pad + w]
            safe_low = np.maximum(low_ch, c_mean2 * 0.30)
            gain = np.clip(c_mean2 / safe_low, 0.45, 2.15)
            arr[:, :, ch] = np.clip(c_ch * (1.0 + strength * (gain - 1.0)), 0.0, 255.0)
        return arr

    lum2 = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
    mean_lum2 = max(float(lum2.mean()), 1e-3)
    padded = np.pad(lum2, ((pad, pad), (pad, pad)), mode="reflect")
    low_padded = fft_gaussian_blur(padded, sigma)
    low_lum = low_padded[pad : pad + h, pad : pad + w]
    safe_low = np.maximum(low_lum, mean_lum2 * 0.30)
    gain = np.clip(mean_lum2 / safe_low, 0.45, 2.15)
    blended_gain = 1.0 + strength * (gain - 1.0)
    return np.clip(arr * blended_gain[:, :, None], 0.0, 255.0)


def _min_cut_vertical_seam(err: np.ndarray) -> np.ndarray:
    """Dynamic programming minimum-error vertical cut path through (H, band_w) cost matrix."""
    h, bw = err.shape
    dp = err.copy()
    back = np.zeros((h, bw), dtype=np.int32)
    for y in range(1, h):
        prev = dp[y - 1]
        left = np.concatenate(([np.inf], prev[:-1]))
        center = prev
        right = np.concatenate((prev[1:], [np.inf]))
        stacked = np.stack([left, center, right], axis=0)
        choice = np.argmin(stacked, axis=0)  # 0->-1, 1->0, 2->+1
        dp[y] += stacked[choice, np.arange(bw)]
        back[y] = np.arange(bw) + (choice - 1)
    path = np.zeros(h, dtype=np.int32)
    path[h - 1] = int(np.argmin(dp[h - 1]))
    for y in range(h - 2, -1, -1):
        path[y] = int(np.clip(back[y + 1, path[y + 1]], 0, bw - 1))
    return path


def _seam_cut_horizontal_pass(img: np.ndarray, overlap_ratio: float = 0.22, feather: int = 6) -> np.ndarray:
    """Make image seamlessly wrap horizontally using half-roll + Efros-Freeman min-cut."""
    h, w, _ = img.shape
    rolled = np.roll(img, shift=w // 2, axis=1)
    bw = max(16, min(w // 3, int(w * overlap_ratio)))
    x0 = (w - bw) // 2
    x1 = x0 + bw

    # Compare rolled patch (has raw seam in middle) against original center patch (continuous!)
    err = np.sum((rolled[:, x0:x1, :] - img[:, x0:x1, :]) ** 2, axis=2)
    # Encourage cut near center and smooth periodic wrap between top/bottom rows
    cols = np.arange(bw, dtype=np.float64)[None, :]
    center_bias = ((cols - (bw - 1) / 2.0) / max(bw / 2.0, 1.0)) ** 2 * (float(err.mean()) * 0.15 + 1.0)
    err = err + center_bias

    path = _min_cut_vertical_seam(err)
    # Build feathered mask: 0 uses rolled (outer boundary seamless), 1 uses img (replaces central seam)
    # Wait: we actually want to replace a strip covering the seam at w//2!
    # Left cut in [0, bw//2), right cut in [bw//2, bw) -> patch from original covers [left_cut, right_cut]!
    half = bw // 2
    left_cut = _min_cut_vertical_seam(err[:, :half])
    right_cut = half + _min_cut_vertical_seam(err[:, half:])

    xs = np.arange(bw, dtype=np.float64)[None, :]
    d_left = (xs - left_cut[:, None]) / max(float(feather), 1.0)
    d_right = (right_cut[:, None] - xs) / max(float(feather), 1.0)
    alpha = np.clip(np.minimum(d_left, d_right) + 0.5, 0.0, 1.0)
    # Smoothstep
    alpha = alpha * alpha * (3.0 - 2.0 * alpha)

    out = rolled.copy()
    out[:, x0:x1, :] = rolled[:, x0:x1, :] * (1.0 - alpha[:, :, None]) + img[:, x0:x1, :] * alpha[:, :, None]
    # Shift back so composition framing stays familiar
    return np.roll(out, shift=-(w // 2), axis=1)


def make_seamless(rgb: np.ndarray, mode: str = "min_cut") -> np.ndarray:
    """Make an RGB texture tile seamlessly in both X and Y."""
    if mode == "none":
        return rgb.copy()
    if mode == "min_cut":
        pass_x = _seam_cut_horizontal_pass(rgb)
        pass_xy = _seam_cut_horizontal_pass(np.transpose(pass_x, (1, 0, 2)))
        return np.transpose(pass_xy, (1, 0, 2))
    if mode == "plank_h":
        # Horizontal wood planks / wall panels: exact midpoint periodic cross-fade along X
        # (col 0 and col w-1 both converge to 0.5*L + 0.5*R -> zero seam!) + 3px groove blend along Y.
        h, w, _ = rgb.shape
        out = rgb.copy()
        bx = max(16, int(w * 0.08))
        # t goes smoothly from 0.5 at outer edge to 1.0 at inner edge
        t_x = (0.5 + 0.25 * (1.0 - np.cos(np.linspace(0.0, math.pi, bx))))[None, :, None]
        left = out[:, :bx, :].copy()
        right = out[:, -bx:, :].copy()
        out[:, :bx, :] = left * t_x + right[:, ::-1, :] * (1.0 - t_x)
        out[:, -bx:, :] = right * t_x[:, ::-1, :] + left[:, ::-1, :] * (1.0 - t_x[:, ::-1, :])

        by = 3
        t_y = (0.5 + 0.25 * (1.0 - np.cos(np.linspace(0.0, math.pi, by))))[:, None, None]
        top = out[:by, :, :].copy()
        bot = out[-by:, :, :].copy()
        out[:by, :, :] = top * t_y + bot[::-1, :, :] * (1.0 - t_y)
        out[-by:, :, :] = bot * t_y[::-1, :, :] + top[::-1, :, :] * (1.0 - t_y[::-1, :, :])
        return out
    if mode == "border_blend":
        # Exact midpoint periodic narrow border cross-fade preserving interior tile grid/grout
        h, w, _ = rgb.shape
        out = rgb.copy()
        bx = max(8, int(w * 0.06))
        by = max(8, int(h * 0.06))
        t_x = (0.5 + 0.25 * (1.0 - np.cos(np.linspace(0.0, math.pi, bx))))[None, :, None]
        left = out[:, :bx, :].copy()
        right = out[:, -bx:, :].copy()
        out[:, :bx, :] = left * t_x + right[:, ::-1, :] * (1.0 - t_x)
        out[:, -bx:, :] = right * t_x[:, ::-1, :] + left[:, ::-1, :] * (1.0 - t_x[:, ::-1, :])

        t_y = (0.5 + 0.25 * (1.0 - np.cos(np.linspace(0.0, math.pi, by))))[:, None, None]
        top = out[:by, :, :].copy()
        bot = out[-by:, :, :].copy()
        out[:by, :, :] = top * t_y + bot[::-1, :, :] * (1.0 - t_y)
        out[-by:, :, :] = bot * t_y[::-1, :, :] + top[::-1, :, :] * (1.0 - t_y[::-1, :, :])
        return out
    raise ValueError(f"Unknown tile mode: {mode!r}")


def calibrate_albedo(rgb: np.ndarray, preset: MaterialPreset) -> np.ndarray:
    """Constrain albedo to physically plausible sRGB PBR luminance bounds while keeping hue."""
    lo = float(preset.albedo_min_srgb)
    hi = float(preset.albedo_max_srgb)
    arr = np.clip(rgb, 0.0, 255.0)
    p1 = float(np.percentile(arr, 1.0))
    p99 = float(np.percentile(arr, 99.0))

    if p1 < lo or p99 > hi:
        # Smooth affine remap only if out of bounds, keeping local dynamic range
        src_lo = min(p1, lo)
        src_hi = max(p99, hi)
        if src_hi - src_lo > 1e-3:
            target_lo = max(lo, p1) if p1 >= lo else lo + 2.0
            target_hi = min(hi, p99) if p99 <= hi else hi - 2.0
            if target_hi <= target_lo + 4.0:
                target_lo, target_hi = lo + 2.0, hi - 2.0
            arr = (arr - p1) / max(p99 - p1, 1e-3) * (target_hi - target_lo) + target_lo
    return np.clip(arr, lo, hi)


def _periodic_sobel(gray: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Periodic Scharr/Sobel gradient with zero boundary seam."""
    tl = np.roll(np.roll(gray, 1, axis=0), 1, axis=1)
    tc = np.roll(gray, 1, axis=0)
    tr = np.roll(np.roll(gray, 1, axis=0), -1, axis=1)
    ml = np.roll(gray, 1, axis=1)
    mr = np.roll(gray, -1, axis=1)
    bl = np.roll(np.roll(gray, -1, axis=0), 1, axis=1)
    bc = np.roll(gray, -1, axis=0)
    br = np.roll(np.roll(gray, -1, axis=0), -1, axis=1)
    gx = (3.0 * tr + 10.0 * mr + 3.0 * br - 3.0 * tl - 10.0 * ml - 3.0 * bl) / 32.0
    gy = (3.0 * bl + 10.0 * bc + 3.0 * br - 3.0 * tl - 10.0 * tc - 3.0 * tr) / 32.0
    return gx, gy


def parse_tile_grid(spec: str) -> Tuple[int, int]:
    """Parse 'CxR' grid specification such as '4x4', '3x4', '2x1'."""
    m = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", spec)
    if not m:
        raise ValueError(f"Invalid --tile-grid {spec!r} (expected e.g. '4x4', '3x4', '2x1')")
    cols, rows = int(m.group(1)), int(m.group(2))
    if not (1 <= cols <= 12 and 1 <= rows <= 12):
        raise ValueError(f"--tile-grid {spec!r} out of bounds (1..12)")
    return cols, rows


def apply_multiface_tile_grid(
    rgb: np.ndarray,
    cols: int,
    rows: int,
    grout_px: Optional[int] = None,
    seed: int = 42,
    preset: Optional[MaterialPreset] = None,
    base_hex: Optional[str] = None,
    procedural_faces: bool = False,
    preserve_faces: bool = False,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
    """Assemble a multi-face tile grid (zero repeated faces) with studio razor-thin grout mask.

    When procedural_faces=True and preset is provided, every tile cell is synthesized with its
    OWN independent seed (killing 4x4 super-tile repetition completely!).
    When preserve_faces=True, keeps an already-distinct multi-face input sheet (e.g. AI-generated
    3x3 or 2x2 tile sheet) 100% intact without rolling/shuffling, and only enforces periodic
    hairline grout (including outer wrap seams) + physical grout mask for Height/Normal/AO/Gloss.
    """
    h, w, _ = rgb.shape
    rng = np.random.default_rng(seed + 713)
    out = rgb.copy() if preserve_faces else np.empty_like(rgb)
    grout = np.zeros((h, w), dtype=np.float64)
    cell_height: Optional[np.ndarray] = None
    if not preserve_faces and procedural_faces and preset is not None and preset.key in ("tile_handmade_relief", "tile_glossy", "tile_soft_gloss", "tile_matte", "tile_multiface_soft", "tile_multiface_antique"):
        cell_height = np.full((h, w), 0.5, dtype=np.float64)
    elif (not preserve_faces) and (not procedural_faces) and preset is not None and preset.key == "tile_handmade_relief":
        cell_height = np.full((h, w), 0.5, dtype=np.float64)

    g_px = max(2, int(round(min(h, w) / 480.0))) if grout_px is None else max(1, int(grout_px))
    y_edges = [int(round(i * h / rows)) for i in range(rows + 1)]
    x_edges = [int(round(j * w / cols)) for j in range(cols + 1)]
    base_rgb_vec = np.array(parse_hex_color(base_hex or preset.default_hex), dtype=np.float64) if preset else rgb.mean(axis=(0, 1))

    if not preserve_faces:
        for r in range(rows):
            y0, y1 = y_edges[r], y_edges[r + 1]
            ch = y1 - y0
            for c in range(cols):
                x0, x1 = x_edges[c], x_edges[c + 1]
                cw = x1 - x0
                face_seed = seed + 1009 + r * 97 + c * 31
                face_rng = np.random.default_rng(face_seed)

                if procedural_faces and preset is not None and preset.key == "tile_handmade_relief":
                    tile, th = _synth_handmade_relief_tile_face(ch, cw, base_rgb_vec, face_rng)
                    out[y0:y1, x0:x1, :] = np.clip(tile, 0.0, 255.0)
                    if cell_height is not None:
                        cell_height[y0:y1, x0:x1] = th
                elif procedural_faces and preset is not None and preset.key in ("tile_glossy", "tile_soft_gloss", "tile_matte", "tile_multiface_soft", "tile_multiface_antique"):
                    is_ant = preset.key in ("tile_matte", "tile_multiface_antique")
                    v_str = 22.0 if is_ant else 28.0
                    c_rat = 0.50 if is_ant else 0.72
                    tile, v_mask = _synth_flowing_marble(ch, cw, base_rgb_vec, face_rng, vein_strength=v_str, calm_ratio=c_rat, warm_vein=is_ant)
                    if preset.key == "tile_multiface_antique":
                        pat = periodic_fbm(ch, cw, face_rng, [(4.5, 0.45), (16.0, 0.35), (52.0, 0.20)])
                        tile = tile + pat[:, :, None] * np.array([18.0, 16.5, 15.0])
                    shift_amp = 0.032 if is_ant else 0.015
                    tone_shift = float(face_rng.uniform(1.0 - shift_amp, 1.0 + shift_amp))
                    out[y0:y1, x0:x1, :] = np.clip(tile * tone_shift, 0.0, 255.0)
                    if cell_height is not None:
                        micro = periodic_fbm(ch, cw, face_rng, [(55.0, 0.35), (140.0, 0.65)])
                        amp = 0.09 if is_ant else 0.02
                        cell_height[y0:y1, x0:x1] = np.clip(0.5 + micro * amp - v_mask * (0.01 if not is_ant else 0.03), 0.32, 0.68)
                else:
                    # Unique roll + flip + subtle 90deg rotation (when square) per input photo tile face
                    sy = int(rng.integers(0, h))
                    sx = int(rng.integers(0, w))
                    tile = np.roll(np.roll(rgb, sy, axis=0), sx, axis=1)[:ch, :cw, :].copy()
                    if ch == cw and rng.random() < 0.5:
                        tile = np.rot90(tile, int(rng.integers(0, 4))).copy()
                    if rng.random() < 0.5:
                        tile = tile[:, ::-1, :]
                    if rng.random() < 0.5:
                        tile = tile[::-1, :, :]
                    if preset is not None and preset.key == "tile_handmade_relief":
                        # Authentic subtle kiln firing tone + organic pillowed edge bevel on real photographed plaster!
                        tone_shift = float(rng.uniform(0.974, 1.026))
                        warm_d = float(rng.uniform(-1.8, 1.8))
                        yy_c = np.linspace(-1.0, 1.0, ch)[:, None]
                        xx_c = np.linspace(-1.0, 1.0, cw)[None, :]
                        ed = np.clip(np.minimum(1.0 - np.abs(xx_c), 1.0 - np.abs(yy_c)) / 0.14, 0.0, 1.0)
                        pillow = np.power(ed, 0.55) * 0.84 + 0.16
                        rim_pool = np.exp(-((np.minimum(1.0 - np.abs(xx_c), 1.0 - np.abs(yy_c)) - 0.08) / 0.07) ** 2)
                        tile = tile * tone_shift + np.array([warm_d, warm_d * 0.45, -warm_d * 0.55])[None, None, :]
                        tile = tile - rim_pool[:, :, None] * np.array([3.5, 4.0, 5.0])
                        if cell_height is not None:
                            lum_c = (0.2126 * tile[:, :, 0] + 0.7152 * tile[:, :, 1] + 0.0722 * tile[:, :, 2]) / 255.0
                            lum_c = (lum_c - lum_c.mean()) / max(float(lum_c.std()), 1e-4)
                            tx = float(rng.uniform(-0.04, 0.04))
                            ty = float(rng.uniform(-0.04, 0.04))
                            cell_height[y0:y1, x0:x1] = np.clip(0.66 + lum_c * 0.08 + (pillow - 1.0) * 0.42 + xx_c * tx + yy_c * ty, 0.16, 0.96)
                    else:
                        tone_shift = float(rng.uniform(0.985, 1.015))
                        tile = tile * tone_shift
                    out[y0:y1, x0:x1, :] = np.clip(tile, 0.0, 255.0)

    # Periodic razor-thin recessed grout lines (hairline ~1-2px matching commercial rectified tiles!)
    g_px = max(2, int(round(min(h, w) / 720.0))) if grout_px is None else max(1, int(grout_px))
    half_g = max(1, g_px // 2)
    for y in y_edges[:-1]:
        grout[y : min(h, y + half_g), :] = 1.0
        grout[max(0, y - half_g) : y, :] = 1.0
    grout[-half_g:, :] = 1.0
    for x in x_edges[:-1]:
        grout[:, x : min(w, x + half_g)] = 1.0
        grout[:, max(0, x - half_g) : x] = 1.0
    grout[:, -half_g:] = 1.0
    grout = np.clip(fft_gaussian_blur(grout, 0.72) * 1.25, 0.0, 1.0)

    # Same-tone subtly darkened grout (同色系微深砖缝，防硬黑网格感)
    mean_rgb = out.mean(axis=(0, 1))
    grout_factor = 0.78 if (preset and preset.key == "tile_handmade_relief") else 0.84
    grout_rgb = np.clip(mean_rgb * grout_factor, 54.0, 204.0)
    out = out * (1.0 - grout[:, :, None]) + grout_rgb[None, None, :] * grout[:, :, None]
    return out, grout, cell_height


def synth_studio_smudge(h: int, w: int, seed: int = 1042) -> np.ndarray:
    """Studio subtle smudge/roller cloud (multi-band FFT L/M/H = 58/25/17%), zero-mean unit-std."""
    rng = np.random.default_rng(seed)
    return periodic_fbm(h, w, rng, [(5.0, 0.62), (22.0, 0.25), (85.0, 0.13)])


def synth_metal_scratches(h: int, w: int, seed: int = 2042) -> np.ndarray:
    """Studio metal wear & razor-crisp multi-angle micro-scratches for brushed/aged studio metal (P1~172, P50~238, std~15.5).

    Clean bright satin plateau (~240) with razor-thin periodic hairline scratches, tiny micro-nicks,
    and ultra-subtle studio wipe marks (ZERO muddy Perlin blobs!).
    """
    rng = np.random.default_rng(seed)
    # Clean bright plateau (~0.955 = 244) with ultra-subtle wipe patina & crisp horizontal micro-brushing
    wipe = periodic_fbm(h, w, rng, [(4.0, 0.50), (16.0, 0.35), (55.0, 0.15)])
    brush_h = periodic_fbm(h, w, rng, [(60.0, 0.35), (180.0, 0.65)], aniso=(8.0, 0.12))
    wear = np.clip(0.952 + wipe * 0.016 + brush_h * 0.014, 0.84, 0.995)

    # Crisp periodic razor-thin multi-angle studio scratches + micro-speckles (zero heavy blur!)
    scratch_layer = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(scratch_layer)
    scale = min(h, w)
    # Long & medium hairline scratches
    n_long = max(90, int(round(scale * 0.14)))
    for _ in range(n_long):
        x0 = float(rng.uniform(0, w))
        y0 = float(rng.uniform(0, h))
        angle = float(rng.uniform(0, math.pi))
        length = float(rng.uniform(scale * 0.03, scale * 0.28))
        x1 = x0 + math.cos(angle) * length
        y1 = y0 + math.sin(angle) * length
        intensity = int(rng.integers(55, 195))
        lw = 1 if rng.random() < 0.88 else 2
        for ox in (-w, 0, w):
            for oy in (-h, 0, h):
                draw.line([(x0 + ox, y0 + oy), (x1 + ox, y1 + oy)], fill=intensity, width=lw)
    # Short fine micro-scuffs & pinpoint nicks
    n_short = max(160, int(round(scale * 0.25)))
    for _ in range(n_short):
        x0 = float(rng.uniform(0, w))
        y0 = float(rng.uniform(0, h))
        angle = float(rng.uniform(0, math.pi))
        length = float(rng.uniform(scale * 0.004, scale * 0.025))
        x1 = x0 + math.cos(angle) * length
        y1 = y0 + math.sin(angle) * length
        intensity = int(rng.integers(75, 225))
        for ox in (-w, 0, w):
            for oy in (-h, 0, h):
                draw.line([(x0 + ox, y0 + oy), (x1 + ox, y1 + oy)], fill=intensity, width=1)
    # Sparse tiny studio patina specks
    n_specks = max(60, int(round(scale * 0.08)))
    for _ in range(n_specks):
        cx = float(rng.uniform(0, w))
        cy = float(rng.uniform(0, h))
        rad = float(rng.uniform(0.7, 2.2))
        intensity = int(rng.integers(60, 185))
        for ox in (-w, 0, w):
            for oy in (-h, 0, h):
                draw.ellipse([cx + ox - rad, cy + oy - rad, cx + ox + rad, cy + oy + rad], fill=intensity)

    sc_arr = np.asarray(scratch_layer, dtype=np.float64) / 255.0
    # Ultra-light anti-alias (0.30px) so scratches stay razor-crisp!
    sc_arr = fft_gaussian_blur(sc_arr, 0.30)
    wear = np.clip(wear - sc_arr * 0.42, 0.28, 0.995)
    return wear


def synth_hf_micro_ripple(h: int, w: int, seed: int = 3042) -> np.ndarray:
    """Studio ultra-soft micro-noise (~251 +/- 1.4, high-frequency micro-ripple, zero low-freq wobble)."""
    rng = np.random.default_rng(seed)
    hf = periodic_fbm(h, w, rng, [(55.0, 0.22), (140.0, 0.78)])
    return np.clip((250.9 + hf * 1.4) / 255.0, 0.965, 0.998)


def synth_velvet_cloud(h: int, w: int, seed: int = 4042) -> np.ndarray:
    """Studio brushed-velvet nap cloud (soft low-frequency directional nap), normalized [0..1]."""
    rng = np.random.default_rng(seed)
    cloud = periodic_fbm(h, w, rng, [(3.5, 0.72), (12.0, 0.20), (45.0, 0.08)], aniso=(0.75, 1.6))
    return np.clip(0.5 + cloud * 0.22, 0.0, 1.0)


def generate_pbr_maps(
    albedo_rgb: np.ndarray,
    preset: MaterialPreset,
    normal_style: str = "gl",
    roughness_bias: float = 0.0,
    grout_mask: Optional[np.ndarray] = None,
    wear_strength: float = 0.0,
    surface_extras: Optional[Dict[str, np.ndarray]] = None,
) -> Dict[str, np.ndarray]:
    """Synthesize aligned periodic PBR channels from calibrated seamless albedo & optional decoupled surface maps."""
    h, w = albedo_rgb.shape[:2]
    extras = surface_extras or {}
    lum = (0.2126 * albedo_rgb[:, :, 0] + 0.7152 * albedo_rgb[:, :, 1] + 0.0722 * albedo_rgb[:, :, 2]) / 255.0

    # Multi-scale pore / grain micro-detail extraction (used when no explicit decoupled surface_height is provided)
    low = fft_gaussian_blur(lum, max(6.0, min(h, w) * 0.04))
    mid = fft_gaussian_blur(lum, 2.2)
    fine = fft_gaussian_blur(lum, 0.8)
    pore_fine = lum - mid
    pore_mid = mid - low
    height_raw = 0.45 * pore_mid + 0.55 * pore_fine
    std = max(float(height_raw.std()), 1e-4)
    lum_height_norm = np.clip(0.5 + height_raw / (std * 3.4), 0.0, 1.0)

    # Decouple physical surface relief from pigment color!
    # Critical for polished marble/onyx/glossy tile/velvet/wood so veins or JPEG noise never engrave as fake cracks.
    lum_clean = fft_gaussian_blur(lum, 1.25)
    lc_p2 = float(np.percentile(lum_clean, 2.0))
    lc_p98 = float(np.percentile(lum_clean, 98.0))
    lc_norm = np.clip((lum_clean - lc_p2) / max(lc_p98 - lc_p2, 1e-3), 0.0, 1.0)

    # Explicit or photo-detected plank seam mask for wood_floor_plank / wood_floor_matte ("面平缝深" flat plank + recessed seams)
    plank_seam_mask: Optional[np.ndarray] = None
    if preset.key in ("wood_floor_plank", "wood_floor_matte"):
        if "plank_seam_mask" in extras:
            plank_seam_mask = np.clip(extras["plank_seam_mask"].astype(np.float64), 0.0, 1.0)
        else:
            # Photo-based plank seam detector: locate narrow dark linear joints (row or col valleys)
            row_prof = lum_clean.mean(axis=1)
            row_smooth = fft_gaussian_blur(row_prof[:, None], max(6.0, h * 0.025))[:, 0]
            row_dip = np.clip((row_smooth - row_prof - 0.035) * 14.0, 0.0, 1.0)[:, None]
            col_prof = lum_clean.mean(axis=0)
            col_smooth = fft_gaussian_blur(col_prof[None, :], max(6.0, w * 0.025))[0, :]
            col_dip = np.clip((col_smooth - col_prof - 0.035) * 14.0, 0.0, 1.0)[None, :]
            # Combine only genuine dark linear plank grooves (also gate by local darkness)
            local_dark = np.clip((fft_gaussian_blur(lum_clean, 4.0) - lum_clean - 0.03) * 10.0, 0.0, 1.0)
            detected = np.clip(np.maximum(row_dip, col_dip) * 0.75 + np.maximum(row_dip, col_dip) * local_dark * 0.55, 0.0, 1.0)
            if float(detected.max()) > 0.20:
                plank_seam_mask = detected

    # Unified physical height driver for ALL wood presets (fixes SU ao.png/normal.png high-freq noise split!)
    WOOD_PRESETS = ("wood_matte", "wood_semi_gloss", "wood_open_pore", "wood_veneer_smooth", "wood_lacquer", "wood_floor_plank", "wood_floor_matte")
    if "surface_height" in extras:
        surface_h = np.clip(extras["surface_height"].astype(np.float64), 0.0, 1.0)
    elif preset.key in ("tile_glossy", "tile_soft_gloss", "tile_multiface_soft", "stone_marble", "translucent_stone", "glass_clear", "emissive_gradient"):
        surface_h = np.full((h, w), 0.5, dtype=np.float64) + 0.04 * (lum_height_norm - 0.5)
    elif preset.key == "velvet_fabric":
        surface_h = np.clip(0.5 + 0.14 * (lum_height_norm - 0.5), 0.25, 0.75)
    elif preset.key == "wood_lacquer":
        surface_h = np.full((h, w), 0.5, dtype=np.float64)
    elif preset.key == "wood_open_pore":
        # Smooth denoised wood plateau with crisp recessed pores (no JPEG speckle in normal/AO!)
        lum_p = fft_gaussian_blur(lum, 0.65)
        lp_p2, lp_p98 = float(np.percentile(lum_p, 2.0)), float(np.percentile(lum_p, 98.0))
        lp_norm = np.clip((lum_p - lp_p2) / max(lp_p98 - lp_p2, 1e-3), 0.0, 1.0)
        pore_carve = np.power(np.clip(1.0 - lp_norm, 0.0, 1.0), 1.85)
        if "pore_mask" in extras:
            pore_carve = np.clip(np.maximum(pore_carve, extras["pore_mask"].astype(np.float64) * 0.92), 0.0, 1.0)
        surface_h = np.clip(0.86 - pore_carve * 0.62, 0.18, 0.94)
    elif preset.key == "wood_floor_plank":
        # Flat plank face + recessed seams: flat plank face plateau + deep carved seam grooves
        surface_h = np.clip(0.82 + (lc_norm - 0.5) * 0.08, 0.76, 0.88)
        if plank_seam_mask is not None:
            surface_h = np.clip(surface_h * (1.0 - plank_seam_mask) + 0.12 * plank_seam_mask, 0.08, 0.90)
    elif preset.key in ("wood_veneer_smooth", "wood_floor_matte"):
        surface_h = np.clip(0.5 + (lc_norm - 0.5) * 0.26, 0.34, 0.66)
        if plank_seam_mask is not None:
            surface_h = np.clip(surface_h * (1.0 - 0.45 * plank_seam_mask) + 0.22 * (0.45 * plank_seam_mask), 0.18, 0.72)
    elif preset.key in ("wood_matte", "wood_semi_gloss"):
        # Denoised physical wood height (eliminates ao.png sd=28.7 JPEG grit bug!)
        surface_h = np.clip(0.5 + (lc_norm - 0.5) * 0.32, 0.30, 0.70)
    else:
        surface_h = lum_height_norm

    lum_sharp = np.clip(lum + 0.45 * (lum - fine), 0.0, 1.0)
    lum_p2 = float(np.percentile(lum_sharp, 2.0))
    lum_p98 = float(np.percentile(lum_sharp, 98.0))
    lum_norm = np.clip((lum_sharp - lum_p2) / max(lum_p98 - lum_p2, 1e-3), 0.0, 1.0)

    # Physically calibrated height/bump profile across interior material classes (see pbr-channel-recipes.md)
    if preset.key in ("glass_clear", "tile_glossy", "wood_lacquer", "emissive_gradient"):
        height = synth_hf_micro_ripple(h, w)
        if preset.key in ("tile_glossy", "wood_lacquer", "emissive_gradient") and grout_mask is None:
            height = np.clip(height, 0.96, 0.998)
    elif preset.key == "tile_multiface_soft":
        # Soft multiface tile: pure white tile face (255), ONLY grout carved dark!
        height = np.full((h, w), 1.0, dtype=np.float64)
    elif preset.key == "tile_multiface_antique":
        # Antique multiface tile: subtle low-relief face 229..252 (m~241) + deep dark grout!
        height = np.clip(0.898 + (0.45 * surface_h + 0.55 * lc_norm) * 0.090, 0.895, 0.992)
    elif preset.key in ("stone_marble", "tile_soft_gloss", "translucent_stone"):
        hf_base = synth_hf_micro_ripple(h, w)
        height = np.clip(0.88 * hf_base + 0.12 * (0.94 + (surface_h - 0.5) * 0.16), 0.85, 0.998)
    elif preset.key == "tile_handmade_relief":
        # Authentic handcrafted ceramic relief: broad white-ish pillow plateau (0.72..0.96) + subtle trowel undulations
        height = np.clip(0.70 + surface_h * 0.26, 0.45, 0.98)
    elif preset.key == "wood_open_pore":
        # Open-pore wood: high bright plateau 222..238 with crisp deep open pores 121..157 (P5-P95 ~157-234)
        lum_p = fft_gaussian_blur(lum, 0.55)
        lp_p2, lp_p98 = float(np.percentile(lum_p, 2.0)), float(np.percentile(lum_p, 98.0))
        lp_norm = np.clip((lum_p - lp_p2) / max(lp_p98 - lp_p2, 1e-3), 0.0, 1.0)
        pore_carve = np.power(np.clip(1.0 - lp_norm, 0.0, 1.0), 1.80)
        if "pore_mask" in extras:
            pore_carve = np.clip(np.maximum(pore_carve, extras["pore_mask"].astype(np.float64) * 0.90), 0.0, 1.0)
        height = np.clip(0.933 - pore_carve * 0.435, 0.470, 0.945)  # wood face ~224-238, pores carved ~122-160
    elif preset.key == "wood_veneer_smooth":
        # Smooth straight-grain veneer: ultra-pale silky soft grain 215..238 (zero sandpaper grit, KJL bump=3)
        height = np.clip(0.843 + lc_norm * 0.090, 0.835, 0.938)
    elif preset.key == "wood_floor_plank":
        # Regular wood floor: 90% board face strictly flat plateau 232..242 (span=10), ONLY plank seams carved 80..169!
        board_flat = np.clip(0.910 + lc_norm * 0.039, 0.908, 0.950)
        if plank_seam_mask is not None:
            height = np.clip(board_flat * (1.0 - plank_seam_mask) + 0.345 * plank_seam_mask, 0.31, 0.955)
        else:
            height = board_flat
    elif preset.key == "wood_floor_matte":
        # Matte wood floor: flat smooth 232..244 (KJL skips bump_mode=none)
        board_flat = np.clip(0.910 + lc_norm * 0.047, 0.905, 0.960)
        if plank_seam_mask is not None:
            height = np.clip(board_flat * (1.0 - 0.35 * plank_seam_mask) + 0.62 * (0.35 * plank_seam_mask), 0.55, 0.960)
        else:
            height = board_flat
    elif preset.key in ("wood_matte", "wood_semi_gloss", "tile_matte"):
        # Calibrated 1:1 to live Kujiale 高级参数调节 (凹凸强度=3):
        # Wood Reflection & Bump are BOTH ultra-pale, whisper-subtle near-white (matte: 217..237, semi-gloss: 232..247)!
        if preset.key == "wood_matte":
            height = np.clip(0.855 + lc_norm * 0.075, 0.82, 0.95)  # ultra-pale 218..237 (mean ~227, KJL bump=3)
        elif preset.key == "wood_semi_gloss":
            height = np.clip(0.915 + lc_norm * 0.055, 0.89, 0.98)  # whisper-pale 233..247 (mean ~240, KJL bump=3)
        else:
            ramp = 0.85 * lc_norm + 0.15 * surface_h
            height = np.clip(0.76 + ramp * 0.19, 0.45, 0.96)
    elif preset.key == "metal_brushed":
        metal_wear = synth_metal_scratches(h, w)
        height = np.clip(0.86 * metal_wear + 0.14 * (0.90 + (surface_h - 0.5) * 0.16), 0.22, 0.995)
    else:
        height = surface_h

    # Apply explicit multi-face tile grout carving (or single-tile perimeter grout)
    effective_grout = grout_mask if grout_mask is not None else extras.get("perimeter_grout")
    normal_driver = surface_h
    if grout_mask is not None:
        height = np.clip(height * (1.0 - grout_mask) + 0.14 * grout_mask, 0.05, 1.0)
        normal_driver = np.clip(surface_h * (1.0 - grout_mask) + 0.02 * grout_mask, 0.0, 1.0)
    elif effective_grout is not None and preset.key in ("tile_multiface_soft", "tile_multiface_antique", "tile_soft_gloss", "tile_matte"):
        height = np.clip(height * (1.0 - effective_grout) + 0.16 * effective_grout, 0.05, 1.0)
        normal_driver = np.clip(surface_h * (1.0 - effective_grout) + 0.04 * effective_grout, 0.0, 1.0)

    # Multi-scale periodic normal map (computed from TRUE physical surface_height, NOT marble pigment!)
    gx1, gy1 = _periodic_sobel(normal_driver)
    gx2, gy2 = _periodic_sobel(fft_gaussian_blur(normal_driver, 2.0))
    gx3, gy3 = _periodic_sobel(fft_gaussian_blur(normal_driver, 5.0))
    if preset.key in ("fabric_boucle_chenille", "fabric_linen", "linen_lampshade", "sheer_curtain"):
        # Emphasize crisp fine woven yarn curvature without bloated macro blobs
        gx = 0.80 * gx1 + 0.17 * gx2 + 0.03 * gx3
        gy = 0.80 * gy1 + 0.17 * gy2 + 0.03 * gy3
        strength = max(preset.normal_scale * 4.4, 0.35)
    elif preset.key == "tile_handmade_relief":
        # Crisp recessed grout bevels + soft pillow glaze undulation
        gx = 0.50 * gx1 + 0.32 * gx2 + 0.18 * gx3
        gy = 0.50 * gy1 + 0.32 * gy2 + 0.18 * gy3
        strength = max(preset.normal_scale * 5.2, 0.45)
    else:
        gx = 0.55 * gx1 + 0.30 * gx2 + 0.15 * gx3
        gy = 0.55 * gy1 + 0.30 * gy2 + 0.15 * gy3
        strength = max(preset.normal_scale * 5.0, 0.25)

    nx = -gx * strength
    ny = (gy * strength) if normal_style == "gl" else (-gy * strength)
    nz = np.ones_like(nx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx /= norm
    ny /= norm
    nz /= norm
    normal_rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=2)
    normal_u8 = np.clip(np.round(normal_rgb * 255.0), 0, 255).astype(np.uint8)

    # Roughness: linear grayscale [0=mirror, 255=matte]; smooth compressed-slope glossiness mapping
    r_lo = float(np.clip(preset.roughness_min + roughness_bias, 0.01, 0.96))
    r_hi = float(np.clip(preset.roughness_max + roughness_bias, r_lo + 0.01, 0.99))
    eff_wear = float(np.clip(wear_strength, 0.0, 1.0))
    if preset.key in ("latex_paint", "wood_lacquer"):
        # Studio subtle smudge cloud (m~159, sd~9.5, P5-P95: 142-173, ZERO wood grain correlation!)
        smudge_seed = 1042 if preset.key == "latex_paint" else 1088
        smudge_norm = np.clip(0.5 + synth_studio_smudge(h, w, seed=smudge_seed) * 0.24, 0.0, 1.0)
        rough = r_lo + (1.0 - smudge_norm) * (r_hi - r_lo)
    elif preset.key == "metal_brushed":
        scratch = synth_metal_scratches(h, w)
        # Razor-crisp scratches break specular glossiness directly (studio brushed metal physics)
        smooth_driver = np.clip(0.28 * lum_norm + 0.72 * scratch, 0.0, 1.0)
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key == "metal_hammered":
        smudge = np.clip(0.5 + synth_studio_smudge(h, w, seed=1122) * 0.22, 0.0, 1.0)
        smooth_driver = np.clip(0.50 * lum_norm + 0.30 * surface_h + 0.20 * smudge, 0.0, 1.0)
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key == "tile_handmade_relief":
        # Glazed troughs & micro-pools are slightly silkier, raised trowel texture slightly more matte
        smooth_driver = np.clip(0.55 * (1.0 - surface_h) + 0.45 * lum_norm, 0.0, 1.0)
        if eff_wear > 1e-4:
            smudge = np.clip(0.5 + synth_studio_smudge(h, w) * 0.22, 0.0, 1.0)
            smooth_driver = (1.0 - 0.35 * eff_wear) * smooth_driver + (0.35 * eff_wear) * smudge
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key in ("tile_glossy", "tile_soft_gloss", "tile_multiface_soft", "stone_marble", "translucent_stone"):
        # Clean calm glaze/polish roughness (subtle HF mineral ripple, zero dark vein scratches!)
        hf_r = (synth_hf_micro_ripple(h, w, seed=3109) - 0.984) * 18.0
        smooth_driver = np.clip(0.62 + 0.20 * (surface_h - 0.5) + hf_r, 0.0, 1.0)
        if eff_wear > 1e-4:
            smudge = np.clip(0.5 + synth_studio_smudge(h, w) * 0.22, 0.0, 1.0)
            smooth_driver = (1.0 - 0.45 * eff_wear) * smooth_driver + (0.45 * eff_wear) * smudge
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key in ("fabric_boucle_chenille", "carpet"):
        # Strictly matte upholstery/carpet: yarn crowns slightly brighter scatter, deep crevices matte
        smooth_driver = np.clip(0.35 * surface_h + 0.20 * lum_norm + 0.15, 0.0, 1.0)
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key == "linen_lampshade":
        # Full-res wide dynamic glossiness (46..203, m~115, sd~46.8)
        raw_ls = 0.30 * surface_h + 0.70 * lum_norm
        ls_p2, ls_p98 = float(np.percentile(raw_ls, 2.0)), float(np.percentile(raw_ls, 98.0))
        smooth_driver = np.clip((raw_ls - ls_p2) / max(ls_p98 - ls_p2, 1e-3), 0.0, 1.0)
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key in ("wood_veneer_smooth", "wood_floor_matte"):
        # Smooth veneer (129..146, span=17) & matte floor (107..125, span=18): tight silky denoised glossiness!
        smooth_driver = lc_norm
        if eff_wear > 1e-4:
            smudge = np.clip(0.5 + synth_studio_smudge(h, w) * 0.22, 0.0, 1.0)
            smooth_driver = (1.0 - 0.45 * eff_wear) * smooth_driver + (0.45 * eff_wear) * smudge
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
    elif preset.key == "wood_floor_plank":
        # Regular wood floor: soft satin 158..204 (m~190) on boards, matte in plank seams
        smooth_driver = np.clip(0.18 + 0.82 * lc_norm, 0.0, 1.0)
        if eff_wear > 1e-4:
            smudge = np.clip(0.5 + synth_studio_smudge(h, w) * 0.22, 0.0, 1.0)
            smooth_driver = (1.0 - 0.40 * eff_wear) * smooth_driver + (0.40 * eff_wear) * smudge
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)
        if plank_seam_mask is not None:
            rough = np.clip(rough * (1.0 - plank_seam_mask) + 0.68 * plank_seam_mask, 0.01, 0.99)
    else:
        smooth_driver = 0.85 * lum_norm + 0.15 * surface_h
        if preset.key in ("wood_matte", "wood_semi_gloss"):
            smooth_driver = np.clip(0.5 + (lc_norm - 0.5) * 0.72, 0.0, 1.0)
        if eff_wear > 1e-4:
            smudge = np.clip(0.5 + synth_studio_smudge(h, w) * 0.22, 0.0, 1.0)
            smooth_driver = (1.0 - 0.45 * eff_wear) * smooth_driver + (0.45 * eff_wear) * smudge
        rough = r_lo + (1.0 - smooth_driver) * (r_hi - r_lo)

    if grout_mask is not None:
        # Matte recessed grout line (glossiness ~40 -> roughness ~0.84) while tile face keeps its calibrated glaze!
        rough = np.clip(rough * (1.0 - grout_mask) + 0.84 * grout_mask, 0.01, 0.99)
    rough_u8 = np.clip(np.round(rough * 255.0), 0, 255).astype(np.uint8)

    # Decouple Specular-Glossiness glossiness.png from MR roughness.png on soft/matte/relief/multiface tiles:
    # In Kujiale, tile face glossiness stays pure bright 255 (overall sheen controlled by panel slider), ONLY grout drops matte (<80).
    if preset.key in ("tile_soft_gloss", "tile_matte", "tile_handmade_relief", "tile_multiface_soft", "tile_multiface_antique"):
        kjl_gloss = np.full((h, w), 255.0, dtype=np.float64)
        if effective_grout is not None:
            kjl_gloss = np.clip(255.0 * (1.0 - effective_grout) + 52.0 * effective_grout, 40.0, 255.0)
        gloss_u8 = np.clip(np.round(kjl_gloss), 0, 255).astype(np.uint8)
    else:
        gloss_u8 = (255 - rough_u8).astype(np.uint8)

    # AO: computed strictly from physical surface_height (zero fake marble contour dark lines or JPEG grit!)
    if preset.key in ("tile_glossy", "tile_soft_gloss", "tile_multiface_soft", "stone_marble", "translucent_stone", "glass_clear", "wood_lacquer", "emissive_gradient"):
        ao = np.ones((h, w), dtype=np.float64)
    elif preset.key == "velvet_fabric":
        ao = np.clip(0.95 + 0.05 * surface_h, 0.88, 1.0)
    else:
        blur_h = fft_gaussian_blur(normal_driver, max(3.5, min(h, w) * 0.010))
        crevice = np.clip((blur_h - normal_driver) * 2.8, 0.0, 1.0)
        ao = 1.0 - crevice * preset.ao_strength * 0.58
    if grout_mask is not None:
        ao = np.clip(ao * (1.0 - 0.55 * grout_mask), 0.28, 1.0)
    elif effective_grout is not None and preset.key in ("tile_multiface_soft", "tile_multiface_antique"):
        ao = np.clip(ao * (1.0 - 0.45 * effective_grout), 0.35, 1.0)
    ao_u8 = np.clip(np.round(ao * 255.0), 0, 255).astype(np.uint8)

    # Reflection & Kujiale Specular-Glossiness split (strictly matching pbr-channel-recipes.md):
    # - Mirror-glazed glossy tile (`tile_glossy`): pure high-key white glazed face (250-255), ONLY grout darkened!
    # - Soft-gloss/matte/relief/multiface tile: real grayscale luminance texture in reflection!
    if preset.key == "tile_glossy":
        refl_driver = np.clip(0.75 + 0.25 * lum_norm, 0.0, 1.0)
    elif preset.key in ("tile_soft_gloss", "tile_matte", "tile_handmade_relief", "tile_multiface_soft", "tile_multiface_antique"):
        refl_driver = np.clip(0.12 + 0.88 * lum_norm, 0.0, 1.0)
    elif preset.key == "metal_brushed":
        refl_driver = np.clip(0.35 * lum_norm + 0.65 * synth_metal_scratches(h, w), 0.0, 1.0)
    elif preset.key == "metal_hammered":
        refl_driver = np.clip(0.65 * lum_norm + 0.35 * surface_h, 0.0, 1.0)
    elif preset.key in ("fabric_boucle_chenille", "fabric_linen", "linen_lampshade", "carpet"):
        # Full-resolution wide dynamic range (re-normalized so P2..P98 spans full preset.reflection_min..max)
        raw_fr = (0.35 * surface_h + 0.65 * lum_norm) if preset.key != "carpet" else lum_norm
        fr_p2, fr_p98 = float(np.percentile(raw_fr, 2.0)), float(np.percentile(raw_fr, 98.0))
        refl_driver = np.clip((raw_fr - fr_p2) / max(fr_p98 - fr_p2, 1e-3), 0.0, 1.0)
    elif preset.key == "wood_open_pore":
        # Open-pore wood: crisp unblurred reflection 153..209 (corr +0.996 with diffuse, zero muddy blur!)
        lp2, lp98 = float(np.percentile(lum, 2.0)), float(np.percentile(lum, 98.0))
        refl_driver = np.clip((lum - lp2) / max(lp98 - lp2, 1e-3), 0.0, 1.0)
    elif preset.key in ("wood_matte", "wood_semi_gloss", "wood_veneer_smooth", "wood_floor_plank", "wood_floor_matte"):
        # Clean denoised high-key reflection map (zero JPEG grit, corr +0.995 with diffuse)
        lum_r = fft_gaussian_blur(lum, 0.85)
        lr_p2 = float(np.percentile(lum_r, 2.0))
        lr_p98 = float(np.percentile(lum_r, 98.0))
        refl_driver = np.clip((lum_r - lr_p2) / max(lr_p98 - lr_p2, 1e-3), 0.0, 1.0)
    else:
        refl_driver = 0.85 * lum_norm + 0.15 * surface_h
    refl_scalar = preset.reflection_min + (preset.reflection_max - preset.reflection_min) * refl_driver
    if preset.key == "wood_floor_plank" and plank_seam_mask is not None:
        refl_scalar = refl_scalar * (1.0 - 0.60 * plank_seam_mask) + 0.30 * (0.60 * plank_seam_mask)
    if effective_grout is not None and not preset.is_metal:
        grout_refl = 0.18 if preset.key == "tile_handmade_relief" else 0.22
        refl_scalar = refl_scalar * (1.0 - effective_grout) + grout_refl * effective_grout
    if preset.key == "metal_hammered":
        # Hammered antique metal: keep colored textured kjl_diffuse (NEVER crush to dead black!), lifted colored reflection!
        refl_rgb = np.clip(np.round(albedo_rgb * (1.12 + 0.30 * refl_driver)[:, :, None]), 0, 255).astype(np.uint8)
        kjl_diffuse_u8 = np.clip(np.round(albedo_rgb), 0, 255).astype(np.uint8)
    elif preset.is_metal:
        refl_rgb = np.clip(np.round(albedo_rgb * refl_scalar[:, :, None]), 0, 255).astype(np.uint8)
        kjl_diffuse_u8 = np.clip(np.round(albedo_rgb * 0.08), 10, 32).astype(np.uint8)
    elif preset.key == "glass_clear":
        refl_rgb = np.clip(np.round(refl_scalar * 255.0), 248, 255).astype(np.uint8)
        kjl_diffuse_u8 = np.zeros((h, w, 3), dtype=np.uint8)
    else:
        refl_rgb = np.clip(np.round(refl_scalar * 255.0), 0, 255).astype(np.uint8)
        kjl_diffuse_u8 = np.clip(np.round(albedo_rgb), 0, 255).astype(np.uint8)

    # Metallic: strictly 0 everywhere for dielectrics!
    if preset.is_metal:
        met = 0.96 + 0.04 * surface_h
        metallic_u8 = np.clip(np.round(met * 255.0), 230, 255).astype(np.uint8)
    else:
        metallic_u8 = np.zeros((h, w), dtype=np.uint8)

    # Opacity & optional specialty maps (translucency, dual-angle soft-cloud velvet reflection)
    extra_maps: Dict[str, np.ndarray] = {}
    if preset.key == "sheer_curtain":
        solid = extras.get("solid_soft", surface_h)
        s_lo = float(np.percentile(solid, 2.0))
        s_hi = float(np.percentile(solid, 98.0))
        solid_norm = np.clip((solid - s_lo) / max(s_hi - s_lo, 1e-3), 0.0, 1.0)
        # SU breathable woven opacity map (88..232)
        opacity_u8 = np.clip(np.round(88.0 + 144.0 * solid_norm), 80, 236).astype(np.uint8)
        # Full-res sheer curtain calibration: Kujiale high-key fine sheer map 231..253 (m~243, sd~6.3, zero hard holes!)
        sheer_drv = np.clip(0.55 * lum_norm + 0.45 * (1.0 - solid_norm * 0.55), 0.0, 1.0)
        sh_lo, sh_hi = float(np.percentile(sheer_drv, 2.0)), float(np.percentile(sheer_drv, 98.0))
        sheer_norm = np.clip((sheer_drv - sh_lo) / max(sh_hi - sh_lo, 1e-3), 0.0, 1.0)
        extra_maps["translucency"] = np.clip(np.round(231.0 + 22.0 * sheer_norm), 229, 254).astype(np.uint8)
    elif preset.key == "linen_lampshade":
        solid = extras.get("solid_soft", lum_norm)
        # Full-res wide dynamic lampshade range:
        # opacity P5-P95: 70..255 (m~214, sd~59), translucency P5-P95: 154..255 (m~230, sd~36.7)!
        op_drv = np.clip(0.55 * solid + 0.45 * lum_norm, 0.0, 1.0)
        op_lo, op_hi = float(np.percentile(op_drv, 2.0)), float(np.percentile(op_drv, 98.0))
        op_norm = np.clip((op_drv - op_lo) / max(op_hi - op_lo, 1e-3), 0.0, 1.0)
        tr_drv = np.clip(0.35 * (1.0 - solid * 0.40) + 0.65 * lum_norm, 0.0, 1.0)
        tr_lo, tr_hi = float(np.percentile(tr_drv, 2.0)), float(np.percentile(tr_drv, 98.0))
        tr_norm = np.clip((tr_drv - tr_lo) / max(tr_hi - tr_lo, 1e-3), 0.0, 1.0)
        # Linear ramp with opaque yarn plateau puts yarns at 255 while open pores drop cleanly to ~70 (opacity) / ~154 (translucency)
        opacity_u8 = np.clip(np.round(62.0 + 235.0 * op_norm), 62, 255).astype(np.uint8)
        extra_maps["translucency"] = np.clip(np.round(148.0 + 142.0 * tr_norm), 148, 255).astype(np.uint8)
    elif preset.key == "translucent_stone":
        # Translucent onyx calibration: opaque bronze veins clip cleanly to 0..2, milky alabaster pockets rise to 80..124!
        opacity_u8 = np.full((h, w), 255, dtype=np.uint8)
        if "trans_driver" in extras:
            crystal = np.clip(extras["trans_driver"].astype(np.float64), 0.0, 1.0)
        else:
            crystal = np.clip((lum_norm - 0.34) / 0.66, 0.0, 1.0)
        trans = np.power(crystal, 1.25) * 118.0
        extra_maps["translucency"] = np.clip(np.round(trans), 0, 128).astype(np.uint8)
    elif preset.key == "velvet_fabric":
        opacity_u8 = np.full((h, w), 255, dtype=np.uint8)
        v_cloud = extras["nap_cloud"] if "nap_cloud" in extras else (0.55 * synth_velvet_cloud(h, w) + 0.45 * lum_norm)
        extra_maps["refl_front"] = np.clip(np.round(128.0 + 19.0 * v_cloud), 120, 155).astype(np.uint8)
        extra_maps["refl_side"] = np.clip(np.round(202.0 + 33.0 * v_cloud), 195, 242).astype(np.uint8)
    elif preset.key == "glass_frosted":
        opacity_u8 = np.full((h, w), 76, dtype=np.uint8)
    elif preset.key == "glass_clear":
        opacity_u8 = np.full((h, w), 28, dtype=np.uint8)
    else:
        opacity_u8 = np.full((h, w), 255, dtype=np.uint8)

    out_maps = {
        "albedo": np.clip(np.round(albedo_rgb), 0, 255).astype(np.uint8),
        "kjl_diffuse": kjl_diffuse_u8,
        "height": np.clip(np.round(height * 255.0), 0, 255).astype(np.uint8),
        "normal": normal_u8,
        "roughness": rough_u8,
        "glossiness": gloss_u8,
        "reflection": refl_rgb,
        "opacity": opacity_u8,
        "ao": ao_u8,
        "metallic": metallic_u8,
    }
    out_maps.update(extra_maps)
    return out_maps


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def pack_skm(
    skm_path: Path,
    mat_name: str,
    maps: Dict[str, np.ndarray],
    preset: MaterialPreset,
    width_mm: int,
    height_mm: int,
    normal_style: str = "gl",
) -> None:
    """Pack an authentic SketchUp 2025 native PBR .skm archive (verified 1:1 against Trimble 2025 .skm)."""
    safe_base = sanitize_slug(mat_name, preset_key=preset.key, width_mm=width_mm, height_mm=height_mm, max_len=28)
    x_scale_in = width_mm / MM_PER_INCH
    y_scale_in = height_mm / MM_PER_INCH

    alb_img = Image.fromarray(maps["albedo"], mode="RGB")
    avg_r, avg_g, avg_b = [int(round(float(maps["albedo"][:, :, c].mean()))) for c in range(3)]
    # Verified Trimble formula: ABGR packed uint32
    avg_color = (255 << 24) | (avg_b << 16) | (avg_g << 8) | avg_r

    alb_ref = f"{safe_base}_alb_1.png"
    rgh_ref = f"{safe_base}_rgh_2.png"
    nrm_ref = f"{safe_base}_nrm_3.png"
    ao_ref = f"{safe_base}_ao_4.png"
    met_ref = f"{safe_base}_met_5.png"

    normal_map_style = "1" if normal_style == "gl" else "0"
    enable_metalness = "1" if preset.is_metal else "0"
    met_xml_line = (
        f'      <mat:metallic_texture id="5" path="{met_ref}" file_name="{safe_base}_met.png"/>\n'
        if preset.is_metal
        else ""
    )

    use_trans = "1" if preset.key in ("sheer_curtain", "glass_frosted", "glass_clear", "linen_lampshade") else "0"
    trans_val = (
        "0.52"
        if preset.key == "sheer_curtain"
        else ("0.15" if preset.key == "glass_clear" else ("0.28" if preset.key == "glass_frosted" else ("0.82" if preset.key == "linen_lampshade" else "0.5")))
    )
    escaped_name = _xml_escape(mat_name)
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
        '<materialDocument xmlns="http://sketchup.google.com/schemas/sketchup/1.0/material" '
        'xmlns:mat="http://sketchup.google.com/schemas/sketchup/1.0/material" '
        'xmlns:r="http://sketchup.google.com/schemas/1.0/references" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:schemaLocation="http://sketchup.google.com/schemas/sketchup/1.0/material '
        'http://sketchup.google.com/schemas/sketchup/1.0/material.xsd">\n'
        f'  <mat:material name="{escaped_name}" type="1" workflow="1" '
        f'colorRed="{avg_r}" colorGreen="{avg_g}" colorBlue="{avg_b}" '
        f'colorizeType="0" trans="{trans_val}" useTrans="{use_trans}" pbrPromoState="2" hasTexture="1">\n'
        f'    <mat:texture textureFilename="{safe_base}_alb.png" '
        f'xScale="{x_scale_in:.15f}" yScale="{y_scale_in:.15f}" avgColor="{avg_color}">\n'
        "      <mat:images>\n"
        f'        <mat:image id="1" path="{alb_ref}" file_name="{safe_base}_alb.png"/>\n'
        "      </mat:images>\n"
        "    </mat:texture>\n"
        f'    <mat:pbrMR xScale="{x_scale_in:.15f}" yScale="{y_scale_in:.15f}">\n'
        f"      <mat:enable_metalness>{enable_metalness}</mat:enable_metalness>\n"
        "      <mat:enable_roughness>1</mat:enable_roughness>\n"
        "      <mat:enable_normal>1</mat:enable_normal>\n"
        "      <mat:enable_occlusion>1</mat:enable_occlusion>\n"
        f"{met_xml_line}"
        f'      <mat:roughness_texture id="2" path="{rgh_ref}" file_name="{safe_base}_rgh.png"/>\n'
        f'      <mat:normal_texture id="3" path="{nrm_ref}" file_name="{safe_base}_nrm.png"/>\n'
        f'      <mat:occlusion_texture id="4" path="{ao_ref}" file_name="{safe_base}_ao.png"/>\n'
        "      <mat:metallicFactor>1</mat:metallicFactor>\n"
        "      <mat:roughnessFactor>1</mat:roughnessFactor>\n"
        f"      <mat:normalMapStyle>{normal_map_style}</mat:normalMapStyle>\n"
        f"      <mat:normalScale>{preset.normal_scale:.6f}</mat:normalScale>\n"
        f"      <mat:occlusionStrength>{preset.ao_strength:.6f}</mat:occlusionStrength>\n"
        "      <mat:baseColorFactor>4294967295</mat:baseColorFactor>\n"
        "    </mat:pbrMR>\n"
        "  </mat:material>\n"
        "</materialDocument>\n"
    )

    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc_props_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
        '<documentProperties xmlns="http://sketchup.google.com/schemas/1.0/documentproperties" '
        'xmlns:dp="http://sketchup.google.com/schemas/1.0/documentproperties" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:schemaLocation="http://sketchup.google.com/schemas/1.0/documentproperties '
        'http://sketchup.google.com/schemas/1.0/documentproperties.xsd">\n'
        f"  <dp:title>{escaped_name}</dp:title>\n"
        f"  <dp:description>{_xml_escape(preset.label_zh)} ({width_mm}x{height_mm}mm)</dp:description>\n"
        "  <dp:creator>material-forge</dp:creator>\n"
        f"  <dp:keywords>{_xml_escape(preset.key)},PBR</dp:keywords>\n"
        "  <dp:lastModifiedBy>material-forge</dp:lastModifiedBy>\n"
        "  <dp:revision>0</dp:revision>\n"
        f"  <dp:created>{now_iso}</dp:created>\n"
        f"  <dp:modified>{now_iso}</dp:modified>\n"
        "  <dp:thumbnail>doc_thumbnail.png</dp:thumbnail>\n"
        '  <dp:generator dp:name="Material" dp:version="1"/>\n'
        "</documentProperties>\n"
    )

    references_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
        '<references xmlns="http://sketchup.google.com/schemas/1.0/references" '
        'xmlns:r="http://sketchup.google.com/schemas/1.0/references" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:schemaLocation="http://sketchup.google.com/schemas/1.0/references '
        'http://sketchup.google.com/schemas/1.0/references.xsd"/>\n'
    )

    def _png_bytes(img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    thumb = fit_image_to_aspect(alb_img, 256, 256)

    with zipfile.ZipFile(skm_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("document.xml", document_xml.encode("utf-8"))
        zf.writestr("documentProperties.xml", doc_props_xml.encode("utf-8"))
        zf.writestr("references.xml", references_xml.encode("utf-8"))
        zf.writestr("doc_thumbnail.png", _png_bytes(thumb))
        zf.writestr(f"ref/{alb_ref}", _png_bytes(alb_img))
        zf.writestr(f"ref/{rgh_ref}", _png_bytes(Image.fromarray(maps["roughness"], mode="L")))
        zf.writestr(f"ref/{nrm_ref}", _png_bytes(Image.fromarray(maps["normal"], mode="RGB")))
        zf.writestr(f"ref/{ao_ref}", _png_bytes(Image.fromarray(maps["ao"], mode="L")))
        if preset.is_metal:
            zf.writestr(f"ref/{met_ref}", _png_bytes(Image.fromarray(maps["metallic"], mode="L")))


def _compute_repeat_autocorr_score(albedo_u8: np.ndarray) -> float:
    """Measure max off-origin FFT autocorrelation peak (0..1) outside central 12% lobe to quantify visual repetition."""
    gray = (0.2126 * albedo_u8[:, :, 0] + 0.7152 * albedo_u8[:, :, 1] + 0.0722 * albedo_u8[:, :, 2]).astype(np.float64)
    # Downsample to max 256 for fast spectral check
    h, w = gray.shape
    scale = max(1, max(h, w) // 256)
    g = gray[::scale, ::scale]
    g = g - g.mean()
    denom = float(np.sum(g * g))
    if denom < 1e-6:
        return 0.0
    spec = np.fft.rfft2(g)
    ac = np.fft.irfft2(spec * np.conj(spec), s=g.shape) / denom
    gh, gw = ac.shape
    yy, xx = np.mgrid[0:gh, 0:gw]
    dy = np.minimum(yy, gh - yy) / float(gh)
    dx = np.minimum(xx, gw - xx) / float(gw)
    mask = np.hypot(dy, dx) > 0.12
    return float(np.max(np.abs(ac[mask])))


def _sample_real_mm_patch(arr: np.ndarray, width_mm: int, height_mm: int, span_mm: int, out_px: int) -> np.ndarray:
    """Tile a physically sized (width_mm x height_mm) periodic map into an exact (span_mm x span_mm) square crop.

    Applies periodic Nyquist pre-filtering when minifying (>1.5 texels/pixel) so fine fabrics never show false moire.
    """
    h, w = arr.shape[:2]
    src = arr.astype(np.float64)
    step_x = (span_mm / float(width_mm)) * float(w) / float(out_px)
    step_y = (span_mm / float(height_mm)) * float(h) / float(out_px)
    step = max(step_x, step_y)
    if step > 1.5:
        src = fft_gaussian_blur(src, min(step * 0.42, min(h, w) * 0.12))
    yy, xx = np.mgrid[0:out_px, 0:out_px].astype(np.float64)
    u = ((xx + 0.5) / float(out_px)) * (span_mm / float(width_mm)) * float(w)
    v = ((yy + 0.5) / float(out_px)) * (span_mm / float(height_mm)) * float(h)
    return _periodic_sample_bilinear(src, v, u)


def _render_pbr_sphere_preview(
    maps: Dict[str, np.ndarray],
    preset: MaterialPreset,
    width_mm: int = 1000,
    height_mm: int = 1000,
    size: int = 380,
) -> Image.Image:
    """Render a physically grounded studio-lit PBR sphere preview with exact 1:1 physical aspect UV."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float64)
    nx = ((x + 0.5) / size) * 2.0 - 1.0
    ny = 1.0 - ((y + 0.5) / size) * 2.0  # +Y up
    r2 = nx * nx + ny * ny
    nz = np.sqrt(np.clip(0.90 - r2, 0.0, 1.0))
    n_len = np.maximum(np.sqrt(nx * nx + ny * ny + nz * nz), 1e-6)
    sx, sy, sz = nx / n_len, ny / n_len, nz / n_len

    # Equirectangular circumference is 2*pi horizontally vs pi vertically (exact 2:1 ratio).
    # Lock physical UV scale so square tiles stay 100% square and rectangular slabs keep true W:H aspect!
    span_u_mm = max(float(width_mm), float(height_mm)) * 2.0
    u_rep = span_u_mm / max(float(width_mm), 1.0)
    v_rep = (span_u_mm * 0.5) / max(float(height_mm), 1.0)
    u_tex = np.mod(0.5 + (np.arctan2(sx, sz) / (2.0 * math.pi)) * u_rep, 1.0)
    v_tex = np.mod(0.5 - (np.arcsin(np.clip(sy, -1.0, 1.0)) / math.pi) * v_rep, 1.0)
    alb_f = maps["albedo"].astype(np.float64) / 255.0
    rgh_f = maps["roughness"].astype(np.float64) / 255.0
    ao_f = maps["ao"].astype(np.float64) / 255.0
    nrm_f = maps["normal"].astype(np.float64) / 255.0 * 2.0 - 1.0
    met_f = maps["metallic"].astype(np.float64) / 255.0
    refl_raw = maps["reflection"].astype(np.float64) / 255.0
    refl_f = refl_raw if refl_raw.ndim == 3 else np.repeat(refl_raw[:, :, None], 3, axis=2)

    th, tw = alb_f.shape[:2]
    ys, xs = v_tex * th, u_tex * tw
    alb_s = _periodic_sample_bilinear(alb_f, ys, xs)
    # sRGB -> linear
    alb_lin = np.power(np.clip(alb_s, 0.0, 1.0), 2.2)
    rgh_s = np.clip(_periodic_sample_bilinear(rgh_f, ys, xs), 0.03, 0.99)
    ao_s = _periodic_sample_bilinear(ao_f, ys, xs)
    met_s = _periodic_sample_bilinear(met_f, ys, xs)
    refl_s = np.clip(_periodic_sample_bilinear(refl_f, ys, xs), 0.0, 1.0)
    refl_lin = np.power(refl_s, 2.2)
    tn = _periodic_sample_bilinear(nrm_f, ys, xs)

    # Tangent frame on sphere
    tx_l = np.maximum(np.hypot(sz, -sx), 1e-5)
    t_x, t_y, t_z = sz / tx_l, np.zeros_like(sx), -sx / tx_l
    b_x = sy * t_z - sz * t_y
    b_y = sz * t_x - sx * t_z
    b_z = sx * t_y - sy * t_x

    # Perturb sphere normal by tangent map
    ns_fac = min(max(preset.normal_scale * 1.6, 0.12), 0.95)
    wn_x = sx + (t_x * tn[:, :, 0] + b_x * tn[:, :, 1]) * ns_fac
    wn_y = sy + (t_y * tn[:, :, 0] + b_y * tn[:, :, 1]) * ns_fac
    wn_z = sz + (t_z * tn[:, :, 0] + b_z * tn[:, :, 1]) * ns_fac
    wn_len = np.maximum(np.sqrt(wn_x * wn_x + wn_y * wn_y + wn_z * wn_z), 1e-6)
    wn_x /= wn_len
    wn_y /= wn_len
    wn_z /= wn_len

    # Key warm studio softbox + cool sky fill + soft rim light
    lights = [
        (np.array([0.48, 0.62, 0.62]), np.array([1.0, 0.96, 0.90]) * 2.55),
        (np.array([-0.68, 0.35, 0.64]), np.array([0.82, 0.88, 1.0]) * 0.95),
        (np.array([0.0, -0.45, 0.89]), np.array([0.95, 0.92, 0.88]) * 0.35),
    ]
    ndv = np.clip(wn_z, 0.001, 1.0)
    f0 = np.where(met_s[:, :, None] > 0.5, refl_lin, 0.04)

    # Studio softbox HDRI reflection vector R = 2*(N.V)*N - V with V = (0, 0, 1)
    rx_v = 2.0 * ndv * wn_x
    ry_v = 2.0 * ndv * wn_y

    if preset.is_metal:
        # High-contrast architectural studio HDRI reflection dome for metals (crisp dark horizon + softbox strips)
        sky = np.clip(ry_v * 0.5 + 0.5, 0.0, 1.0)
        softbox_top = np.exp(-((ry_v - 0.58) / (0.14 + rgh_s * 0.38)) ** 2) * np.exp(-((rx_v + 0.12) / (0.48 + rgh_s * 0.42)) ** 2)
        softbox_side = np.exp(-((rx_v - 0.68) / (0.16 + rgh_s * 0.34)) ** 2) * np.exp(-((ry_v - 0.06) / (0.42 + rgh_s * 0.40)) ** 2)
        rim_left = np.exp(-((rx_v + 0.78) / (0.14 + rgh_s * 0.30)) ** 2) * np.exp(-((ry_v + 0.15) / (0.50 + rgh_s * 0.35)) ** 2)
        horizon_dark = np.where(np.abs(ry_v + 0.10) < 0.22, 0.10 + 0.18 * rgh_s, 0.24 + 0.32 * sky)
        env_luma = horizon_dark + softbox_top * (2.35 - 1.10 * rgh_s) + softbox_side * (1.55 - 0.65 * rgh_s) + rim_left * (0.95 - 0.35 * rgh_s)
        fresnel_m = f0 + (1.0 - f0) * np.power(1.0 - ndv, 5.0)[:, :, None] * 0.35
        color = fresnel_m * env_luma[:, :, None] * (0.86 + 0.14 * ao_s[:, :, None])
    else:
        color = alb_lin * 0.22 * ao_s[:, :, None]  # soft studio ambient dome
        refl_luma = 0.2126 * refl_s[:, :, 0] + 0.7152 * refl_s[:, :, 1] + 0.0722 * refl_s[:, :, 2]
        for ldir_raw, lcol in lights:
            ldir = ldir_raw / np.linalg.norm(ldir_raw)
            ndl = np.clip(wn_x * ldir[0] + wn_y * ldir[1] + wn_z * ldir[2], 0.0, 1.0)
            hx, hy, hz = ldir[0], ldir[1], ldir[2] + 1.0
            hl = np.maximum(np.sqrt(hx * hx + hy * hy + hz * hz), 1e-6)
            ndh = np.clip((wn_x * hx + wn_y * hy + wn_z * hz) / hl, 0.0, 1.0)
            vdh = np.clip(hz / hl, 0.0, 1.0)

            a = rgh_s * rgh_s
            a2 = a * a
            denom = (ndh * ndh * (a2 - 1.0) + 1.0)
            D = a2 / np.maximum(math.pi * denom * denom, 1e-6)
            F = f0 + (1.0 - f0) * np.power(1.0 - vdh, 5.0)
            spec_weight = (0.35 if preset.key in ("fabric_boucle_chenille", "fabric_linen", "linen_lampshade", "sheer_curtain") else 1.0)
            if preset.key == "velvet_fabric":
                spec_weight = 0.20
            kd = (1.0 - met_s[:, :, None]) * (1.0 - F * 0.65)
            diff = kd * alb_lin / math.pi
            spec = F * D[:, :, None] * 0.22 * spec_weight * refl_luma[:, :, None]
            color += (diff * ao_s[:, :, None] + spec) * lcol[None, None, :] * ndl[:, :, None]

        # Realistic studio softbox window HDRI reflections for glossy/semi-gloss dielectrics!
        # Uses true Schlick Fresnel (IOR-based F0) + sharp-to-soft window blur controlled by rgh_s + reflection.png
        if preset.key in ("tile_glossy", "tile_soft_gloss", "stone_marble", "translucent_stone", "wood_semi_gloss", "glass_clear"):
            f0_d = ((preset.ior - 1.0) / (preset.ior + 1.0)) ** 2
            fres_d = f0_d + (1.0 - f0_d) * np.power(1.0 - ndv, 5.0)
            # Crisp rectangular studio overhead window + tall side softbox (matching real V-Ray / Kujiale shader ball!)
            soft = 0.045 + rgh_s * 0.42
            w_top = (1.0 / (1.0 + np.exp(-(ry_v - 0.34) / soft))) * (1.0 / (1.0 + np.exp((ry_v - 0.78) / soft)))
            w_top *= (1.0 / (1.0 + np.exp(-(rx_v + 0.52) / soft))) * (1.0 / (1.0 + np.exp((rx_v - 0.14) / soft)))
            w_side = (1.0 / (1.0 + np.exp(-(rx_v - 0.48) / (soft * 1.1)))) * (1.0 / (1.0 + np.exp((rx_v - 0.86) / (soft * 1.1))))
            w_side *= (1.0 / (1.0 + np.exp(-(ry_v + 0.18) / (soft * 1.1)))) * (1.0 / (1.0 + np.exp((ry_v - 0.44) / (soft * 1.1))))
            sky_grad = np.clip(ry_v * 0.5 + 0.5, 0.0, 1.0) * 0.32
            gloss_gain = np.power(np.clip(1.0 - rgh_s, 0.0, 1.0), 1.4)
            env_spec = (sky_grad + w_top * 3.8 + w_side * 2.1) * fres_d * refl_luma * gloss_gain
            color += env_spec[:, :, None]

    # Velvet grazing sheen halo (uses actual refl_front vs refl_side ratio!)
    if preset.key == "velvet_fabric" and "refl_front" in maps and "refl_side" in maps:
        rf = _periodic_sample_bilinear(maps["refl_front"].astype(np.float64) / 255.0, ys, xs)
        rs = _periodic_sample_bilinear(maps["refl_side"].astype(np.float64) / 255.0, ys, xs)
        grazing = np.power(1.0 - ndv, 2.2)
        sheen_gain = (rf * (1.0 - grazing) + rs * grazing) * 0.34
        color += alb_lin * sheen_gain[:, :, None] * 1.15 * np.power(1.0 - ndv, 1.2)[:, :, None]

    # Subtle internal backlight glow for translucent onyx / linen lampshade / sheer curtain!
    if "translucency" in maps and preset.key in ("translucent_stone", "linen_lampshade", "sheer_curtain"):
        tr_s = _periodic_sample_bilinear(maps["translucency"].astype(np.float64) / 255.0, ys, xs)
        if preset.key == "translucent_stone":
            glow_tint = np.array([1.0, 0.78, 0.45])
            color += np.power(tr_s, 1.1)[:, :, None] * glow_tint[None, None, :] * 1.35
        else:
            glow_tint = np.array([1.0, 0.90, 0.74])
            core_glow = np.power(np.clip(sz, 0.0, 1.0), 0.75) * 0.55 + 0.45
            color += tr_s[:, :, None] * glow_tint[None, None, :] * (0.48 * core_glow[:, :, None])

    # Tone map (ACES-lite Reinhard) -> sRGB
    color = color / (1.0 + color * 0.55)
    srgb = np.power(np.clip(color, 0.0, 1.0), 1.0 / 2.2) * 255.0

    # Neutral studio mid-light backdrop gradient (classic material ball test cyclorama)
    bg_g = 38.0 + 28.0 * (1.0 - (y / float(size)))
    bg = np.stack([bg_g, bg_g + 1.0, bg_g + 3.0], axis=2)
    # Soft anti-aliased sphere edge + faint floor contact shadow
    alpha = np.clip((0.90 - r2) / 0.018, 0.0, 1.0)[:, :, None]
    out_arr = bg * (1.0 - alpha) + srgb * alpha
    return Image.fromarray(np.clip(np.round(out_arr), 0, 255).astype(np.uint8), mode="RGB")


def render_stress_test_3m(
    out_dir: Path,
    maps: Dict[str, np.ndarray],
    width_mm: int,
    height_mm: int,
    preset: MaterialPreset,
    tile_grid: Optional[str] = None,
) -> Tuple[Path, float]:
    """Generate true physical 3m x 3m multi-scale QA board: 3m full / 1.2m mid / 0.4m macro / lit sphere."""
    board_w, board_h = 1820, 990
    board = Image.new("RGB", (board_w, board_h), (20, 22, 26))
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default()
    hdr = 34
    pad = 16

    alb_u8 = maps["albedo"]
    # 1. Left: exact 3000mm x 3000mm real-world tile stress view
    span_3m = 900
    patch_3m = np.clip(np.round(_sample_real_mm_patch(alb_u8, width_mm, height_mm, 3000, span_3m)), 0, 255).astype(np.uint8)
    board.paste(Image.fromarray(patch_3m, mode="RGB"), (pad, hdr + pad))
    # Subtle metric ticks along bottom edge of 3m viewport (0m, 1m, 2m, 3m)
    for m_idx in range(4):
        tx = pad + int(round(m_idx * span_3m / 3.0))
        draw.line([(tx, hdr + pad + span_3m - 12), (tx, hdr + pad + span_3m)], fill=(255, 210, 110), width=2)
        lbl = f"{m_idx}m"
        draw.text((min(tx + 3, pad + span_3m - 22), hdr + pad + span_3m - 24), lbl, fill=(255, 220, 140), font=font)
    grid_note = ""
    if tile_grid:
        gc, gr = parse_tile_grid(tile_grid)
        grid_note = f"  |  {gc}x{gr} = {width_mm // gc}x{height_mm // gr} mm/tile"
    draw.text((pad, 12), f"3.0m x 3.0m FULL-SCALE STRESS TEST  (unit: {width_mm}x{height_mm} mm{grid_note})", fill=(235, 238, 244), font=font)

    # 2. Mid column: 1.2m x 1.2m mid view (top) & 0.4m x 0.4m macro closeup (bottom)
    mid_x = pad * 2 + span_3m
    box = 442
    patch_12 = np.clip(np.round(_sample_real_mm_patch(alb_u8, width_mm, height_mm, 1200, box)), 0, 255).astype(np.uint8)
    board.paste(Image.fromarray(patch_12, mode="RGB"), (mid_x, hdr + pad))
    draw.text((mid_x, 12), "MID VIEW (1.2m x 1.2m)", fill=(220, 225, 235), font=font)

    patch_04 = np.clip(np.round(_sample_real_mm_patch(alb_u8, width_mm, height_mm, 400, box)), 0, 255).astype(np.uint8)
    bot_y = hdr + pad + box + 16
    board.paste(Image.fromarray(patch_04, mode="RGB"), (mid_x, bot_y))
    draw.rectangle([mid_x + 4, bot_y + 4, mid_x + 218, bot_y + 24], fill=(18, 20, 24))
    draw.text((mid_x + 10, bot_y + 8), "MACRO CLOSE-UP (400mm x 400mm)", fill=(255, 240, 200), font=font)

    # 3. Right column: physically lit PBR sphere preview + aspect-accurate specialty channel + metric readout
    rx = mid_x + box + pad
    rw = board_w - rx - pad
    sphere = _render_pbr_sphere_preview(maps, preset, width_mm=width_mm, height_mm=height_mm, size=rw)
    board.paste(sphere, (rx, hdr + pad))
    draw.text((rx, 12), "LIT PBR SPHERE (TRUE ASPECT UV)", fill=(220, 225, 235), font=font)

    # Aspect-preserving split diagnostic panel (NEVER squish square tiles into 1:2 skinny rectangles!)
    spec_y = hdr + pad + rw + 16
    spec_h = 330

    def _split_crop_true_aspect(left_u8: np.ndarray, right_u8: np.ndarray, out_w: int, out_h: int) -> Image.Image:
        l_fit = fit_image_to_aspect(Image.fromarray(left_u8, mode="L").convert("RGB"), out_w, out_h)
        r_fit = fit_image_to_aspect(Image.fromarray(right_u8, mode="L").convert("RGB"), out_w, out_h)
        mid_c = out_w // 2
        comp = Image.new("RGB", (out_w, out_h))
        comp.paste(l_fit.crop((0, 0, mid_c, out_h)), (0, 0))
        comp.paste(r_fit.crop((mid_c, 0, out_w, out_h)), (mid_c, 0))
        ImageDraw.Draw(comp).line([(mid_c, 0), (mid_c, out_h)], fill=(255, 210, 120), width=2)
        return comp

    if "translucency" in maps:
        diag_label = "TRANSLUCENCY (BACKLIGHT MASK)"
        diag_img = fit_image_to_aspect(Image.fromarray(maps["translucency"], mode="L").convert("RGB"), rw, spec_h)
    elif "refl_front" in maps and "refl_side" in maps:
        diag_label = "VELVET DUAL-ANGLE (FRONT | SIDE)"
        diag_img = _split_crop_true_aspect(maps["refl_front"], maps["refl_side"], rw, spec_h)
    else:
        diag_label = "HEIGHT | GLOSSINESS (TRUE ASPECT)"
        diag_img = _split_crop_true_aspect(maps["height"], maps["glossiness"], rw, spec_h)
    board.paste(diag_img, (rx, spec_y))
    draw.rectangle([rx + 4, spec_y + 4, rx + 244, spec_y + 24], fill=(18, 20, 24))
    draw.text((rx + 10, spec_y + 8), diag_label, fill=(255, 230, 170), font=font)

    # Quantitative metric readout footer
    rep_score = _compute_repeat_autocorr_score(alb_u8)
    r_mean = float(maps["roughness"].mean()) / 255.0
    g_mean = float(maps["glossiness"].mean())
    alb_p1, alb_p99 = np.percentile(alb_u8, [1.0, 99.0])
    met_y = spec_y + spec_h + 12
    draw.rectangle([rx, met_y, rx + rw, board_h - 14], fill=(28, 32, 38))
    draw.text((rx + 10, met_y + 8), f"Preset: {preset.key}  |  Repeat peak: {rep_score:.3f}", fill=(170, 235, 190), font=font)
    draw.text((rx + 10, met_y + 28), f"Albedo P1-P99: {alb_p1:.0f}-{alb_p99:.0f}  |  Rgh mean: {r_mean:.2f} (Gloss {g_mean:.0f})", fill=(210, 218, 230), font=font)
    draw.text((rx + 10, met_y + 48), f"Normal std: {maps['normal'][:,:,:2].std():.1f}  |  AO min/med: {int(maps['ao'].min())}/{int(np.median(maps['ao']))}", fill=(210, 218, 230), font=font)

    out_path = out_dir / "preview_3m_stress.png"
    board.save(out_path, format="PNG")
    return out_path, rep_score


def render_previews(
    out_dir: Path,
    maps: Dict[str, np.ndarray],
    preset: Optional[MaterialPreset] = None,
) -> Tuple[Path, Path]:
    """Generate aspect-accurate 3x3 tiled inspection image and Kujiale-first 6-channel contact sheet."""
    alb = Image.fromarray(maps["albedo"], mode="RGB")
    aw, ah = alb.size
    max_tile = 320
    if aw >= ah:
        tile_w = max_tile
        tile_h = max(80, int(round(max_tile * ah / float(aw))))
    else:
        tile_h = max_tile
        tile_w = max(80, int(round(max_tile * aw / float(ah))))
    alb_small = alb.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
    grid = Image.new("RGB", (tile_w * 3, tile_h * 3))
    for r in range(3):
        for c in range(3):
            grid.paste(alb_small, (c * tile_w, r * tile_h))
    preview_3x3 = out_dir / "preview_3x3.png"
    grid.save(preview_3x3, format="PNG")

    # 2x3 Specular-Glossiness + Metallic-Roughness companion contact sheet
    cell = 320
    header = 28
    sheet = Image.new("RGB", (cell * 3, (cell + header) * 2), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    refl_mode = "RGB" if maps["reflection"].ndim == 3 else "L"
    bump_mode = preset.bump_mode if preset is not None else "bump"
    slot4 = (
        ("4. Normal [MAIN]", "normal", "RGB")
        if bump_mode == "normal"
        else ("4. Bump / Height [MAIN]", "height", "L")
    )
    slot5 = (
        ("5. Bump / Height", "height", "L")
        if bump_mode == "normal"
        else ("5. Normal [Tangent]", "normal", "RGB")
    )
    if "translucency" in maps:
        slot6 = ("6. Translucency", "translucency", "L")
    elif "opacity" in maps and int(maps["opacity"].min()) < 250:
        slot6 = ("6. Opacity", "opacity", "L")
    elif preset is not None and preset.is_metal:
        slot6 = ("6. SG Diffuse (Dark Metal)", "kjl_diffuse", "RGB")
    else:
        slot6 = ("6. Roughness [Linear]", "roughness", "L")

    order = [
        ("1. Diffuse / Albedo", "albedo", "RGB"),
        ("2. Reflection [SG]", "reflection", refl_mode),
        ("3. Glossiness [SG]", "glossiness", "L"),
        slot4,
        slot5,
        slot6,
    ]
    font = ImageFont.load_default()
    for idx, (label, key, mode) in enumerate(order):
        r, c = divmod(idx, 3)
        x = c * cell
        y = r * (cell + header)
        src_im = Image.fromarray(maps[key], mode=mode).convert("RGB")
        sw, sh = src_im.size
        # Letterbox inside cell so non-square maps (1:2, 2:3, 2:1) NEVER squish into 1:1 squares!
        scale = min(cell / float(sw), cell / float(sh))
        nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
        im = src_im.resize((nw, nh), Image.Resampling.LANCZOS)
        ox = x + (cell - nw) // 2
        oy = y + header + (cell - nh) // 2
        sheet.paste(im, (ox, oy))
        draw.rectangle([x, y, x + cell, y + header], fill=(32, 34, 40))
        draw.text((x + 10, y + 8), label, fill=(235, 235, 240), font=font)
    preview_channels = out_dir / "preview_channels.png"
    sheet.save(preview_channels, format="PNG")
    return preview_3x3, preview_channels


def generate_su_ruby_script(
    mat_name: str,
    preset: MaterialPreset,
    width_mm: int,
    height_mm: int,
    normal_style: str = "gl",
) -> str:
    """Generate a safe, single-undo, duplicate-safe SketchUp Ruby snippet (pass pbr_dir at runtime)."""
    nrm_const = "Sketchup::Material::NORMAL_STYLE_OPENGL" if normal_style == "gl" else "Sketchup::Material::NORMAL_STYLE_DIRECTX"
    safe_name = mat_name.replace("\\", "\\\\").replace('"', '\\"')
    return f'''# Safe SketchUp 2025+ PBR Material Injector (gracefully degrades on older SU)
# Usage: Replace PBR_DIR with the local path to the generated pbr/ folder, or call via SketchUp MCP eval_ruby.
require 'json'
model = Sketchup.active_model
pbr_dir = File.expand_path("pbr") # <- Set absolute path to this material's pbr/ directory
base_name = "{safe_name}"
width_in = {width_mm}.0 / 25.4
height_in = {height_mm}.0 / 25.4

model.start_operation("Import PBR Material: #{{base_name}}", true)
begin
  mats = model.materials
  final_name = base_name
  idx = 2
  while mats[final_name]
    final_name = "#{{base_name}}_#{{idx}}"
    idx += 1
  end

  mat = mats.add(final_name)
  mat.texture = File.join(pbr_dir, "albedo.png")
  mat.texture.size = [width_in, height_in]

  pbr_bound = []
  if mat.respond_to?(:roughness_texture=)
    mat.roughness_texture = File.join(pbr_dir, "roughness.png")
    mat.roughness_enabled = true if mat.respond_to?(:roughness_enabled=)
    pbr_bound << "roughness"
  end
  if mat.respond_to?(:normal_texture=)
    mat.normal_texture = File.join(pbr_dir, "normal.png")
    mat.normal_enabled = true if mat.respond_to?(:normal_enabled=)
    mat.normal_scale = {preset.normal_scale:.4f} if mat.respond_to?(:normal_scale=)
    if defined?({nrm_const}) && mat.respond_to?(:normal_style=)
      mat.normal_style = {nrm_const}
    end
    pbr_bound << "normal"
  end
  if mat.respond_to?(:ao_texture=)
    mat.ao_texture = File.join(pbr_dir, "ao.png")
    mat.ao_enabled = true if mat.respond_to?(:ao_enabled=)
    mat.ao_strength = {preset.ao_strength:.4f} if mat.respond_to?(:ao_strength=)
    pbr_bound << "ao"
  end
  if {str(preset.is_metal).lower()} && mat.respond_to?(:metallic_texture=)
    mat.metallic_texture = File.join(pbr_dir, "metallic.png")
    mat.metalness_enabled = true if mat.respond_to?(:metalness_enabled=)
    pbr_bound << "metallic"
  elsif mat.respond_to?(:metalness_enabled=)
    mat.metalness_enabled = false
  end

  model.commit_operation
  {{ ok: true, name: final_name, width_mm: {width_mm}, height_mm: {height_mm}, pbr_channels: pbr_bound }}.to_json
rescue => e
  model.abort_operation
  {{ ok: false, error: "#{{e.class}}: #{{e.message}}" }}.to_json
end
'''


def audit_material_package(
    out_dir: Path,
    skm_path: Path,
    maps: Dict[str, np.ndarray],
    preset: MaterialPreset,
    width_mm: int,
    height_mm: int,
    kujiale_filename: str,
) -> Dict[str, Any]:
    """Run all 6 quantitative hard gates and return structured pass/fail report."""
    gates: Dict[str, Dict[str, Any]] = {}

    # Gate 1: Albedo physical sRGB range & non-degenerate image
    alb = maps["albedo"].astype(np.float32)
    p1 = float(np.percentile(alb, 1.0))
    p99 = float(np.percentile(alb, 99.0))
    std_val = float(alb.std())
    lo_bound = 35.0 if preset.key == "metal_hammered" else (170.0 if preset.is_metal else 30.0)
    hi_bound = 255.0 if (preset.is_metal or preset.key == "emissive_gradient") else 240.0
    g1_ok = (not np.isnan(alb).any()) and (p1 >= lo_bound) and (p99 <= hi_bound) and (std_val > 0.5)
    gates["1_albedo_range"] = {
        "pass": g1_ok,
        "p1": round(p1, 2),
        "p99": round(p99, 2),
        "std": round(std_val, 2),
        "allowed": [lo_bound, hi_bound],
    }

    # Gate 2: Seamless wrap continuity across X and Y boundaries
    # Use P95 of interior row/col diffs too so intentional plank/tile joints on the boundary are not false positives
    row_diffs = np.abs(alb[1:, :, :] - alb[:-1, :, :]).mean(axis=(1, 2))
    col_diffs = np.abs(alb[:, 1:, :] - alb[:, :-1, :]).mean(axis=(0, 2))
    diff_x_seam = float(np.abs(alb[:, 0, :] - alb[:, -1, :]).mean())
    diff_x_inner = float(col_diffs.mean())
    diff_x_p95 = float(np.percentile(col_diffs, 95.0))
    diff_y_seam = float(np.abs(alb[0, :, :] - alb[-1, :, :]).mean())
    diff_y_inner = float(row_diffs.mean())
    diff_y_p95 = float(np.percentile(row_diffs, 95.0))
    lim_x = max(diff_x_inner * 1.5, diff_x_p95 * 1.15, diff_x_inner + 2.0, 2.5)
    lim_y = max(diff_y_inner * 1.5, diff_y_p95 * 1.15, diff_y_inner + 2.0, 2.5)
    g2_ok = (diff_x_seam <= lim_x) if preset.key == "emissive_gradient" else ((diff_x_seam <= lim_x) and (diff_y_seam <= lim_y))
    gates["2_seamless_wrap"] = {
        "pass": g2_ok,
        "x_seam": round(diff_x_seam, 3),
        "x_limit": round(lim_x, 3),
        "y_seam": round(diff_y_seam, 3),
        "y_limit": round(lim_y, 3),
    }

    # Gate 3: Real-world mm bounds + SKM XML scale round-trip <= 0.1%
    bounds_ok = (
        isinstance(width_mm, int)
        and isinstance(height_mm, int)
        and KUJIALE_MIN_MM <= width_mm <= KUJIALE_MAX_MM
        and KUJIALE_MIN_MM <= height_mm <= KUJIALE_MAX_MM
        and utf16_len(kujiale_filename) <= KUJIALE_MAX_FILENAME_UTF16
    )
    skm_x_err = 100.0
    skm_y_err = 100.0
    skm_ok = False
    skm_details: Dict[str, Any] = {}
    try:
        with zipfile.ZipFile(skm_path, "r") as zf:
            names = set(zf.namelist())
            doc_xml = zf.read("document.xml").decode("utf-8")
            props_xml = zf.read("documentProperties.xml").decode("utf-8")
            refs_xml = zf.read("references.xml").decode("utf-8")
            root = ET.fromstring(doc_xml)
            ET.fromstring(props_xml)
            ET.fromstring(refs_xml)
            ns = {"mat": "http://sketchup.google.com/schemas/sketchup/1.0/material"}
            tex = root.find(".//mat:texture", ns)
            assert tex is not None
            x_mm_read = float(tex.attrib["xScale"]) * MM_PER_INCH
            y_mm_read = float(tex.attrib["yScale"]) * MM_PER_INCH
            skm_x_err = abs(x_mm_read - width_mm) / width_mm * 100.0
            skm_y_err = abs(y_mm_read - height_mm) / height_mm * 100.0

            # Verify all referenced images and 256x256 RGB thumbnail
            thumb = Image.open(io.BytesIO(zf.read("doc_thumbnail.png")))
            thumb_ok = thumb.size == (256, 256) and thumb.mode == "RGB"
            ref_files = []
            for tag in ("mat:image", "mat:roughness_texture", "mat:normal_texture", "mat:occlusion_texture", "mat:metallic_texture"):
                for el in root.findall(f".//{tag}", ns):
                    ref_files.append(f"ref/{el.attrib['path']}")
            refs_present = all(rf in names for rf in ref_files) and len(ref_files) >= 4
            skm_ok = thumb_ok and refs_present
            skm_details = {
                "thumb_size": list(thumb.size),
                "thumb_mode": thumb.mode,
                "ref_count": len(ref_files),
                "refs_present": refs_present,
            }
    except Exception as exc:
        skm_details = {"error": str(exc)}

    g3_ok = bounds_ok and skm_x_err <= 0.1 and skm_y_err <= 0.1
    gates["3_scale_and_bounds"] = {
        "pass": g3_ok,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "skm_x_err_pct": round(skm_x_err, 5),
        "skm_y_err_pct": round(skm_y_err, 5),
        "kujiale_filename_utf16": utf16_len(kujiale_filename),
    }

    # Gate 4: PBR channel integrity (same dimensions, unit-length normals >= 99%, dielectric metallic==0)
    shapes = {k: v.shape[:2] for k, v in maps.items()}
    same_shape = len(set(shapes.values())) == 1
    nrm = maps["normal"].astype(np.float32) / 255.0 * 2.0 - 1.0
    lengths = np.sqrt(np.sum(nrm * nrm, axis=2))
    unit_ratio = float(np.mean(np.abs(lengths - 1.0) <= 0.02))
    met_max = int(maps["metallic"].max())
    met_ok = (met_max == 0) if not preset.is_metal else (met_max >= 230)
    g4_ok = same_shape and (unit_ratio >= 0.99) and met_ok
    gates["4_pbr_integrity"] = {
        "pass": g4_ok,
        "same_shape": same_shape,
        "normal_unit_pct": round(unit_ratio * 100.0, 3),
        "metallic_max": met_max,
        "is_metal": preset.is_metal,
    }

    # Gate 5: SKM container integrity
    gates["5_skm_container"] = {"pass": skm_ok, **skm_details}

    # Gate 6: Privacy & credential sanitization (no local user paths or STS secrets in outputs)
    forbidden_patterns = [
        r"[A-Za-z]:\\Users\\",
        r"/Users/",
        r"accessKeySecret",
        r"securityToken",
        r"STS\.[A-Za-z0-9]+",
        r"LTAI[A-Za-z0-9]{10,}",
    ]
    leaks: List[str] = []
    texts_to_scan: List[Tuple[str, str]] = []
    with zipfile.ZipFile(skm_path, "r") as zf:
        for xml_name in ("document.xml", "documentProperties.xml", "references.xml"):
            texts_to_scan.append((f"skm:{xml_name}", zf.read(xml_name).decode("utf-8", errors="ignore")))
    for fname in ("kujiale_upload_spec.json", "material_card.md"):
        fpath = out_dir / fname
        if fpath.exists():
            texts_to_scan.append((fname, fpath.read_text(encoding="utf-8", errors="ignore")))
    for src_name, content in texts_to_scan:
        for pat in forbidden_patterns:
            if re.search(pat, content):
                leaks.append(f"{src_name}:{pat}")
    g6_ok = len(leaks) == 0
    gates["6_privacy_sanitization"] = {"pass": g6_ok, "leaks": leaks}

    all_pass = all(g["pass"] for g in gates.values())
    return {"all_pass": all_pass, "gates": gates}


def write_material_card(
    out_dir: Path,
    mat_name: str,
    preset: MaterialPreset,
    width_mm: int,
    height_mm: int,
    size_is_default: bool,
    source_desc: str,
    normal_style: str,
    kujiale_filename: str,
    skm_name: str,
    audit_placeholder: Optional[Dict[str, Any]] = None,
) -> Path:
    size_tag = "（暂定常用值，入库前请按实物复核）" if size_is_default else "（已校准实测/指定尺寸）"
    nrm_label = "OpenGL (+Y，SketchUp 2025 / Blender / Enscape 默认)" if normal_style == "gl" else "DirectX (-Y，V-Ray/部分游戏引擎)"
    ior_str = f"{preset.ior:.2f}" if preset.ior is not None else "金属材质（启用 Metallic=1.0，无需电介质 IOR）"
    card = f"""# 材质交付参数卡 · {mat_name}

> **定位声明**：可控视觉拟真 + 真实毫米尺寸校准 + 物理色域/通道合规（无分光测色仪标定时为视觉拟真，非实验室 BRDF 实测）。

## 1. 基础档案
- **材质品类**：`{preset.key}`（{preset.label_zh}）
- **来源**：{source_desc}
- **真实物理尺寸**：`{width_mm} mm × {height_mm} mm` {size_tag}
- **法线坐标规范**：{nrm_label}
- **折射率（IOR）**：{ior_str}

## 2. SketchUp 落盘说明
- **SketchUp 2025 原生 PBR**：直接拖入或加载 `{skm_name}`（内置 Albedo / Roughness / Normal / AO{" / Metallic" if preset.is_metal else ""} 与精确英寸尺寸 `{width_mm / MM_PER_INCH:.3f} × {height_mm / MM_PER_INCH:.3f} in`）。
- **SketchUp MCP 实时注入**：使用同目录 `su_inject.rb`（单步 `Ctrl+Z` 可撤回，重名自动加后缀不覆盖原材质）。
- **V-Ray / Enscape / D5**：挂载 `pbr/` 目录下独立贴图：
  - 漫反射/底色：`pbr/albedo.png`（色彩空间 **sRGB**）
  - 粗糙度：`pbr/roughness.png`（色彩空间 **Linear / Raw**，区间 `{preset.roughness_min:.2f} - {preset.roughness_max:.2f}`）
  - 法线：`pbr/normal.png`（色彩空间 **Linear / Normal**，强度 `{preset.normal_scale:.2f}`）
  - 凹凸/置换：`pbr/height.png`（Linear，可选微调）
  - 环境光遮蔽：`pbr/ao.png`（Linear，强度 `{preset.ao_strength:.2f}`）
  - 金属度：`pbr/metallic.png`（Linear，{"金属启用 `1.0`" if preset.is_metal else "非金属严格保持 `0.0`"}）

## 3. 酷家乐入库与高级材质编辑器对照
- **CLI 自动上传素材**：`kujiale/{kujiale_filename}`（合规短文件名，长度 `{utf16_len(kujiale_filename)}/40` UTF-16）
- **`create_texture` 尺寸**：`width={width_mm}`, `length={height_mm}`（整数 mm）
- **推荐 `physicalCatId` 关键词**：`{" / ".join(preset.kujiale_physical_keywords)}`（必须从当次 `personal_upload prepare` 返回的 `physicalTextures` 实时挑选）
- **酷家乐网页端高级材质编辑器微调参考**（CLI 上传后如需精调质感，按此填写并可按需上传 `pbr/roughness.png` 与 `pbr/normal.png`）：
  - 反射率：`{preset.kujiale_reflection}`
  - 粗糙度：`{preset.kujiale_roughness}`
  - 金属度：`{preset.kujiale_metallic}`
  - 凹凸/法线强度：`{preset.kujiale_bump}`
  - 工艺提示：{preset.renderer_notes}

## 4. 视觉自检文件
- 3×3 无缝平铺验收图：`preview_3x3.png`（请肉眼排查接缝线与大面积重复斑块）
- 6 通道拼版验收图：`preview_channels.png`
"""
    if audit_placeholder is not None:
        status_str = "PASS（6/6 全部通过）" if audit_placeholder["all_pass"] else "FAIL（存在未通过项，禁止直接交付）"
        card += f"\n## 5. 六项自动硬门禁结果：{status_str}\n```json\n{json.dumps(audit_placeholder['gates'], ensure_ascii=False, indent=2)}\n```\n"
    card_path = out_dir / "material_card.md"
    card_path.write_text(card, encoding="utf-8")
    return card_path


def build_material(
    name: str,
    preset_key: str,
    out_dir: Path,
    input_path: Optional[Path] = None,
    width_mm: Optional[int] = None,
    height_mm: Optional[int] = None,
    size: int = 1024,
    tile_mode: Optional[str] = None,
    delight_strength: Optional[float] = None,
    normal_style: str = "gl",
    hex_color: Optional[str] = None,
    roughness_bias: float = 0.0,
    seed: int = 42,
    tile_grid: Optional[str] = None,
    wear_strength: float = 0.0,
    preserve_grid_faces: bool = False,
) -> Dict[str, Any]:
    if preset_key not in PRESETS:
        raise ValueError(f"Unknown preset {preset_key!r}. Available: {', '.join(sorted(PRESETS))}")
    preset = PRESETS[preset_key]

    size_is_default = (width_mm is None) or (height_mm is None)
    final_w = preset.default_width_mm if width_mm is None else width_mm
    final_h = preset.default_height_mm if height_mm is None else height_mm
    validate_kujiale_dimensions(final_w, final_h)

    if normal_style not in ("gl", "dx"):
        raise ValueError(f"normal_style must be 'gl' or 'dx', got {normal_style!r}")

    out_dir.mkdir(parents=True, exist_ok=True)
    pbr_dir = out_dir / "pbr"
    kjl_dir = out_dir / "kujiale"
    pbr_dir.mkdir(exist_ok=True)
    kjl_dir.mkdir(exist_ok=True)

    target_px_w, target_px_h = compute_target_pixel_size(final_w, final_h, max_dim=size)
    surface_extras: Dict[str, np.ndarray] = {}
    is_procedural = input_path is None
    if input_path is not None:
        raw_im = Image.open(input_path).convert("RGB")
        # Match real physical aspect ratio width_mm:height_mm without stretching (zero 1:1 squishing!)
        raw_im = fit_image_to_aspect(raw_im, target_px_w, target_px_h)
        rgb = np.asarray(raw_im, dtype=np.float64)
        eff_delight = 0.90 if delight_strength is None else delight_strength
        eff_tile = preset.default_tile_mode if tile_mode is None else tile_mode
        source_desc = f"参考图处理（{input_path.name}，{target_px_w}×{target_px_h}px 实寸等比，去光={eff_delight:.2f}，平铺={eff_tile}）"
    else:
        rgb, surface_extras = generate_procedural_surface(
            preset,
            size=size,
            hex_color=hex_color,
            seed=seed,
            px_size=(target_px_w, target_px_h),
            skip_perimeter_grout=bool(tile_grid),
        )
        eff_delight = 0.0 if delight_strength is None else delight_strength
        eff_tile = "none" if tile_mode is None else tile_mode
        source_desc = f"程序化建筑纹理生成（{target_px_w}×{target_px_h}px 实寸等比，底色={hex_color or preset.default_hex}，seed={seed}）"

    rgb = delight_albedo(rgb, strength=eff_delight, per_channel_flat=preset.is_metal)
    rgb = make_seamless(rgb, mode=eff_tile)
    grout_mask: Optional[np.ndarray] = None
    if tile_grid:
        g_cols, g_rows = parse_tile_grid(tile_grid)
        rgb, grout_mask, cell_height = apply_multiface_tile_grid(
            rgb,
            g_cols,
            g_rows,
            seed=seed,
            preset=preset,
            base_hex=hex_color,
            procedural_faces=is_procedural,
            preserve_faces=preserve_grid_faces,
        )
        if cell_height is not None:
            surface_extras["surface_height"] = cell_height
        source_desc += f"，多面砖网格={g_cols}×{g_rows}（独立多面防重复）"
    rgb = calibrate_albedo(rgb, preset)

    maps = generate_pbr_maps(
        rgb,
        preset,
        normal_style=normal_style,
        roughness_bias=roughness_bias,
        grout_mask=grout_mask,
        wear_strength=wear_strength,
        surface_extras=surface_extras,
    )

    # Save standalone PBR maps (including kjl_diffuse, glossiness & reflection for Kujiale Real-Time Editor / V-Ray)
    Image.fromarray(maps["albedo"], mode="RGB").save(pbr_dir / "albedo.png", format="PNG")
    Image.fromarray(maps["kjl_diffuse"], mode="RGB").save(pbr_dir / "kjl_diffuse.png", format="PNG")
    Image.fromarray(maps["roughness"], mode="L").save(pbr_dir / "roughness.png", format="PNG")
    Image.fromarray(maps["glossiness"], mode="L").save(pbr_dir / "glossiness.png", format="PNG")
    refl_mode = "RGB" if maps["reflection"].ndim == 3 else "L"
    Image.fromarray(maps["reflection"], mode=refl_mode).save(pbr_dir / "reflection.png", format="PNG")
    Image.fromarray(maps["normal"], mode="RGB").save(pbr_dir / "normal.png", format="PNG")
    Image.fromarray(maps["height"], mode="L").save(pbr_dir / "height.png", format="PNG")
    Image.fromarray(maps["opacity"], mode="L").save(pbr_dir / "opacity.png", format="PNG")
    Image.fromarray(maps["ao"], mode="L").save(pbr_dir / "ao.png", format="PNG")
    Image.fromarray(maps["metallic"], mode="L").save(pbr_dir / "metallic.png", format="PNG")
    for extra_key in ("translucency", "refl_front", "refl_side"):
        if extra_key in maps:
            Image.fromarray(maps[extra_key], mode="L").save(pbr_dir / f"{extra_key}.png", format="PNG")

    # Pack SketchUp 2025 native PBR .skm
    slug = sanitize_slug(name, preset_key=preset.key, width_mm=final_w, height_mm=final_h, max_len=28)
    skm_name = f"{slug}.skm"
    skm_path = out_dir / skm_name
    pack_skm(skm_path, name, maps, preset, final_w, final_h, normal_style=normal_style)

    # Save safe SketchUp Ruby injector
    ruby_path = out_dir / "su_inject.rb"
    ruby_path.write_text(
        generate_su_ruby_script(name, preset, final_w, final_h, normal_style=normal_style),
        encoding="utf-8",
    )

    # Export Kujiale upload asset (<= 40 UTF-16 chars, high-quality JPEG <= 5 MiB)
    kjl_filename = f"{slug[:32]}_kjl.jpg"
    assert utf16_len(kjl_filename) <= KUJIALE_MAX_FILENAME_UTF16
    kjl_img_path = kjl_dir / kjl_filename
    Image.fromarray(maps["albedo"], mode="RGB").save(kjl_img_path, format="JPEG", quality=94, subsampling=0)

    kjl_spec = {
        "displayName": name,
        "fileName": kjl_filename,
        "relativeAssetPath": f"kujiale/{kjl_filename}",
        "width_mm": final_w,
        "length_mm": final_h,
        "sizeIsDefault": size_is_default,
        "preset": preset.key,
        "bumpMode": preset.bump_mode,
        "kujialeChannels": list(preset.kujiale_channels),
        "kujialeBumpFile": ("pbr/normal.png" if preset.bump_mode == "normal" else ("pbr/height.png" if preset.bump_mode == "bump" else None)),
        "recommendedPhysicalCatKeywords": list(preset.kujiale_physical_keywords),
        "editorOverrides": {
            "reflection": preset.kujiale_reflection,
            "roughness": preset.kujiale_roughness,
            "metallic": preset.kujiale_metallic,
            "bump": preset.kujiale_bump,
            "ior": preset.ior,
        },
        "uploadSecurityRules": [
            "Never pass STS credentials via CLI args or files; always pipe JSON to upload_file via --params - (stdin).",
            "Preserve obfuscated productId verbatim.",
            "On uncertain write/timeout, query personal library before retrying; never blindly re-enqueue.",
        ],
    }
    (out_dir / "kujiale_upload_spec.json").write_text(
        json.dumps(kjl_spec, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Previews (3x3 raw tile + 6-channel contact sheet + real-scale 3m x 3m stress QA board with lit PBR sphere)
    preview_3x3, preview_channels = render_previews(out_dir, maps, preset=preset)
    preview_3m_stress, repeat_peak = render_stress_test_3m(out_dir, maps, final_w, final_h, preset, tile_grid=tile_grid)

    # Preliminary card then audit then final card with audit embedded
    write_material_card(
        out_dir, name, preset, final_w, final_h, size_is_default, source_desc, normal_style, kjl_filename, skm_name
    )
    audit = audit_material_package(out_dir, skm_path, maps, preset, final_w, final_h, kjl_filename)
    audit["repeat_autocorr_peak"] = round(repeat_peak, 4)
    card_path = write_material_card(
        out_dir, name, preset, final_w, final_h, size_is_default, source_desc, normal_style, kjl_filename, skm_name, audit
    )
    (out_dir / "audit_report.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": audit["all_pass"],
        "name": name,
        "preset": preset.key,
        "width_mm": final_w,
        "height_mm": final_h,
        "size_is_default": size_is_default,
        "skm": str(skm_path),
        "kujiale_asset": str(kjl_img_path),
        "preview_3x3": str(preview_3x3),
        "preview_channels": str(preview_channels),
        "preview_3m_stress": str(preview_3m_stress),
        "repeat_autocorr_peak": round(repeat_peak, 4),
        "card": str(card_path),
        "audit": audit,
    }


def _http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get_bytes(url: str, timeout: int = 45) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def expand_query_terms(query: str) -> List[str]:
    q = query.strip()
    expanded = q
    for zh, en in ZH_TO_EN_KEYWORDS.items():
        if zh in expanded:
            expanded = expanded.replace(zh, f" {en} ")
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9]+", expanded) if len(t) >= 2]
    return list(dict.fromkeys(terms))


def search_cc0_libraries(query: str, source: str = "all", limit: int = 8) -> List[Dict[str, Any]]:
    """Search CC0 studio-scanned PBR libraries (Poly Haven & ambientCG, zero API key)."""
    terms = expand_query_terms(query)
    if not terms:
        terms = [query.strip().lower()]
    results: List[Dict[str, Any]] = []

    if source in ("all", "polyhaven"):
        try:
            assets = _http_get_json("https://api.polyhaven.com/assets?t=textures", timeout=20)
            scored: List[Tuple[int, str, Dict[str, Any]]] = []
            for asset_id, meta in assets.items():
                haystack = " ".join(
                    [
                        asset_id,
                        str(meta.get("name", "")),
                        " ".join(meta.get("categories", []) or []),
                        " ".join(meta.get("tags", []) or []),
                    ]
                ).lower()
                score = sum(3 if t in asset_id.lower() else (2 if t in haystack else 0) for t in terms)
                if score > 0:
                    scored.append((score, asset_id, meta))
            scored.sort(key=lambda item: (-item[0], item[1]))
            for _, asset_id, meta in scored[:limit]:
                dims = meta.get("dimensions")
                dims_mm = (
                    [int(round(float(dims[0]))), int(round(float(dims[1])))]
                    if isinstance(dims, list) and len(dims) == 2
                    else None
                )
                results.append(
                    {
                        "source": "polyhaven",
                        "asset_id": asset_id,
                        "name": meta.get("name", asset_id),
                        "license": "CC0-1.0",
                        "dimensions_mm": dims_mm,
                        "categories": meta.get("categories", []),
                        "tags": (meta.get("tags", []) or [])[:8],
                    }
                )
        except Exception as exc:
            results.append({"source": "polyhaven", "error": str(exc)})

    if source in ("all", "ambientcg"):
        try:
            found_acg: List[Dict[str, Any]] = []
            candidate_queries = [" ".join(terms[:2])] + ([terms[0]] if len(terms) > 1 else []) + ([terms[1]] if len(terms) > 1 else [])
            for q_str in dict.fromkeys(candidate_queries):
                url = (
                    "https://ambientcg.com/api/v2/full_json?"
                    + urllib.parse.urlencode(
                        {
                            "type": "Material",
                            "q": q_str,
                            "limit": str(limit),
                            "include": "downloadData,tagData,dimensionsData",
                        }
                    )
                )
                data = _http_get_json(url, timeout=20)
                found_acg = data.get("foundAssets", [])[:limit]
                if found_acg:
                    break
            for asset in found_acg:
                dx = asset.get("dimensionX")
                dy = asset.get("dimensionY")
                dims_mm = None
                if dx and dy:
                    # ambientCG dimensions are in cm (e.g. 110 -> 1100 mm)
                    dims_mm = [int(round(float(dx) * 10)), int(round(float(dy) * 10))]
                results.append(
                    {
                        "source": "ambientcg",
                        "asset_id": asset.get("assetId"),
                        "name": asset.get("displayName") or asset.get("assetId"),
                        "license": "CC0-1.0",
                        "dimensions_mm": dims_mm,
                        "categories": [asset.get("displayCategory")] if asset.get("displayCategory") else [],
                        "tags": (asset.get("tags", []) or [])[:8],
                    }
                )
        except Exception as exc:
            results.append({"source": "ambientcg", "error": str(exc)})

    return results


def _apply_color_tint(rgb: np.ndarray, tint_hex: Optional[str], strength: float) -> np.ndarray:
    """Subtly shift albedo hue/value toward a target hex while preserving natural texture variation."""
    if not tint_hex or strength <= 1e-6:
        return rgb
    target = np.array(parse_hex_color(tint_hex), dtype=np.float64)
    mean_rgb = np.maximum(rgb.mean(axis=(0, 1)), 1.0)
    ratio = np.clip(target / mean_rgb, 0.45, 2.2)
    tinted = rgb * ratio[None, None, :]
    s = float(np.clip(strength, 0.0, 1.0))
    return np.clip(rgb * (1.0 - s) + tinted * s, 0.0, 255.0)


def _load_pil_array(raw_bytes: bytes, mode: str, target_size: Tuple[int, int]) -> np.ndarray:
    im = Image.open(io.BytesIO(raw_bytes)).convert(mode)
    im = fit_image_to_aspect(im, target_size[0], target_size[1])
    return np.asarray(im)


def fetch_and_build_cc0(
    source: str,
    asset_id: str,
    name: str,
    preset_key: str,
    out_dir: Path,
    res: str = "1k",
    width_mm: Optional[int] = None,
    height_mm: Optional[int] = None,
    normal_style: str = "gl",
    tint_hex: Optional[str] = None,
    tint_strength: float = 0.35,
) -> Dict[str, Any]:
    """Download studio-scanned CC0 PBR maps from Poly Haven or ambientCG and package for SU2025 + Kujiale."""
    if preset_key not in PRESETS:
        raise ValueError(f"Unknown preset {preset_key!r}. Available: {', '.join(sorted(PRESETS))}")
    preset = PRESETS[preset_key]
    res_lower = res.lower()
    if res_lower not in ("1k", "2k"):
        raise ValueError("res must be '1k' or '2k'")

    raw_maps: Dict[str, bytes] = {}
    scanned_dims_mm: Optional[Tuple[int, int]] = None

    if source == "polyhaven":
        meta = _http_get_json(f"https://api.polyhaven.com/info/{urllib.parse.quote(asset_id)}", timeout=20)
        dims = meta.get("dimensions")
        if isinstance(dims, list) and len(dims) == 2:
            scanned_dims_mm = (int(round(float(dims[0]))), int(round(float(dims[1]))))
        files = _http_get_json(f"https://api.polyhaven.com/files/{urllib.parse.quote(asset_id)}", timeout=20)

        def _pick_url(map_key: str, prefer_png: bool = False) -> Optional[str]:
            block = files.get(map_key, {}).get(res_lower) or files.get(map_key, {}).get("1k")
            if not isinstance(block, dict):
                return None
            fmts = ("png", "jpg") if prefer_png else ("jpg", "png")
            for fmt in fmts:
                if fmt in block and isinstance(block[fmt], dict) and block[fmt].get("url"):
                    return str(block[fmt]["url"])
            return None

        key_map = {
            "albedo": _pick_url("Diffuse") or _pick_url("col_1") or _pick_url("albedo"),
            "roughness": _pick_url("Rough"),
            "normal": _pick_url("nor_gl" if normal_style == "gl" else "nor_dx") or _pick_url("nor_gl"),
            "ao": _pick_url("AO"),
            "height": _pick_url("Displacement"),
            "metallic": _pick_url("Metal") if preset.is_metal else None,
        }
        if not key_map["albedo"]:
            raise RuntimeError(f"Poly Haven asset {asset_id!r} missing Diffuse/albedo map at {res_lower}")
        to_download = {ch: url for ch, url in key_map.items() if url}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(to_download)) as pool:
            fut_to_ch = {pool.submit(_http_get_bytes, url, 30): ch for ch, url in to_download.items()}
            for fut in concurrent.futures.as_completed(fut_to_ch):
                ch = fut_to_ch[fut]
                raw_maps[ch] = fut.result()

    elif source == "ambientcg":
        info = _http_get_json(
            "https://ambientcg.com/api/v2/full_json?"
            + urllib.parse.urlencode({"id": asset_id, "include": "downloadData,dimensionsData"}),
            timeout=20,
        )
        found = info.get("foundAssets") or []
        if not found:
            raise RuntimeError(f"ambientCG asset {asset_id!r} not found")
        asset = found[0]
        if asset.get("dimensionX") and asset.get("dimensionY"):
            scanned_dims_mm = (
                int(round(float(asset["dimensionX"]) * 10)),
                int(round(float(asset["dimensionY"]) * 10)),
            )
        dls = (
            asset.get("downloadFolders", {})
            .get("default", {})
            .get("downloadFiletypeCategories", {})
            .get("zip", {})
            .get("downloads", [])
        )
        want_attrs = [f"{res_lower.upper()}-JPG", f"{res_lower.upper()}-PNG", "1K-JPG", "1K-PNG"]
        dl_url = None
        for want in want_attrs:
            for d in dls:
                if d.get("attribute") == want and d.get("downloadLink"):
                    dl_url = str(d["downloadLink"])
                    break
            if dl_url:
                break
        if not dl_url:
            raise RuntimeError(f"ambientCG asset {asset_id!r} has no downloadable 1K/2K ZIP")
        zip_bytes = _http_get_bytes(dl_url, timeout=60)
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            for member in zf.namelist():
                lower = member.lower()
                if not (lower.endswith(".png") or lower.endswith(".jpg") or lower.endswith(".jpeg")):
                    continue
                if "_color." in lower:
                    raw_maps["albedo"] = zf.read(member)
                elif "_roughness." in lower:
                    raw_maps["roughness"] = zf.read(member)
                elif (normal_style == "gl" and "_normalgl." in lower) or (normal_style == "dx" and "_normaldx." in lower):
                    raw_maps["normal"] = zf.read(member)
                elif "_ambientocclusion." in lower:
                    raw_maps["ao"] = zf.read(member)
                elif "_displacement." in lower:
                    raw_maps["height"] = zf.read(member)
                elif "_metalness." in lower and preset.is_metal:
                    raw_maps["metallic"] = zf.read(member)
        if "albedo" not in raw_maps:
            raise RuntimeError(f"ambientCG ZIP for {asset_id!r} did not contain a Color map")
    else:
        raise ValueError(f"Unsupported CC0 source: {source!r} (expected 'polyhaven' or 'ambientcg')")

    # Resolve physical dimensions: explicit > scanned > preset default
    if width_mm is not None and height_mm is not None:
        final_w, final_h, size_is_default = width_mm, height_mm, False
    elif scanned_dims_mm is not None and KUJIALE_MIN_MM <= scanned_dims_mm[0] <= KUJIALE_MAX_MM and KUJIALE_MIN_MM <= scanned_dims_mm[1] <= KUJIALE_MAX_MM:
        final_w = width_mm if width_mm is not None else scanned_dims_mm[0]
        final_h = height_mm if height_mm is not None else scanned_dims_mm[1]
        size_is_default = False
    else:
        final_w = preset.default_width_mm if width_mm is None else width_mm
        final_h = preset.default_height_mm if height_mm is None else height_mm
        size_is_default = True
    validate_kujiale_dimensions(final_w, final_h)

    target_px = 1024 if res_lower == "1k" else 2048
    target_size = compute_target_pixel_size(final_w, final_h, max_dim=target_px)
    alb_arr = _load_pil_array(raw_maps["albedo"], "RGB", target_size).astype(np.float64)
    alb_arr = _apply_color_tint(alb_arr, tint_hex, tint_strength)
    if target_size[0] != target_size[1]:
        # Re-seal cropped non-square edges seamlessly so Gate 2 holds cleanly
        alb_arr = make_seamless(alb_arr, mode="border_blend")
    alb_arr = calibrate_albedo(alb_arr, preset)

    # Synthesize clean grain-locked Kujiale/PBR maps and guard against flat/speckled raw scanner channels!
    synth = generate_pbr_maps(alb_arr, preset, normal_style=normal_style)
    raw_rgh = _load_pil_array(raw_maps["roughness"], "L", target_size) if "roughness" in raw_maps else None
    raw_hgt = _load_pil_array(raw_maps["height"], "L", target_size) if "height" in raw_maps else None
    # Guard 1: NEVER use raw photogrammetry displacement tilt/step-halo maps for flat stone/tile bump!
    # For stone/tile/glass, combine clean 250.9+/-1.4 studio micro-ripple with scanned AO crevices (crisp grout only, zero tilt halos!).
    raw_ao = _load_pil_array(raw_maps["ao"], "L", target_size) if "ao" in raw_maps else None
    if preset.key in ("stone_marble", "tile_glossy", "tile_soft_gloss", "translucent_stone", "glass_clear"):
        base_white = synth["height"].astype(np.float64)
        if raw_ao is not None:
            ao_f = raw_ao.astype(np.float64)
            ao_med = float(np.median(ao_f))
            # Only carve true narrow grout crevices significantly darker than tile face median
            crevice = np.clip((ao_med - ao_f - 6.0) * 2.2, 0.0, 180.0)
            use_height = np.clip(np.round(base_white - crevice), 55.0, 255.0).astype(np.uint8)
        else:
            use_height = synth["height"]
    elif raw_hgt is not None and float(raw_hgt.std()) >= 6.0:
        rh_f = raw_hgt.astype(np.float64)
        hp_sigma = max(14.0, min(rh_f.shape[:2]) * 0.035)
        hf_delta = rh_f - fft_gaussian_blur(rh_f, hp_sigma)
        use_height = np.clip(np.round(238.0 + hf_delta * 1.45), 35.0, 255.0).astype(np.uint8)
    else:
        use_height = synth["height"]
    # Guard 2: reject speckled/uncorrelated scanner roughness for Kujiale glossiness -> keep grain-locked tight glossiness!
    use_rgh = raw_rgh if (raw_rgh is not None and float(raw_rgh.std()) >= 2.0) else synth["roughness"]
    maps: Dict[str, np.ndarray] = {
        "albedo": np.clip(np.round(alb_arr), 0, 255).astype(np.uint8),
        "roughness": use_rgh,
        "normal": _load_pil_array(raw_maps["normal"], "RGB", target_size) if "normal" in raw_maps else synth["normal"],
        "height": use_height,
        "ao": _load_pil_array(raw_maps["ao"], "L", target_size) if "ao" in raw_maps else synth["ao"],
        "metallic": (
            _load_pil_array(raw_maps["metallic"], "L", target_size)
            if (preset.is_metal and "metallic" in raw_maps)
            else synth["metallic"]
        ),
    }
    # Re-normalize scanned normal map so unit-length gate passes cleanly even after resize/JPEG compression
    nrm_f = maps["normal"].astype(np.float64) / 255.0 * 2.0 - 1.0
    nrm_len = np.maximum(np.sqrt(np.sum(nrm_f * nrm_f, axis=2, keepdims=True)), 1e-6)
    maps["normal"] = np.clip(np.round((nrm_f / nrm_len * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)

    out_dir.mkdir(parents=True, exist_ok=True)
    pbr_dir = out_dir / "pbr"
    kjl_dir = out_dir / "kujiale"
    pbr_dir.mkdir(exist_ok=True)
    kjl_dir.mkdir(exist_ok=True)

    maps["kjl_diffuse"] = synth["kjl_diffuse"]
    # Always use clean grain-locked tight glossiness for Kujiale (prevents scanner speckle noise!)
    maps["glossiness"] = synth["glossiness"]
    maps["reflection"] = synth["reflection"]
    maps["opacity"] = synth["opacity"]
    for extra_key in ("translucency", "refl_front", "refl_side"):
        if extra_key in synth:
            maps[extra_key] = synth[extra_key]
    for ch, mode in (("albedo", "RGB"), ("kjl_diffuse", "RGB"), ("roughness", "L"), ("glossiness", "L"), ("normal", "RGB"), ("height", "L"), ("opacity", "L"), ("ao", "L"), ("metallic", "L")):
        Image.fromarray(maps[ch], mode=mode).save(pbr_dir / f"{ch}.png", format="PNG")
    refl_mode = "RGB" if maps["reflection"].ndim == 3 else "L"
    Image.fromarray(maps["reflection"], mode=refl_mode).save(pbr_dir / "reflection.png", format="PNG")
    for extra_key in ("translucency", "refl_front", "refl_side"):
        if extra_key in maps:
            Image.fromarray(maps[extra_key], mode="L").save(pbr_dir / f"{extra_key}.png", format="PNG")

    slug = sanitize_slug(name, preset_key=preset.key, width_mm=final_w, height_mm=final_h, max_len=28)
    skm_name = f"{slug}.skm"
    skm_path = out_dir / skm_name
    pack_skm(skm_path, name, maps, preset, final_w, final_h, normal_style=normal_style)

    (out_dir / "su_inject.rb").write_text(
        generate_su_ruby_script(name, preset, final_w, final_h, normal_style=normal_style),
        encoding="utf-8",
    )

    kjl_filename = f"{slug[:32]}_kjl.jpg"
    kjl_img_path = kjl_dir / kjl_filename
    Image.fromarray(maps["albedo"], mode="RGB").save(kjl_img_path, format="JPEG", quality=94, subsampling=0)

    scanned_channels = sorted(raw_maps.keys())
    kjl_spec = {
        "displayName": name,
        "fileName": kjl_filename,
        "relativeAssetPath": f"kujiale/{kjl_filename}",
        "width_mm": final_w,
        "length_mm": final_h,
        "sizeIsDefault": size_is_default,
        "preset": preset.key,
        "bumpMode": preset.bump_mode,
        "kujialeChannels": list(preset.kujiale_channels),
        "kujialeBumpFile": ("pbr/normal.png" if preset.bump_mode == "normal" else ("pbr/height.png" if preset.bump_mode == "bump" else None)),
        "openSourceAttribution": {
            "source": source,
            "assetId": asset_id,
            "license": "CC0-1.0 Public Domain",
            "scannedChannels": scanned_channels,
        },
        "recommendedPhysicalCatKeywords": list(preset.kujiale_physical_keywords),
        "editorOverrides": {
            "reflection": preset.kujiale_reflection,
            "roughness": preset.kujiale_roughness,
            "metallic": preset.kujiale_metallic,
            "bump": preset.kujiale_bump,
            "ior": preset.ior,
        },
        "uploadSecurityRules": [
            "Never pass STS credentials via CLI args or files; always pipe JSON to upload_file via --params - (stdin).",
            "Preserve obfuscated productId verbatim.",
            "On uncertain write/timeout, query personal library before retrying; never blindly re-enqueue.",
        ],
    }
    (out_dir / "kujiale_upload_spec.json").write_text(json.dumps(kjl_spec, ensure_ascii=False, indent=2), encoding="utf-8")

    preview_3x3, preview_channels = render_previews(out_dir, maps, preset=preset)
    source_desc = (
        f"开源实扫 PBR 直采（{source}:{asset_id}，许可 CC0-1.0 免费商用，"
        f"原生实扫通道={','.join(scanned_channels)}）"
    )
    write_material_card(
        out_dir, name, preset, final_w, final_h, size_is_default, source_desc, normal_style, kjl_filename, skm_name
    )
    audit = audit_material_package(out_dir, skm_path, maps, preset, final_w, final_h, kjl_filename)
    card_path = write_material_card(
        out_dir, name, preset, final_w, final_h, size_is_default, source_desc, normal_style, kjl_filename, skm_name, audit
    )
    (out_dir / "audit_report.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": audit["all_pass"],
        "name": name,
        "source": f"{source}:{asset_id}",
        "license": "CC0-1.0",
        "scanned_channels": scanned_channels,
        "preset": preset.key,
        "width_mm": final_w,
        "height_mm": final_h,
        "size_is_default": size_is_default,
        "skm": str(skm_path),
        "kujiale_asset": str(kjl_img_path),
        "preview_3x3": str(preview_3x3),
        "preview_channels": str(preview_channels),
        "card": str(card_path),
        "audit": audit,
    }


def _flatten_kjl_categories(items: Any) -> List[Dict[str, Any]]:
    flat: List[Dict[str, Any]] = []
    if not isinstance(items, list):
        return flat
    for it in items:
        if isinstance(it, dict):
            flat.append(it)
            for child_key in ("children", "subCategories", "items"):
                if isinstance(it.get(child_key), list):
                    flat.extend(_flatten_kjl_categories(it[child_key]))
    return flat


def _pick_kjl_category(flat: List[Dict[str, Any]], keywords: List[str]) -> Tuple[Optional[str], str]:
    for kw in keywords:
        for item in flat:
            nm = str(item.get("name") or item.get("label") or item.get("catName") or "")
            cid = item.get("id") or item.get("value") or item.get("physicalCatId") or item.get("prodCatId") or item.get("catId")
            if kw and kw in nm and cid is not None:
                return str(cid), nm
    for item in flat:
        cid = item.get("id") or item.get("value") or item.get("physicalCatId") or item.get("prodCatId") or item.get("catId")
        if cid is not None:
            return str(cid), str(item.get("name") or item.get("label") or item.get("catName") or "")
    return None, ""


def _run_kjl_cli(args: List[str], stdin_obj: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cli_bin = "kjl-cli.cmd" if os.name == "nt" else "kjl-cli"
    inp = json.dumps(stdin_obj, ensure_ascii=False).encode("utf-8") if stdin_obj is not None else None
    proc = subprocess.run([cli_bin] + args, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    err = proc.stderr.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        raise RuntimeError(f"kjl-cli exited {proc.returncode}: {out[:300]} {err[:200]}".strip())
    return json.loads(out)


def _unwrap_kjl_tool_data(resp: Dict[str, Any]) -> Dict[str, Any]:
    """Unwrap kjl-cli nested envelope: outer.data -> tool.data -> payload.data."""
    cur: Any = resp
    for _ in range(3):
        if isinstance(cur, dict) and isinstance(cur.get("data"), dict):
            cur = cur["data"]
        else:
            break
    return cur if isinstance(cur, dict) else {}


def upload_to_kujiale(
    material_dir: Path,
    force: bool = False,
    runner: Any = _run_kjl_cli,
) -> Dict[str, Any]:
    """One-click background upload to Kujiale personal texture library via kjl-cli.

    Security & idempotency guarantees:
      - Never prints, logs, or writes STS temporary credentials to disk or CLI args (stdin --params - only).
      - Refuses duplicate upload if kujiale_receipt.json already has a productId (unless force=True).
      - Preserves obfuscated productId verbatim.
    """
    spec_path = material_dir / "kujiale_upload_spec.json"
    if not spec_path.exists():
        raise FileNotFoundError(f"Missing {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    validate_kujiale_dimensions(int(spec["width_mm"]), int(spec["length_mm"]))

    receipt_path = material_dir / "kujiale_receipt.json"
    if receipt_path.exists() and not force:
        prev = json.loads(receipt_path.read_text(encoding="utf-8"))
        if prev.get("productId"):
            return {"ok": True, "alreadyUploaded": True, **prev}

    local_asset = (material_dir / spec["relativeAssetPath"]).resolve()
    if not local_asset.exists():
        raise FileNotFoundError(f"Missing Kujiale asset image: {local_asset}")

    auth = runner(["auth", "status"])
    auth_status = auth.get("data", {}).get("status")
    if auth_status != "logged-in":
        return {
            "ok": False,
            "needsLogin": True,
            "authStatus": auth_status,
            "reason": auth.get("data", {}).get("reason") or "Not logged in",
        }

    prep = runner(
        ["tools", "personal_upload", "prepare", "--params", json.dumps({"type": "texture", "fileName": spec["fileName"]})]
    )
    pdata = _unwrap_kjl_tool_data(prep)
    # Real kjl-cli places STS fields directly in pdata (fallback to pdata['upload'] if nested)
    upload_sts = pdata.get("upload") if isinstance(pdata.get("upload"), dict) else {
        k: pdata[k]
        for k in ("uploadTaskId", "accessKeyId", "accessKeySecret", "securityToken", "region", "bucket", "filePath")
        if k in pdata
    }
    form_data = pdata.get("formData", {})
    if not isinstance(upload_sts, dict) or not upload_sts.get("uploadTaskId"):
        raise RuntimeError("personal_upload prepare did not return uploadTaskId")
    task_id = str(upload_sts["uploadTaskId"])

    phys_flat = _flatten_kjl_categories(form_data.get("physicalTextures", []))
    prod_flat = _flatten_kjl_categories(form_data.get("prodCategories", []))
    kw_list = list(spec.get("recommendedPhysicalCatKeywords") or [])
    phys_id, phys_name = _pick_kjl_category(phys_flat, kw_list)
    prod_id, prod_name = _pick_kjl_category(prod_flat, kw_list + ["材质", "贴图"])
    if not phys_id or not prod_id:
        raise RuntimeError("Could not resolve physicalCatId/prodCatId from prepare formData")

    # Upload strictly via stdin (--params -); upload_sts never leaves memory
    runner(
        ["tools", "personal_upload", "upload_file", "--params", "-"],
        stdin_obj={"localFilePath": str(local_asset), "upload": upload_sts},
    )

    create_payload = {
        "uploadTaskId": task_id,
        "name": spec["displayName"],
        "length": int(spec["length_mm"]),
        "width": int(spec["width_mm"]),
        "physicalCatId": phys_id,
        "prodCatId": prod_id,
    }
    cr = runner(
        ["tools", "personal_upload", "create_texture", "--params", json.dumps(create_payload, ensure_ascii=False)]
    )
    cr_data = _unwrap_kjl_tool_data(cr)
    product_id = cr_data.get("productId")
    receipt = {
        "uploadTaskId": task_id,
        "status": cr_data.get("status"),
        "productId": product_id,
        "previewImg": cr_data.get("previewImg"),
        "displayName": spec["displayName"],
        "width_mm": int(spec["width_mm"]),
        "length_mm": int(spec["length_mm"]),
        "physicalCat": {"id": phys_id, "name": phys_name},
        "prodCat": {"id": prod_id, "name": prod_name},
        "uploadedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": bool(product_id), **receipt}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SketchUp 2025 PBR (.skm) + Kujiale interior material forge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-presets", help="List built-in interior material presets")

    p_search = sub.add_parser("search-cc0", help="Search CC0 studio-scanned PBR libraries (Poly Haven & ambientCG)")
    p_search.add_argument("--query", required=True, help="Search keywords (Chinese or English)")
    p_search.add_argument("--source", choices=("all", "polyhaven", "ambientcg"), default="all")
    p_search.add_argument("--limit", type=int, default=8)

    p_fetch = sub.add_parser("fetch-cc0", help="Download a CC0 studio-scanned PBR asset and package for SU2025 + Kujiale")
    p_fetch.add_argument("--source", required=True, choices=("polyhaven", "ambientcg"))
    p_fetch.add_argument("--asset-id", required=True, help="Asset ID from search-cc0")
    p_fetch.add_argument("--name", required=True, help="Material display name")
    p_fetch.add_argument("--preset", required=True, choices=sorted(PRESETS.keys()), help="Interior material preset")
    p_fetch.add_argument("--out", required=True, help="Output directory")
    p_fetch.add_argument("--res", choices=("1k", "2k"), default="1k")
    p_fetch.add_argument("--width-mm", type=int, help="Override real-world width in integer mm (10..5000)")
    p_fetch.add_argument("--height-mm", type=int, help="Override real-world height in integer mm (10..5000)")
    p_fetch.add_argument("--normal-style", choices=("gl", "dx"), default="gl")
    p_fetch.add_argument("--tint-hex", help="Optional target color #RRGGBB to tint the scanned albedo")
    p_fetch.add_argument("--tint-strength", type=float, default=0.35)

    p_up = sub.add_parser("upload-kujiale", help="One-click background upload to Kujiale personal texture library via kjl-cli")
    p_up.add_argument("--dir", required=True, help="Material output directory containing kujiale_upload_spec.json")
    p_up.add_argument("--force", action="store_true", help="Upload even if kujiale_receipt.json already has a productId")

    p_build = sub.add_parser("build", help="Build seamless PBR maps, SketchUp .skm, Kujiale spec, and previews")
    p_build.add_argument("--name", required=True, help="Material display name")
    p_build.add_argument("--preset", required=True, choices=sorted(PRESETS.keys()), help="Physical material preset")
    p_build.add_argument("--out", required=True, help="Output directory for the material package")
    p_build.add_argument("--input", help="Path to reference texture photo (omit to generate procedural texture)")
    p_build.add_argument("--width-mm", type=int, help="Real-world width in integer mm (10..5000)")
    p_build.add_argument("--height-mm", type=int, help="Real-world height in integer mm (10..5000)")
    p_build.add_argument("--size", type=int, default=1024, help="Output map resolution in pixels (default: 1024)")
    p_build.add_argument("--tile-mode", choices=("min_cut", "plank_h", "border_blend", "none"), help="Override seamless tiling mode")
    p_build.add_argument("--delight", type=float, help="De-lighting strength 0.0..1.0")
    p_build.add_argument("--normal-style", choices=("gl", "dx"), default="gl", help="Normal map Y-axis convention")
    p_build.add_argument("--hex-color", help="Base color #RRGGBB for procedural generation")
    p_build.add_argument("--roughness-bias", type=float, default=0.0, help="Adjust roughness mean (-0.3..+0.3)")
    p_build.add_argument("--seed", type=int, default=42, help="Random seed for procedural generation")
    p_build.add_argument("--tile-grid", help="Multi-face tile grid with crisp studio grout (e.g. '4x4', '3x4', '2x1')")
    p_build.add_argument("--preserve-grid-faces", action="store_true", help="Keep already-distinct multi-face tile sheet intact (no roll/flip), only enforce periodic grout")
    p_build.add_argument("--wear", type=float, default=0.0, help="Studio smudge/wear glossiness blend 0.0..1.0")

    args = parser.parse_args(argv)
    if args.cmd == "list-presets":
        rows = [
            {
                "key": p.key,
                "label_zh": p.label_zh,
                "is_metal": p.is_metal,
                "default_mm": [p.default_width_mm, p.default_height_mm],
                "roughness": [p.roughness_min, p.roughness_max],
            }
            for p in PRESETS.values()
        ]
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "search-cc0":
        res = search_cc0_libraries(args.query, source=args.source, limit=args.limit)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "fetch-cc0":
        result = fetch_and_build_cc0(
            source=args.source,
            asset_id=args.asset_id,
            name=args.name,
            preset_key=args.preset,
            out_dir=Path(args.out),
            res=args.res,
            width_mm=args.width_mm,
            height_mm=args.height_mm,
            normal_style=args.normal_style,
            tint_hex=args.tint_hex,
            tint_strength=args.tint_strength,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 2

    if args.cmd == "upload-kujiale":
        result = upload_to_kujiale(Path(args.dir), force=args.force)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 2

    result = build_material(
        name=args.name,
        preset_key=args.preset,
        out_dir=Path(args.out),
        input_path=Path(args.input) if args.input else None,
        width_mm=args.width_mm,
        height_mm=args.height_mm,
        size=args.size,
        tile_mode=args.tile_mode,
        delight_strength=args.delight,
        normal_style=args.normal_style,
        hex_color=args.hex_color,
        roughness_bias=args.roughness_bias,
        seed=args.seed,
        tile_grid=args.tile_grid,
        wear_strength=args.wear,
        preserve_grid_faces=args.preserve_grid_faces,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
