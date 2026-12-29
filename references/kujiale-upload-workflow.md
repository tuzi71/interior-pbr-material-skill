# 酷家乐（可选扩展）自定义材质入库与多通道精调指南

> 本手册仅针对需要同步上传到酷家乐的用户；如果你使用 SketchUp / V-Ray / Enscape / D5 / Blender / 3ds Max，直接用生成的 `pbr/` 与 `.skm` 即可，完全无需安装酷家乐工具。

## 1. 两种落盘方式

### 方式 A：手动上传 `pbr/` 贴图（最稳妥、零环境要求）
打开酷家乐网页端材质编辑器，直接按生成目录内的 `material_card.md` 上传对应贴图与参数：
- 漫反射：`pbr/albedo.png`（金属类用 `pbr/kjl_diffuse.png`）
- 反射：`pbr/reflection.png`（绒布用 `refl_front.png` + `refl_side.png`）
- 反射光泽度：`pbr/glossiness.png`（已自动对齐 `255 - roughness` 极性）
- 凹凸 / 法线：按 `material_card.md` 挂 `pbr/height.png` 或 `pbr/normal.png`
- 折射 / 透光 / 不透明度：按需挂 `pbr/translucency.png` 或 `pbr/opacity.png`

### 方式 B：命令行辅助入库（需先自行安装并登录 `kjl-cli`）
1. **检查登录**：
   ```bash
   kjl-cli auth status
   ```
   （Windows PowerShell 使用 `kjl-cli.cmd`；未登录时运行 `kjl-cli auth login` 自行扫码登录。请勿将账号密码写入任何脚本或日志。）
2. **极速底色入库（官方 CLI 接口）**：
   ```bash
   python scripts/material_forge.py upload-kujiale --dir "<材质输出目录>"
   ```
   - `upload-kujiale` 自动调用 `prepare` → 通过标准输入管道 `--params -` 传输临时凭证（零落盘、零日志打印）→ `create_texture`（严校 `10..5000 mm` 整数尺寸）→ 写入 `kujiale_receipt.json` 防重复提交。
   - **能力边界**：`create_texture` 仅上传漫反射底色图、毫米尺寸与物理材质大类，不会写入法线/光泽度贴图；如需多通道高级材质，请再按 `material_card.md` 补充或使用下方可选编辑器脚本。
3. **可选：实时材质编辑器多通道辅助脚本（社区实验性，非官方 API）**：
   ```bash
   node scripts/kujiale_realtime_editor.mjs --dir "<材质输出目录>" --dry-run
   node scripts/kujiale_realtime_editor.mjs --dir "<材质输出目录>" --render
   ```
   - 该脚本通过本机已登录浏览器的 CDP 端口，按品类路由表自动挂载对应通道贴图并校验预览效果；加 `--save` 才会保存到个人库。
   - 如网页端界面改版导致自动挂载失效，请退回「方式 A 手动上传 `pbr/` 贴图」。

## 2. 安全与尺寸红线
- 酷家乐单张贴图物理尺寸严格限制为 `10–5000 mm` 整数，越界会直接拦截提示，严禁静默截断。
- 严禁将临时上传凭证（`accessKeyId` / `accessKeySecret` / `securityToken`）写入命令行参数、临时文件或日志。
- 若遇到网络超时或上传结果未知，先检查个人库是否已存在或复用原 `uploadTaskId`，禁止盲目重复建商品。
