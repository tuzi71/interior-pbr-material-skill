# Interior PBR Material Skill · 开源室内 PBR 凹凸材质工坊

> **开发者直接开源声明（MIT License）**：本工具由开发者直接免费开源，不收一分钱、不阉割核心算法、不绑死任何平台或软件。你可以拿去免费商用、二次开发，或者直接分发给身边的设计师朋友。  
> **零门槛通用**：**随便用豆包 / 即梦 / ChatGPT / Midjourney / 手机实拍** 给一张图，或者**一张图都没有直接离线「硬做」**，几秒钟一键产出**无缝、真实毫米尺寸、带完整凹凸与切线法线**的全套 PBR 材质 + **SketchUp 2025 原生 `.skm`**。

---

## 为什么做这个开源工具？

室内设计日常做材质，最烦的从来不是「找张图」，而是把一张普通图变成**能直接进渲染器不穿帮的真 PBR 材质**：
- 随手生成的图一上墙就满屏**棋盘格接缝、暗角阴影**；
- 抛光大理石和亮面砖被傻瓜工具直接拿色素花纹算凹凸，**光滑砖面长出一堆刻槽**；
- 木饰面、开放漆、木地板、微水泥、粗花呢、真皮、丝绒、背光奢石的反射/光泽度极性各不相同，**调不好就是一股廉价塑料感**；
- 换了渲染器（SketchUp 2025 / V-Ray / Enscape / D5 / Blender / 3ds Max / 酷家乐）还要手动反相粗糙度与法线。

这套工具把 **30 类室内高频材质的物理光学规律、双阶段去光、无缝平铺、物理高度解耦、`.skm` 原生封包和 6 项量化硬门禁** 全部做成轻量开源脚本（**仅需 `numpy` + `Pillow`**），彻底免费放出来给大家用。

---

## 三种零门槛用法（任选其一）

### 用法 1：用豆包 / 即梦 / ChatGPT / 手机拍图 → 拖进去直接出凹凸材质（最推荐）

1. 打开 [豆包 / 任意 AI 通用底图提示词抄作业手册](references/doubao-and-ai-prompts.md)，复制对应品类的中文提示词发给 **豆包 / 即梦 / 通义 / ChatGPT / Midjourney** 生成一张 90° 平拍底图（或直接用自己手机平拍建材小样）。
2. **Windows 用户**：直接把图片**拖到根目录的 `一键做材质.bat` 图标上**（macOS / Linux 运行 `./make_material.sh 你的图片.png`）。
3. 在弹出的中文菜单里选一下品类编号（比如 `1` 开放漆木饰面、`8` 微水泥、`10` 手工凹凸砖、`19` 粗花呢），回车等待几秒。
4. 自动在 `output/` 下吐出全套文件：
   - `pbr/`：`albedo.png`（无缝底色）、`height.png`（灰度凹凸）、`normal.png`（切线法线）、`roughness.png`（粗糙度）、`glossiness.png`（光泽度）、`reflection.png`（反射）、`ao.png`（环境光遮蔽）、`metallic.png`（金属度），以及特种材质的 `opacity.png` / `translucency.png` / `refl_front.png` / `refl_side.png`
   - `<name>.skm` + `su_inject.rb`：SketchUp 2025 原生 PBR 材质包（带真实毫米尺寸）
   - `preview_3m_stress.png`：**3m×3m 实寸铺贴 + 1.2m 中景 + 400mm 微距 + GGX 物理光照球** 验收板
   - `material_card.md` + `audit_report.json`：各渲染器挂载参数卡与 6 项硬门禁体检报告

### 用法 2：一张图都没有？100% 离线「硬做」出真凹凸材质

无需联网、无需 API Key、无需任何生图账号：
- **傻瓜入口**：直接双击 `一键做材质.bat` → 第 1 步直接按回车跳过选图 → 选品类 → 输入中文色名（如 `奶白`、`暖灰`、`燕麦色`、`胡桃木`、`香槟金`）或 `#HEX` 色号 → 回车即可本地硬做出带真实凹凸与法线的无缝 PBR 材质。
- **命令行示例**：
  ```bash
  pip install -r requirements.txt

  # 1) 无图硬做 4×4 独立多面手工窑变凹凸砖（带砖缝下凹 + 平滑枕面法线）
  python scripts/material_forge.py build --name "奶油手工凹凸砖" --preset tile_handmade_relief --hex-color "#DDD5C7" --width-mm 1200 --height-mm 1200 --tile-grid 4x4 --size 1024 --out output/handmade_tile

  # 2) 无图硬做开放漆深孔胡桃木饰面（高平台木面 + 深挖木孔凹凸）
  python scripts/material_forge.py build --name "开放漆深胡桃木" --preset wood_open_pore --hex-color "#5C4738" --width-mm 1200 --height-mm 2400 --size 1024 --out output/open_pore_walnut

  # 3) 无图硬做粗花呢雪尼尔沙发面料（高反差经纬法线凹凸）
  python scripts/material_forge.py build --name "燕麦粗花呢面料" --preset fabric_boucle_chenille --hex-color "#C7BEB2" --width-mm 500 --height-mm 500 --size 1024 --out output/boucle_chenille

  # 4) 从开源 CC0 实扫库直采并校准（PolyHaven / ambientCG，100% CC0-1.0 可商用）
  python scripts/material_forge.py search-cc0 --query "胡桃木地板"
  ```

