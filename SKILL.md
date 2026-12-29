---
name: interior-pbr-material-skill
description: Create, calibrate, or repair seamless interior PBR materials (albedo, height/bump, normal, roughness, glossiness, reflection, AO, metallic, opacity/translucency) plus native SketchUp 2025 .skm packages and multi-renderer parameter cards from any AI image (Doubao/Jimeng/ChatGPT/Midjourney), real-world photos, CC0 scanned libraries, or 100% offline procedural synthesis.
---

# Interior PBR Material Skill（通用开源室内 PBR 凹凸材质工坊）

用纯本地自动化流水线，把 **任意 AI 底图（豆包 / 即梦 / ChatGPT / Gemini / Midjourney）**、**手机实拍小样**、**CC0 实扫素材**，或 **无图纯文字离线硬做**，一键转为 **无缝、真实毫米尺寸、带完整凹凸法线与物理通道合规** 的室内 PBR 材质资产：

- **通用全通道 PBR（`pbr/`）**：同时输出 Metallic-Roughness（SketchUp 2025 / Blender / Enscape / D5 / Unreal）与 Specular-Glossiness（V-Ray / 3ds Max / 酷家乐）双套贴图（`albedo / height / normal / roughness / glossiness / reflection / ao / metallic`，特种材质另含 `opacity / translucency / refl_front / refl_side`）。
- **SketchUp 2025 原生 PBR `.skm`**：直接打包标准 `.skm` 与单步撤销安全注入脚本 `su_inject.rb`。
- **酷家乐可选对接**：附带参数卡 `material_card.md`、官方 `kjl-cli` 极速底色入库与可选实时编辑器多通道辅助脚本。
- **零重量级依赖**：仅需 Python `numpy` + `Pillow`（可选 Node.js 仅用于酷家乐实时编辑器辅助脚本）。

> **诚实边界**：单张照片、AI 底图或离线硬做定位为「可控视觉拟真 + 真实毫米尺寸校准 + 物理色域/通道合规」，严禁包装为实验室分光测色实测。

---

## 一、四源择优路由（任意工具都能接，无图也能离线硬做凹凸）

核心引擎位于 `scripts/material_forge.py`（支持 Python 3.9+；运行 `python scripts/material_forge.py list-presets` 查看全部 **30 类室内材质预设**）：

| 优先级 / 路线 | 适用场景 | 执行方式 |
| --- | --- | --- |
| **1. 任意 AI 生图底图 + 引擎反推全套凹凸 PBR（商业写实首选）** | 用豆包、即梦、ChatGPT、Midjourney、Gemini 或当前 Agent 自带生图工具生成 **90° 正交平拍、无阴影、按实寸比例构图** 的漫反射底图，再由本引擎自动去光、无缝化并反推全部凹凸/法线/光泽/反射通道 | 参考 [references/doubao-and-ai-prompts.md](references/doubao-and-ai-prompts.md) 生成底图 → `python scripts/material_forge.py build --input "<底图>" --name "<名称>" --preset <preset> --width-mm <W> --height-mm <H> --size 2048 --delight <0.12~0.50> --out <dir>` |
| **2. 客户正俯拍建材小样直转无缝凹凸 PBR** | 手头已有清晰的平拍砖面/木皮/布料照片，需保留原花纹并修平光照、去接缝、算凹凸 | `python scripts/material_forge.py build --input "<参考图>" --name "<名称>" --preset <preset> --width-mm <W> --height-mm <H> --out <dir>` |
| **3. 开源 CC0 实扫库直采** | 标准通用石材、木纹、混凝土、金属，需 100% CC0-1.0 可商用真实扫描贴图 | `python scripts/material_forge.py search-cc0 --query "<关键词>"` → `fetch-cc0 --source polyhaven\|ambientcg --asset-id <ID> --name "<名称>" --preset <preset> --out <dir>`（支持 `--tint-hex` 微调色相） |
| **4. 100% 离线纯程序化「硬做」凹凸 PBR（无图/无网兜底）** | 没有任何底图、不想调生图模型或离线环境，直接输入品类 + 颜色 + 毫米尺寸硬做带真凹凸/法线的无缝材质 | 省去 `--input` 直接运行：`python scripts/material_forge.py build --name "<名称>" --preset <preset> --hex-color "#RRGGBB" --width-mm <W> --height-mm <H> --size 1024 --out <dir>` |

