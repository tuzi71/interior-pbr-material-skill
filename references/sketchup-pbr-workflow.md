# SketchUp 2025 原生 PBR `.skm` 与主流渲染器（V-Ray / Enscape / D5 / Blender）挂载指南

## 1. SketchUp 2025 原生 PBR `.skm` 规范
`.skm` 为标准 ZIP 容器，兼容 SketchUp 2025 原生 PBR 材质格式：
- `document.xml`：`workflow="1"`、`pbrPromoState="2"`、`<mat:pbrMR>` 块；`xScale`/`yScale` 单位为**英寸**（`mm / 25.4`）；`avgColor` 为 ABGR 无符号 32 位整数 `(255<<24)|(B<<16)|(G<<8)|R`；`normalMapStyle="1"` 为 OpenGL `+Y`（`0` 为 DirectX `-Y`）。
- `documentProperties.xml` 与 `references.xml`
- `doc_thumbnail.png`：`256×256 RGB` 缩略图
- `ref/` 贴图：`*_alb_1.png`（RGB）、`*_rgh_2.png`（L 8-bit 灰度）、`*_nrm_3.png`（RGB 切线法线）、`*_ao_4.png`（L 8-bit 灰度）、金属类另含 `*_met_5.png`（L 8-bit 灰度）。
- **无 Height 槽**：SketchUp 2025 原生 PBR 不设置换槽，`material_forge.py` 将 `height.png` 输出在同目录 `pbr/` 供 V-Ray / Enscape / D5 / Blender / 酷家乐使用。

## 2. 将 `.skm` 导入 SketchUp 2025
- **方式 A（推荐，直接导入）**：在 SketchUp 2025「材质」面板打开或将生成的 `<name>.skm` 放入本地材质库目录，拖入模型即可保留真实毫米尺寸与全套 PBR 通道。
- **方式 B（Ruby 脚本自动注入）**：使用引擎自动生成的 `su_inject.rb`（将 `pbr_dir` 替换为该材质 `pbr/` 绝对路径后在 SketchUp Ruby 控制台或 MCP 中执行）：
  - **单步可撤回**：所有修改包裹在 `model.start_operation(..., true)` / `model.commit_operation` 内，异常自动回滚。
  - **绝不覆盖重名材质**：自动检测 `model.materials[name]`，重名时追加 `_2` / `_3` 后缀。
  - **兼容旧版 SketchUp（2024 及以前）**：旧版无原生 PBR 槽时，直接使用同目录下的 `pbr/` 贴图在 V-Ray / Enscape / D5 中挂载即可。

## 3. V-Ray / Enscape / D5 / Blender 快速挂载对照
| 通道 | `pbr/` 文件 | 色彩空间 | 关键注意 |
| --- | --- | --- | --- |
| Diffuse / Albedo | `albedo.png` | sRGB | 不要额外叠加大幅染色 |
| Roughness | `roughness.png` | Linear / Raw | V-Ray 勾选 `Use Roughness`；若使用 Glossiness 槽则直接挂载 `glossiness.png` |
| Normal（切线法线） | `normal.png` | Linear / Raw | 默认 OpenGL `+Y`（SU 2025 / Blender / Enscape）；DirectX `-Y`（部分 D5/UE 场景）在渲染器里勾选反转绿通道（Flip G），或生成时加 `--normal-style dx` |
| Height / Bump（灰度凹凸） | `height.png` | Linear / Raw | 轻量凹凸或微弱置换，避免数值过大刺穿几何体 |
| AO（环境光遮蔽） | `ao.png` | Linear / Raw | 可叠加到 Diffuse 或接入专用 AO 槽 |
| Metallic（金属度） | `metallic.png` | Linear / Raw | 非金属为全黑（0），金属为高亮（240–255） |
| Opacity / Translucency | `opacity.png` / `translucency.png` | Linear / Raw | 纱帘、亚麻灯罩、背光奢石等特种透光材质自动产出 |
