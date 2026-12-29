# 豆包 / 即梦 / ChatGPT / Midjourney 通用底图提示词抄作业手册

> **核心理念**：不管你用 **豆包、即梦、通义、可灵、ChatGPT、Gemini、Midjourney** 还是自己手机实拍小样，只要先拿到一张「90° 正交平拍、无阴影、比例对」的平面底图，交给本工具一步就能反推出 **无缝漫反射 + 真实凹凸（Height）+ 切线法线（Normal）+ 粗糙度（Roughness）+ 光泽度（Glossiness）+ 反射（Reflection）+ AO + SketchUp `.skm`** 全套 PBR 材质！
>
> **不想生图？没关系！** 直接跳过生图，双击 `一键做材质.bat` 或运行离线硬做命令（不传 `--input`），纯本地算法也能直接硬做出 30 类带真实凹凸与法线的无缝 PBR 材质。

---

## 一、通用「防翻车」黄金咒语（发给豆包/任何 AI 都要带上）

往豆包、即梦、ChatGPT 里发提示词时，记住这 4 个关键词，出图成功率直接翻倍：
1. **`90度垂直正俯拍、无透视变形`**（别让 AI 拍成斜角样板间！）
2. **`均匀柔和棚拍平光、无方向性阴影、无高光反光、无四周暗角`**（否则平铺满墙都是黑格子！）
3. **`无缝平铺贴图、满屏铺满、无边框无杂物`**（画面里不要出现手、尺子、桌面背景！）
4. **`真实建筑尺幅密度，严禁微距特写`**（木饰面整板别只拍一条大木纹，瓷砖要说清是 2×2 四块还是单块！）

---

## 二、10 大高频室内材质 · 豆包/AI 直接复制提示词

把方括号 `[...]` 里的颜色或风格改成你想要的，直接复制发给豆包生图，保存为 `base.png` 后运行对应命令（或直接把图拖到 `一键做材质.bat` 上）即可：

### 1. 开放漆深孔木饰面（护墙板 / 柜门 · 推荐 `1200×2400mm` 竖图 1:2）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，[烟熏深胡桃木]开放漆直纹实木皮护墙板，覆盖1.2米×2.4米真实建筑整板尺幅，画面包含6到8条自然竖向细密直纹木皮条带，清晰真实的细微开放木孔导槽，无地板黑拼缝，均匀柔和棚拍漫射平光，无方向阴影，无暗角，无高光反光，满屏铺满无边框，超清写实，严禁微距放大
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "烟熏胡桃开放漆木皮" --preset wood_open_pore --width-mm 1200 --height-mm 2400 --delight 0.35 --out out/walnut_open_pore
  ```

### 2. 现代意式直纹光滑木皮（高定衣柜 / 餐边柜 · `1200×2400mm` 1:2）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，[意式暖咖色]现代极简细腻直纹哑光实木皮，覆盖1.2米×2.4米真实整板尺幅，纹理细腻均匀连贯、无大结疤、无黑色拼缝、无明显深洞，均匀柔和棚拍平光，无阴影无暗角，满屏铺满，超清写实
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "意式暖咖直纹木皮" --preset wood_veneer_smooth --width-mm 1200 --height-mm 2400 --delight 0.35 --out out/smooth_veneer
  ```