- **平铺模式选型**：
  - 横排直拼木地板：`--tile-mode plank_h`
  - 带砖缝的方砖/手工砖：`--tile-mode border_blend`
  - 多面真异面砖大图（如 2×2 / 3×3 九宫格砖图）：`--tile-mode none --tile-grid 2x2 --preserve-grid-faces`
  - 微水泥、石材、布艺、连续无拼缝木饰面：默认 `--tile-mode min_cut`

---

## 二、6 步强制闭环（缺一步不得交付）

1. **定品类与真实毫米尺寸**：
   - 从 30 类室内预设中选准 `--preset`（速查见 [references/pbr-interior-presets.md](references/pbr-interior-presets.md)，通道细节见 [references/pbr-channel-recipes.md](references/pbr-channel-recipes.md)）。
   - **严禁把像素分辨率当毫米**。若未标尺寸：有拼缝/板材按「行业单块模数 × 图内完整块数」折算；无法判断时采用预设默认值并在交付说明里明确标注「暂定常用值，使用前请按实物复核」。
2. **执行 `material_forge.py` 生成全套资产**：
   - 自动产出：`pbr/{albedo,kjl_diffuse,reflection,roughness,glossiness,normal,height,opacity,ao,metallic}.png`（丝绒另附 `refl_front/refl_side`，背光奢石/灯罩/窗纱另附 `translucency`）、`<slug>.skm`、`su_inject.rb`、`material_card.md`、`preview_3x3.png`、`preview_channels.png`、`preview_3m_stress.png`（实寸 `3m×3m` 压测 + `1.2m` 中景 + `400mm` 微距 + GGX 光照球 + FFT 重复度指标）、`audit_report.json`。
3. **核验 6 项量化硬门禁（`audit_report.json` 必须 `all_pass: true`）**：
   - 电介质 Albedo `P1–P99 ∈ [30, 240]`（金属 `[170, 255]`）；
   - 横纵接缝均值差在允许阈值内；
   - `.skm` 英寸回读误差 `≤ 0.1%`、尺寸合规；
   - 法线单位长度误差 `≤ 0.02` 像素 `≥ 99%`，非金属 `metallic.png` 最大值严格为 `0`；
   - `.skm` ZIP/XML 与 `256×256` 缩略图回读完整；
   - 输出文件零本地私密路径与零凭证残留。
4. **睁眼复核视觉验收图**：
   - 必须实际查看 `preview_3m_stress.png`（查 `3m×3m` 有无棋盘格重复、光照球高光/凹凸是否自然）与 `preview_channels.png`（查抛光砖/石材是否误把色纹刻进凹凸/AO、非金属金属度是否全黑）。有瑕疵先调参数重出再交付。
5. **按目标软件落盘（按需阅读专项手册）**：
   - **SketchUp / V-Ray / Enscape / D5 / Blender**：读 [references/sketchup-pbr-workflow.md](references/sketchup-pbr-workflow.md)。
   - **酷家乐（可选）**：读 [references/kujiale-upload-workflow.md](references/kujiale-upload-workflow.md)。
6. **清晰交付清单**：向用户列出输出目录、`.skm` 文件、`pbr/` 通道路径、`preview_3m_stress.png` 视觉验收结论及任何「暂定尺寸」提醒。

---

## 三、高频翻车红线速查

| 常见翻车 | 正确做法 |
| --- | --- |
| 把 `2440×1220` 木饰面或 `600×1200` 瓷砖硬压成 1:1 正方形 | 像素长宽比须与真实毫米比例一致（如 `2048×1024` / `1024×2048`），木饰面整板含 6–8 条自然木皮，严禁微距放大 |
| 抛光大理石/高光砖把色素花纹算进凹凸/法线/AO，表面长刻槽 | 引擎已做物理高度解耦：抛光石面/亮砖面保持极微起伏，仅真砖缝下凹压暗 |
| 强光/暗角实拍或 AI 图直接平铺，上墙变棋盘格 | 开启 `--delight` 双阶段去光（色温平面去倾 + 亮度平场），并在 `preview_3m_stress.png` 复核 |
| 非金属砖/木/布开了金属度，渲染发黑像塑料 | 锁死所有非金属 `metallic.png = 0`，拉丝/镜面金属才开 `Metallic=1` |
| 用单张砖图简单平移拼多面砖，每块砖斜纹完全一样 | 多面砖直接生成 2×2 / 3×3 真异面大图并加 `--tile-mode none --tile-grid 2x2 --preserve-grid-faces`，或用程序化多面砖逐格独立种子 |
| 忘记给不会敲命令的用户留简易入口 | 提醒普通用户可直接把豆包/手机图片拖到根目录 `一键做材质.bat`（或 macOS/Linux 运行 `./make_material.sh`），零门槛选品类出全套凹凸 PBR |