### 用法 3：作为 Agent Skill 装进任意 AI 编程 / 设计助手

本仓库严格遵循开放 `SKILL.md` 规范，直接把整个文件夹复制到对应客户端的 skills 目录即可对话驱动：
- **Claude Code**：`~/.claude/skills/interior-pbr-material-skill/`
- **Codex / Antigravity / OpenClaw**：`.agents/skills/interior-pbr-material-skill/`
- **Cursor**：`.cursor/skills/interior-pbr-material-skill/`

装好后直接对 AI 说：
> 「把桌面这张豆包生成的微水泥图片，做成 1200×1200mm 无缝带凹凸的 PBR 材质和 SketchUp `.skm`，帮我检查 3m 铺贴有没有重复感。」

---

## 100% 离线硬做实测效果预览（零外图、纯引擎自产）

以下三张均为本仓库引擎在**不输入任何图片、完全离线**状态下直接硬做生成的 `preview_3m_stress.png`（包含 3m×3m 全幅压测、1.2m 中景、400mm 微距、GGX 物理光照球与各通道验证）：

| 手工窑变凹凸花砖 (`tile_handmade_relief`) | 开放漆深孔木饰面 (`wood_open_pore`) | 粗花呢雪尼尔面料 (`fabric_boucle_chenille`) |
| --- | --- | --- |
| ![手工凹凸花砖](examples/01-handmade-relief-tile-stress.png) | ![开放漆深孔木饰面](examples/02-open-pore-walnut-stress.png) | ![粗花呢面料](examples/03-boucle-chenille-stress.png) |

---

## 覆盖的 30 类室内物理材质预设

运行 `python scripts/material_forge.py list-presets` 查看全部预设，完整参数见 [references/pbr-interior-presets.md](references/pbr-interior-presets.md) 与 [references/pbr-channel-recipes.md](references/pbr-channel-recipes.md)：

- **木饰面与地板（7 类）**：开放漆深孔木皮 `wood_open_pore`、意式直纹光滑木皮 `wood_veneer_smooth`、混油烤漆木纹 `wood_lacquer`、错缝带缝地板 `wood_floor_plank`、哑光通铺地板 `wood_floor_matte`、通用哑光木 `wood_matte`、半开放柔光木 `wood_semi_gloss`
- **墙面涂料（2 类）**：微水泥/艺术漆 `microcement`、哑光/蛋壳光乳胶漆 `latex_paint`
- **瓷砖与石材（9 类）**：手工窑变凹凸砖 `tile_handmade_relief`、柔光多面砖 `tile_multiface_soft`、仿古多面砖 `tile_multiface_antique`、亮面抛釉砖 `tile_glossy`、柔光砖 `tile_soft_gloss`、哑光砖 `tile_matte`、天然大理石 `stone_marble`、岩板 `sintered_stone`、背光透光奢石 `translucent_stone`
- **织物与皮革（5 类）**：粗花呢/雪尼尔 `fabric_boucle_chenille`、棉麻布艺 `fabric_linen`、双角度丝绒 `velvet_fabric`、纳帕头层真皮 `leather_matte`、印花/肌理地毯 `carpet`
- **金属、玻璃与特种材质（8 类）**：拉丝金属 `metal_brushed`、镜面金属 `metal_chrome`、凹凸捶打古铜 `metal_hammered`、超白清玻 `glass_clear`、磨砂/长虹玻璃 `glass_frosted`、白色透光窗纱 `sheer_curtain`、5 通道亚麻灯罩 `linen_lampshade`、渐变发光灯膜 `emissive_gradient`

---

## 支持的渲染器与工具指南

- **SketchUp 2025 / V-Ray / Enscape / D5 / Blender / 3ds Max**：见 [references/sketchup-pbr-workflow.md](references/sketchup-pbr-workflow.md)
- **酷家乐（可选扩展）**：见 [references/kujiale-upload-workflow.md](references/kujiale-upload-workflow.md)
- **豆包 / 即梦 / ChatGPT / Midjourney 底图提示词库**：见 [references/doubao-and-ai-prompts.md](references/doubao-and-ai-prompts.md)

---

## 本地自检与单测

```bash
# 运行全部核心引擎与一键向导单测
python -m unittest discover -s scripts -p "test_*.py" -v

# 运行开源合规与完整性门禁检查
python scripts/audit_opensource_release.py
```

---

## License & 商用声明

[MIT License](LICENSE) — **允许免费商用、二次开发、集成与分发**。  
**唯一要求**：无论免费分享还是商业使用，**必须保留原作者开源声明与出处链接**（`tuzi71 / interior-pbr-material-skill` 及本仓库 `LICENSE` 文件），不得抹除署名冒充原创。

---

> 如不想在本地装 Python 环境、希望直接在浏览器里云端生成与下载材质，也可按需使用网页版工作台（开源版与核心引擎能力不设阉割限制）。