### 3. 错缝通铺实木地板（`1200×1200mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，[暖原木色]现代极简错缝拼接实木复合地板，覆盖1.2米×1.2米真实地面范围，包含6到8排等宽横向木地板条与克制自然的极细拼缝，清晰柔和木纹，均匀漫射平光，无斜照阴影无高光，满屏无边框，超清写实
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "暖原木错缝地板" --preset wood_floor_plank --width-mm 1200 --height-mm 1200 --tile-mode plank_h --delight 0.35 --out out/oak_floor
  ```

### 4. 细腻微水泥 / 艺术漆（墙顶地一体 · `1200×1200mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，[暖米灰色]极简侘寂风细腻微水泥墙面，覆盖1.2米×1.2米真实尺幅，极柔和克制的细微手工批刀肌理，禁止明显大云团和大黑斑，均匀漫射平光，无阴影无暗角，满屏铺满，超清建筑写实
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "暖米灰微水泥" --preset microcement --width-mm 1200 --height-mm 1200 --delight 0.30 --out out/warm_microcement
  ```

### 5. 2×2 多面柔光砖 / 亮面抛釉砖（防铺墙重复 · `1200×1200mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，2×2田字格排列的四块[浅暖灰微水泥柔光瓷砖]，每块砖600×600mm共1.2米×1.2米，四块砖各自独立自然石纹绝不重复，砖间留1.5mm极细同色美缝线，均匀漫射平光，无反光无阴影无暗角，满屏对齐网格，超清写实
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "2x2浅暖灰柔光多面砖" --preset tile_multiface_soft --width-mm 1200 --height-mm 1200 --tile-mode none --tile-grid 2x2 --preserve-grid-faces --delight 0.20 --out out/soft_multiface_tile
  ```

### 6. 手工窑变凹凸花砖 / 微水泥手工砖（`1200×1200mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，4×4排列的手工窑变凹凸哑光方砖，[奶油白与浅砂米色]柔和自然窑变微色差，砖面略带手工起伏枕面质感与细腻微砂，清晰整齐砖缝，均匀柔和棚拍平光，无斜照强影，无暗角，满屏对齐
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "奶油手工凹凸方砖" --preset tile_handmade_relief --width-mm 1200 --height-mm 1200 --tile-mode border_blend --delight 0.25 --out out/handmade_tile
  ```

### 7. 天然大理石 / 岩板 / 背光奢石（整板 `1200×2400mm` 1:2）
- **复制给豆包**：
  > 90度垂直正俯拍，高清建筑无缝材质贴图，[潘多拉雪花白配香槟金脉]高端天然奢石大板，覆盖1.2米×2.4米整板尺幅，自然晶体碎裂质感与流动柔和矿脉，均匀柔和漫射平光，无镜面高光斑，无暗角无边框，超清写实
- **一键转凹凸 PBR 命令**（普通抛光石材用 `stone_marble`，背光透光奢石用 `translucent_stone`）：
  ```bash
  python scripts/material_forge.py build --input base.png --name "潘多拉晶体奢石" --preset translucent_stone --width-mm 1200 --height-mm 2400 --delight 0.12 --out out/pandora_onyx
  ```

### 8. 粗花呢 / 雪尼尔沙发面料（`500×500mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清无缝布艺材质贴图，[燕麦色混纺深咖杂点]重磅粗花呢雪尼尔沙发面料，覆盖300mm×300mm真实布样尺幅，清晰立体经纬粗纱编织纹理，单根纱线粗细约1mm，无褶皱平铺紧绷，均匀棚拍漫射平光，无阴影无暗角，满屏铺满
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "燕麦粗花呢雪尼尔" --preset fabric_boucle_chenille --width-mm 500 --height-mm 500 --delight 0.45 --out out/boucle_fabric
  ```

### 9. 纳帕头层真皮 / 荔枝纹皮革（`600×600mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清无缝材质贴图，[焦糖棕]细腻纳帕头层牛皮真皮面料，覆盖500mm×500mm真实尺幅，细腻均匀自然荔枝皮孔肌理，无折痕平铺，均匀漫射平光，无油亮高光斑，无暗角，满屏铺满
- **一键转凹凸 PBR 命令**：
  ```bash
  python scripts/material_forge.py build --input base.png --name "焦糖纳帕头层皮" --preset leather_matte --width-mm 600 --height-mm 600 --delight 0.35 --out out/nappa_leather
  ```

### 10. 拉丝香槟金 / 做旧捶打古铜金属（`600×600mm` 1:1）
- **复制给豆包**：
  > 90度垂直正俯拍，高清无缝金属材质贴图，[暖香槟金]细腻横向拉丝不锈钢金属板，覆盖600mm×600mm尺幅，极细匀质发丝状拉丝纹理，色彩均匀无冷暖渐变带，无强光反射白斑，无暗角，满屏铺满
- **一键转凹凸 PBR 命令**（拉丝金属用 `metal_brushed`，捶打水波纹古铜用 `metal_hammered`）：
  ```bash
  python scripts/material_forge.py build --input base.png --name "暖香槟拉丝不锈钢" --preset metal_brushed --width-mm 600 --height-mm 600 --delight 0.50 --out out/champagne_metal
  ```

---

## 三、不用豆包也能「离线硬做」出真凹凸材质

如果你手头**一张图都没有**、不想联网生图、或者只想快速出标准建筑凹凸 PBR（比如微水泥、开放漆木纹、手工凹凸砖、粗花呢、纳帕皮、捶打古铜、丝绒、背光奢石），直接省掉 `--input`，传 `--preset` + `--hex-color` 即可本地硬做：

```bash
# 示例 1：无图硬做手工窑变凹凸砖（自动生成 4x4 独立多面砖 + 平滑枕面法线 + 下凹砖缝）
python scripts/material_forge.py build --name "奶油手工凹凸砖" --preset tile_handmade_relief --hex-color "#DDD5C7" --width-mm 1200 --height-mm 1200 --size 1024 --out out/hard_tile

# 示例 2：无图硬做开放漆胡桃木饰面（高平台亮木面 + 深挖木孔凹凸）
python scripts/material_forge.py build --name "开放漆深胡桃木" --preset wood_open_pore --hex-color "#5C4738" --width-mm 1200 --height-mm 2400 --size 1024 --out out/hard_wood

# 示例 3：无图硬做粗花呢沙发面料（强经纬法线 + 宽动态反射）
python scripts/material_forge.py build --name "燕麦粗花呢面料" --preset fabric_boucle_chenille --hex-color "#C7BEB2" --width-mm 500 --height-mm 500 --size 1024 --out out/hard_fabric
```

> 嫌敲命令麻烦？Windows 直接双击根目录的 **`一键做材质.bat`**（macOS/Linux 运行 `./make_material.sh`），既支持把豆包生好的图直接拖进来，也支持直接回车「无图硬做」，中文菜单选品类+颜色，几秒钟出全套凹凸 PBR + `.skm`！
