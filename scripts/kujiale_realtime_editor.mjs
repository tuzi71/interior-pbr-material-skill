#!/usr/bin/env node
/**
 * kujiale_realtime_editor.mjs — Zero-dependency native CDP driver for Kujiale Real-Time Material Editor.
 *
 * Uses built-in Node fetch + WebSocket (zero Playwright/RAM overhead, instant attach).
 * Automates https://www.kujiale.com/pub/saas/brandgoods/material/realtime/editor?tooltype=site:
 *   1. Selects matching template (e.g. 柔光地板, 清漆木, 大理石, 肌理漆, 瓷片, 科技布, 铜, 纯色纱)
 *   2. Routes ONLY the channels declared in spec.kujialeChannels (or PRESET_CHANNEL_ROUTING):
 *        - Skips unmapped slots (e.g. latex_paint reflection, stone_marble refl/gloss, sheer_curtain refl/gloss/bump)
 *        - Supports specialty slots: refl_dual (velvet front+side), refraction (translucent_stone/linen_lampshade),
 *          opacity (linen_lampshade / sheer_curtain high-key 231-253), emissive (emissive_gradient), normal (tangent)
 *   3. Sets exact real-world dimensions (长 = length_mm, 宽 = width_mm)
 *   4. Optionally triggers 极速渲染 (--render), clicks 保存 (--save), or prints resolved plan (--dry-run)
 */

import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const PRESET_TO_TEMPLATE = {
  wood_semi_gloss: '柔光地板',
  wood_matte: '清漆木',
  wood_open_pore: '清漆木',
  wood_veneer_smooth: '清漆木',
  wood_lacquer: '清漆木',
  wood_floor_plank: '柔光地板',
  wood_floor_matte: '柔光地板',
  microcement: '肌理漆',
  latex_paint: '艺术涂料基础',
  tile_matte: '瓷片',
  tile_soft_gloss: '瓷片',
  tile_glossy: '瓷片',
  tile_handmade_relief: '瓷片',
  tile_multiface_soft: '瓷片',
  tile_multiface_antique: '瓷片',
  stone_marble: '大理石',
  sintered_stone: '大理石',
  fabric_linen: '科技布',
  fabric_boucle_chenille: '科技布',
  leather_matte: '万能模板',
  velvet_fabric: '科技布',
  carpet: '科技布',
  metal_brushed: '铜',
  metal_chrome: '铜',
  metal_hammered: '铜',
  sheer_curtain: '纯色纱',
  glass_frosted: '万能模板',
  glass_clear: '万能模板',
  translucent_stone: '大理石',
  linen_lampshade: '纯色纱',
  emissive_gradient: '万能模板',
};

const PRESET_TO_RENDER_CATEGORY = {
  wood_semi_gloss: '地板',
  wood_matte: '木饰面板',
  wood_open_pore: '木饰面板',
  wood_veneer_smooth: '木饰面板',
  wood_lacquer: '木饰面板',
  wood_floor_plank: '地板',
  wood_floor_matte: '地板',
  microcement: '墙漆/涂料',
  latex_paint: '墙漆/涂料',
  tile_matte: '地砖',
  tile_soft_gloss: '地砖',
  tile_glossy: '地砖',
  tile_handmade_relief: '地砖',
  tile_multiface_soft: '地砖',
  tile_multiface_antique: '地砖',
  stone_marble: '板材材质',
  sintered_stone: '板材材质',
  fabric_linen: '软装材质',
  fabric_boucle_chenille: '软装材质',
  leather_matte: '软装材质',
  velvet_fabric: '软装材质',
  carpet: '软装材质',
  metal_brushed: '全屋定制材质',
  metal_chrome: '软装材质',
  metal_hammered: '全屋定制材质',
  sheer_curtain: '软装材质',
  glass_frosted: '全屋定制材质',
  glass_clear: '全屋定制材质',
  translucent_stone: '板材材质',
  linen_lampshade: '软装材质',
  emissive_gradient: '发光材质',
};

// Exact per-preset Kujiale channel routing (aligned 1:1 with pbr-channel-recipes.md)
// Channels NOT listed are intentionally skipped so the Kujiale template keeps its native optical base!
const PRESET_CHANNEL_ROUTING = {
  wood_matte: ['diffuse', 'reflection', 'glossiness', 'bump'],
  wood_semi_gloss: ['diffuse', 'reflection', 'glossiness', 'bump'],
  wood_open_pore: ['diffuse', 'reflection', 'bump'],
  wood_veneer_smooth: ['diffuse', 'reflection', 'glossiness', 'bump'],
  wood_lacquer: ['diffuse', 'glossiness'],
  wood_floor_plank: ['diffuse', 'reflection', 'glossiness', 'bump'],
  wood_floor_matte: ['diffuse', 'reflection', 'glossiness'],
  latex_paint: ['diffuse', 'glossiness', 'normal'],
  microcement: ['diffuse', 'reflection', 'glossiness', 'bump'],
  metal_brushed: ['diffuse', 'reflection', 'glossiness', 'bump'],
  metal_chrome: ['diffuse', 'reflection', 'glossiness', 'bump'],
  metal_hammered: ['diffuse', 'reflection', 'normal'],
  stone_marble: ['diffuse', 'bump'],
  sintered_stone: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_glossy: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_soft_gloss: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_matte: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_multiface_soft: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_multiface_antique: ['diffuse', 'reflection', 'glossiness', 'bump'],
  tile_handmade_relief: ['diffuse', 'reflection', 'glossiness', 'normal'],
  fabric_linen: ['diffuse', 'reflection', 'normal'],
  fabric_boucle_chenille: ['diffuse', 'reflection', 'normal'],
  leather_matte: ['diffuse', 'reflection', 'normal'],
  velvet_fabric: ['diffuse', 'refl_dual', 'glossiness'],
  carpet: ['diffuse', 'reflection'],
  glass_clear: ['diffuse', 'bump'],
  glass_frosted: ['diffuse'],
  sheer_curtain: ['diffuse', 'opacity'],
  translucent_stone: ['diffuse', 'reflection', 'refraction'],
  linen_lampshade: ['diffuse', 'reflection', 'glossiness', 'opacity', 'refraction'],
  emissive_gradient: ['diffuse', 'emissive'],
};

const ALL_STANDARD_SLOTS = ['diffuse', 'reflection', 'glossiness', 'bump', 'normal', 'refl_dual', 'refraction', 'opacity', 'emissive'];

function parseArgs(argv) {
  const opts = { save: false, skipTemplate: false, render: false, newTab: false, dryRun: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--dir') opts.dir = argv[++i];
    else if (a === '--cdp-port') opts.cdpPort = Number(argv[++i]);
    else if (a === '--template') opts.template = argv[++i];
    else if (a === '--save') opts.save = true;
    else if (a === '--skip-template') opts.skipTemplate = true;
    else if (a === '--render') opts.render = true;
    else if (a === '--new-tab') opts.newTab = true;
    else if (a === '--dry-run') opts.dryRun = true;
  }
  if (!opts.dir) {
    throw new Error('Usage: node kujiale_realtime_editor.mjs --dir <material_dir> [--cdp-port <port>] [--template <name>] [--render] [--save] [--dry-run]');
  }
  return opts;
}

function resolveChannelPlan(spec, pbrDir) {
  const rawChannels = Array.isArray(spec.kujialeChannels) && spec.kujialeChannels.length > 0
    ? spec.kujialeChannels
    : (PRESET_CHANNEL_ROUTING[spec.preset] || ['diffuse', 'reflection', 'glossiness', 'bump']);

  const kjlDiffusePath = path.join(pbrDir, 'kjl_diffuse.png');
  const albedoPath = fs.existsSync(kjlDiffusePath) ? kjlDiffusePath : path.join(pbrDir, 'albedo.png');
  const reflPath = path.join(pbrDir, 'reflection.png');
  const glossPath = path.join(pbrDir, 'glossiness.png');
  const heightPath = path.join(pbrDir, 'height.png');
  const normalPath = path.join(pbrDir, 'normal.png');
  const opacityPath = path.join(pbrDir, 'opacity.png');
  const translucencyPath = path.join(pbrDir, 'translucency.png');
  const reflFrontPath = path.join(pbrDir, 'refl_front.png');
  const reflSidePath = path.join(pbrDir, 'refl_side.png');

  const toUpload = [];
  for (const ch of rawChannels) {
    if (ch === 'diffuse') {
      toUpload.push({ slot: 'diffuse', tabLabels: ['漫反射'], file: albedoPath, required: true });
    } else if (ch === 'reflection') {
      toUpload.push({ slot: 'reflection', tabLabels: ['反射'], file: reflPath, ensureMapMode: true, required: true });
    } else if (ch === 'refl_dual') {
      // Velvet dual-angle falloff reflection (refl_front.png + refl_side.png)
      toUpload.push({
        slot: 'refl_dual',
        tabLabels: ['反射'],
        file: fs.existsSync(reflFrontPath) ? reflFrontPath : reflPath,
        sideFile: fs.existsSync(reflSidePath) ? reflSidePath : null,
        ensureMapMode: true,
        required: true,
      });
    } else if (ch === 'glossiness') {
      toUpload.push({ slot: 'glossiness', tabLabels: ['反射光泽度'], file: glossPath, required: true });
    } else if (ch === 'bump') {
      toUpload.push({ slot: 'bump', tabLabels: ['凹凸'], file: heightPath, required: true });
    } else if (ch === 'normal') {
      toUpload.push({ slot: 'normal', tabLabels: ['凹凸'], file: normalPath, switchToNormal: true, required: true });
    } else if (ch === 'opacity') {
      // sheer_curtain uses high-key fine sheer map (translucency.png: 231-253) in Kujiale;
      // linen_lampshade uses full-res wide-dynamic opacity.png (70-255).
      const opFile = (spec.preset === 'sheer_curtain' && fs.existsSync(translucencyPath))
        ? translucencyPath
        : opacityPath;
      toUpload.push({ slot: 'opacity', tabLabels: ['不透明度', '透明', '透光'], file: opFile, optionalTab: true, required: true });
    } else if (ch === 'refraction') {
      // translucent_stone & linen_lampshade translucency/refraction slot -> translucency.png
      toUpload.push({ slot: 'refraction', tabLabels: ['折射', '透光', '透光度'], file: translucencyPath, ensureMapMode: true, optionalTab: true, required: true });
    } else if (ch === 'emissive') {
      toUpload.push({ slot: 'emissive', tabLabels: ['自发光', '发光'], file: path.join(pbrDir, 'albedo.png'), ensureMapMode: true, optionalTab: true, required: true });
    }
  }

  // Validate required files exist
  for (const item of toUpload) {
    if (item.required && !fs.existsSync(item.file)) {
      throw new Error(`Missing PBR map for slot [${item.slot}]: ${item.file}`);
    }
    if (item.sideFile && !fs.existsSync(item.sideFile)) {
      throw new Error(`Missing secondary PBR map for slot [${item.slot}]: ${item.sideFile}`);
    }
  }

  const activeSet = new Set(rawChannels);
  const skipped = ALL_STANDARD_SLOTS.filter((s) => !activeSet.has(s) && (
    s === 'reflection' || s === 'glossiness' || s === 'bump' || s === 'normal'
  ));
  // Refine skipped list so normal doesn't show skipped when bump is used (and vice versa), nor reflection when refl_dual is used
  const cleanSkipped = skipped.filter((s) => {
    if (s === 'bump' && activeSet.has('normal')) return false;
    if (s === 'normal' && activeSet.has('bump')) return false;
    if (s === 'reflection' && activeSet.has('refl_dual')) return false;
    return true;
  });

  return { rawChannels, toUpload, skipped: cleanSkipped };
}

async function discoverCdpPort() {
  const bin = process.platform === 'win32' ? 'kjl-cli.cmd' : 'kjl-cli';
  for (let i = 0; i < 10; i++) {
    try {
      const raw = execFileSync(bin, ['page', 'status'], { encoding: 'utf-8', shell: process.platform === 'win32' });
      const parsed = JSON.parse(raw);
      const port = parsed?.data?.cdpPort;
      if (port) return Number(port);
    } catch {}
    await sleep(1500);
  }
  throw new Error('No running kjl-cli browser found (cdpPort missing).');
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CdpClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.nextId = 1;
    this.pending = new Map();
  }
  async connect() {
    await new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.wsUrl);
      this.ws.addEventListener('open', resolve, { once: true });
      this.ws.addEventListener('error', reject, { once: true });
      this.ws.addEventListener('message', (ev) => {
        const msg = JSON.parse(String(ev.data));
        if (msg.id && this.pending.has(msg.id)) {
          const { res, rej } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) rej(new Error(msg.error.message || JSON.stringify(msg.error)));
          else res(msg.result);
        }
      });
    });
  }
  send(method, params = {}, timeoutMs = 15000) {
    const id = this.nextId++;
    return new Promise((res, rej) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        rej(new Error(`CDP timeout on ${method}`));
      }, timeoutMs);
      this.pending.set(id, {
        res: (v) => { clearTimeout(timer); res(v); },
        rej: (e) => { clearTimeout(timer); rej(e); },
      });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async evalJson(expression) {
    const r = await this.send('Runtime.evaluate', {
      expression: `JSON.stringify((() => { ${expression} })())`,
      returnByValue: true,
    });
    if (r.exceptionDetails) {
      throw new Error(r.exceptionDetails.text || JSON.stringify(r.exceptionDetails));
    }
    return r.result?.value ? JSON.parse(r.result.value) : null;
  }
  async clickAt(x, y) {
    await this.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y });
    await this.send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
    await this.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
  }
  close() {
    try { this.ws?.close(); } catch {}
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const matDir = path.resolve(opts.dir);
  const spec = JSON.parse(fs.readFileSync(path.join(matDir, 'kujiale_upload_spec.json'), 'utf-8'));
  const pbrDir = path.join(matDir, 'pbr');
  const templateName = opts.template || PRESET_TO_TEMPLATE[spec.preset] || '万能模板';
  const renderCategory = PRESET_TO_RENDER_CATEGORY[spec.preset] || '板材材质';
  const plan = resolveChannelPlan(spec, pbrDir);

  if (opts.dryRun) {
    console.log(JSON.stringify({
      ok: true,
      dryRun: true,
      preset: spec.preset,
      template: templateName,
      renderCategory,
      dimensions: [spec.width_mm, spec.length_mm],
      channels: plan.rawChannels,
      toUpload: plan.toUpload.map((it) => ({
        slot: it.slot,
        tabs: it.tabLabels,
        file: path.basename(it.file),
        ...(it.sideFile ? { sideFile: path.basename(it.sideFile) } : {}),
        ...(it.switchToNormal ? { bumpSubMode: 'normal' } : {}),
      })),
      skipped: plan.skipped,
    }, null, 2));
    return;
  }

  const cdpPort = opts.cdpPort || (await discoverCdpPort());
  const editorUrl = 'https://www.kujiale.com/pub/saas/brandgoods/material/realtime/editor?tooltype=site';

  async function openFreshTab() {
    const resp = await fetch(`http://127.0.0.1:${cdpPort}/json/new?${encodeURIComponent(editorUrl)}`, { method: 'PUT' });
    const created = await resp.json();
    await sleep(4500);
    return created;
  }

  let target = null;
  if (!opts.newTab) {
    const targets = await (await fetch(`http://127.0.0.1:${cdpPort}/json`)).json();
    target = targets.find((t) => t.type === 'page' && String(t.url).includes('material/realtime/editor'));
  }
  if (!target?.webSocketDebuggerUrl) {
    target = await openFreshTab();
  }

  let cdp = new CdpClient(target.webSocketDebuggerUrl);
  await cdp.connect();
  try {
    try {
      await cdp.send('DOM.enable', {}, 4000);
    } catch {
      // Existing tab renderer is stuck; transparently open a fresh clean editor tab
      cdp.close();
      target = await openFreshTab();
      cdp = new CdpClient(target.webSocketDebuggerUrl);
      await cdp.connect();
      await cdp.send('DOM.enable', {}, 10000);
    }
    await cdp.send('Runtime.enable');
    // Wait until template list AND 漫反射 channel tab both render cleanly
    for (let i = 0; i < 45; i++) {
      const ready = await cdp.evalJson(`return document.body && document.body.innerText.includes('材质模板') && document.body.innerText.includes('漫反射');`);
      if (ready) break;
      await sleep(500);
    }

    // Dismiss onboarding tooltips if visible
    await cdp.evalJson(`
      for (const lbl of ['知道了', '不再提示']) {
        const b = Array.from(document.querySelectorAll('button, span, div')).find(e => e.children.length === 0 && (e.textContent||'').trim() === lbl);
        if (b) b.click();
      }
      return true;
    `);
    await sleep(250);

    // 1. Select template (switch left sidebar to 全部 first if template isn't currently visible)
    if (!opts.skipTemplate) {
      let pt = await cdp.evalJson(`
        const el = Array.from(document.querySelectorAll('span')).find(s => (s.textContent||'').trim() === ${JSON.stringify(templateName)});
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x + r.width / 2, y: r.y - 45 };
      `);
      if (!pt) {
        const allCat = await cdp.evalJson(`
          const el = Array.from(document.querySelectorAll('*')).find(e => e.children.length === 0 && (e.textContent||'').trim() === '全部' && e.getBoundingClientRect().x < 80);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        `);
        if (allCat) {
          await cdp.clickAt(allCat.x, allCat.y);
          await sleep(1200);
        }
        pt = await cdp.evalJson(`
          const el = Array.from(document.querySelectorAll('span')).find(s => (s.textContent||'').trim() === ${JSON.stringify(templateName)});
          if (!el) return null;
          const card = el.closest('div')?.parentElement;
          if (card) card.scrollIntoView({ block: 'center' });
          const r = el.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y - 45 };
        `);
      }
      if (pt) {
        await cdp.clickAt(pt.x, pt.y);
        await sleep(1200);
        // Confirm overwrite dialog if prompted
        const okBtn = await cdp.evalJson(`
          const b = Array.from(document.querySelectorAll('button')).find(x => ['确定','确认','继续'].includes((x.innerText||'').trim()));
          if (!b) return null;
          const r = b.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        `);
        if (okBtn) {
          await cdp.clickAt(okBtn.x, okBtn.y);
          await sleep(2600);
        } else {
          await sleep(1600);
        }
      }
    }

    async function clickChannelTabAny(labels, optional = false) {
      for (const label of labels) {
        const pt = await cdp.evalJson(`
          const els = Array.from(document.querySelectorAll('*')).filter(e => e.children.length === 0 && (e.textContent||'').trim() === ${JSON.stringify(label)});
          const top = els.find(e => { const r = e.getBoundingClientRect(); return r.x > 700 && r.y > 100 && r.y < 195; });
          if (!top) return null;
          top.scrollIntoView({ inline: 'center', block: 'nearest' });
          const r = top.getBoundingClientRect();
          return { label: ${JSON.stringify(label)}, x: r.x + r.width / 2, y: r.y + r.height / 2 };
        `);
        if (pt) {
          await cdp.clickAt(pt.x, pt.y);
          await sleep(550);
          return pt.label;
        }
      }
      if (optional) return null;
      throw new Error(`Channel tab not found: ${labels.join(' / ')}`);
    }

    async function clickChannelTab(label) {
      return clickChannelTabAny([label], false);
    }

    async function ensureChannelMapMode(sectionLabel) {
      await cdp.evalJson(`
        const els = Array.from(document.querySelectorAll('*')).filter(e => e.children.length === 0 && (e.textContent||'').trim() === ${JSON.stringify(sectionLabel)});
        const h = els.find(e => e.getBoundingClientRect().x > 750 && e.getBoundingClientRect().y > 260);
        if (h) h.click();
        return !!h;
      `);
      await sleep(300);
      await cdp.evalJson(`
        const labels = Array.from(document.querySelectorAll('label, span')).filter(e => (e.textContent||'').trim() === '贴图');
        const visible = labels.find(e => { const r = e.getBoundingClientRect(); return r.x > 750 && r.y > 320 && r.width > 0; });
        if (visible) visible.click();
        return !!visible;
      `);
      await sleep(300);
    }

    async function setChannelFile(filePath, channelLabel, inputIndexOverride = null) {
      const expectedStem = path.basename(filePath, path.extname(filePath)).toLowerCase();
      // Wait for any previous upload to settle first
      for (let w = 0; w < 30; w++) {
        const busy = await cdp.evalJson(`
          const p = document.querySelector('.tui-tabs-pane-active');
          return p ? (p.innerText || '').includes('上传中') : false;
        `);
        if (!busy) break;
        await sleep(500);
      }

      const tryUploadViaIndex = async (pickMode) => {
        const { root } = await cdp.send('DOM.getDocument', { depth: -1 });
        const { nodeId: activePaneId } = await cdp.send('DOM.querySelector', {
          nodeId: root.nodeId,
          selector: '.tui-tabs-pane-active',
        });
        const scopeId = activePaneId || root.nodeId;
        const { nodeIds } = await cdp.send('DOM.querySelectorAll', {
          nodeId: scopeId,
          selector: 'input[type="file"]',
        });
        if (!nodeIds || nodeIds.length === 0) throw new Error(`No input[type=file] found on tab: ${channelLabel}`);
        let targetNodeId;
        if (typeof pickMode === 'number') {
          targetNodeId = nodeIds[Math.min(pickMode, nodeIds.length - 1)];
        } else {
          targetNodeId = pickMode ? nodeIds[nodeIds.length - 1] : nodeIds[0];
        }
        await cdp.send('DOM.setFileInputFiles', { nodeId: targetNodeId, files: [filePath] });

        // Poll until upload finishes (allow up to 50s for 2K PNGs) AND active pane reflects uploaded filename
        for (let i = 0; i < 85; i++) {
          await sleep(600);
          const st = await cdp.evalJson(`
            const p = document.querySelector('.tui-tabs-pane-active');
            const txt = p ? (p.innerText || '').replace(/\\s+/g, ' ').trim() : '';
            return { txt, uploading: txt.includes('上传中'), isDefault: txt.includes('默认贴图') };
          `);
          if (!st) continue;
          const lower = st.txt.toLowerCase();
          // Kujiale sometimes truncates middle chars like "kjl_diffu e", so check prefix 4+ chars too
          const prefix = expectedStem.slice(0, Math.min(5, expectedStem.length));
          if (!st.uploading && !st.isDefault && (lower.includes(expectedStem) || lower.includes(prefix))) {
            return { verified: true, paneText: st.txt, inputCount: nodeIds.length };
          }
        }
        const finalSt = await cdp.evalJson(`
          const p = document.querySelector('.tui-tabs-pane-active');
          return p ? (p.innerText || '').replace(/\\s+/g, ' ').trim() : '';
        `);
        return { verified: false, paneText: finalSt, inputCount: nodeIds.length };
      };

      if (inputIndexOverride !== null) {
        const res = await tryUploadViaIndex(inputIndexOverride);
        if (!res.verified) {
          throw new Error(`Channel [${channelLabel}] upload failed verification (pane still shows: "${res.paneText}")`);
        }
        return res;
      }

      // Prefer the explicit "上传" button's file input (last input in active pane); fallback to dropzone input[0]
      let res = await tryUploadViaIndex(true);
      if (!res.verified) {
        res = await tryUploadViaIndex(false);
      }
      if (!res.verified) {
        throw new Error(`Channel [${channelLabel}] upload failed verification (pane still shows: "${res.paneText}")`);
      }
      return res;
    }

    // 2..N Execute per-preset channel routing (Items 5, 6, 7 — skips unmapped template channels!)
    const uploaded = [];
    const skippedTabs = [...plan.skipped];
    for (const item of plan.toUpload) {
      const matchedTab = await clickChannelTabAny(item.tabLabels, Boolean(item.optionalTab));
      if (!matchedTab) {
        skippedTabs.push(`${item.slot}(tab_unavailable:${item.tabLabels.join('/')})`);
        continue;
      }
      if (item.ensureMapMode) {
        await ensureChannelMapMode(matchedTab);
      }
      if (item.switchToNormal) {
        await cdp.evalJson(`
          const opts = Array.from(document.querySelectorAll('label, span, button')).filter(e => ['法线','法线贴图'].includes((e.textContent||'').trim()));
          const vis = opts.find(e => { const r = e.getBoundingClientRect(); return r.x > 750 && r.y > 160 && r.width > 0; });
          if (vis) vis.click();
          return !!vis;
        `);
        await sleep(300);
      }

      if (item.slot === 'refl_dual') {
        // Velvet dual-angle reflection — attempt falloff mode toggle, upload front + side
        const falloffEnabled = await cdp.evalJson(`
          const opts = Array.from(document.querySelectorAll('label, span, button')).filter(e => ['衰减','双角度','菲涅耳衰减'].includes((e.textContent||'').trim()));
          const vis = opts.find(e => { const r = e.getBoundingClientRect(); return r.x > 750 && r.y > 180 && r.width > 0; });
          if (vis) { vis.click(); return true; }
          return false;
        `);
        if (falloffEnabled) await sleep(350);

        const rFront = await setChannelFile(item.file, '反射(正面)');
        uploaded.push({ slot: 'refl_front', channel: matchedTab, file: path.basename(item.file), verified: rFront.verified, paneText: rFront.paneText });

        if (item.sideFile) {
          // Look for secondary/侧面反射 sub-tab or second upload group in active pane
          const clickedSide = await cdp.evalJson(`
            const els = Array.from(document.querySelectorAll('label, span, button, div')).filter(e => e.children.length === 0 && ['侧面反射','侧反射','掠射','背面'].includes((e.textContent||'').trim()));
            const vis = els.find(e => { const r = e.getBoundingClientRect(); return r.x > 750 && r.y > 180 && r.width > 0; });
            if (vis) { vis.click(); return true; }
            return false;
          `);
          if (clickedSide) {
            await sleep(400);
            const rSide = await setChannelFile(item.sideFile, '反射(侧面)');
            uploaded.push({ slot: 'refl_side', channel: `${matchedTab}(侧面)`, file: path.basename(item.sideFile), verified: rSide.verified, paneText: rSide.paneText });
          } else if (rFront.inputCount >= 4) {
            // Dual dropzone exposed simultaneously in same pane
            const rSide = await setChannelFile(item.sideFile, '反射(侧面)', rFront.inputCount - 1);
            uploaded.push({ slot: 'refl_side', channel: `${matchedTab}(侧面)`, file: path.basename(item.sideFile), verified: rSide.verified, paneText: rSide.paneText });
          } else {
            uploaded.push({ slot: 'refl_side', channel: `${matchedTab}(侧面)`, file: path.basename(item.sideFile), verified: false, note: 'Template exposes single reflection slot; enable 衰减 in 高级参数调节 to attach refl_side.png' });
          }
        }
      } else {
        const chTag = item.switchToNormal ? `${matchedTab}(法线)` : matchedTab;
        const rUp = await setChannelFile(item.file, chTag);
        uploaded.push({ slot: item.slot, channel: chTag, file: path.basename(item.file), verified: rUp.verified, paneText: rUp.paneText });
      }
    }

    // 5. Set real-world dimensions (长 = length_mm, 宽 = width_mm)
    const dimRects = await cdp.evalJson(`
      return Array.from(document.querySelectorAll('input'))
        .filter(i => (i.type === 'text' || i.type === 'number') && i.getBoundingClientRect().x > 760 && i.getBoundingClientRect().y > 65 && i.getBoundingClientRect().y < 125)
        .map(i => { const r = i.getBoundingClientRect(); return { val: i.value, x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, left: r.left }; });
    `);
    if (dimRects && dimRects.length >= 2) {
      if (spec.length_mm !== spec.width_mm) {
        const linkX = (dimRects[0].right + dimRects[1].left) / 2;
        const linkY = dimRects[0].y + dimRects[0].h / 2;
        await cdp.clickAt(linkX, linkY);
        await sleep(250);
      }
      await cdp.evalJson(`
        const inputs = Array.from(document.querySelectorAll('input'))
          .filter(i => (i.type === 'text' || i.type === 'number') && i.getBoundingClientRect().x > 760 && i.getBoundingClientRect().y > 65 && i.getBoundingClientRect().y < 125);
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        const vals = [${JSON.stringify(String(spec.width_mm))}, ${JSON.stringify(String(spec.length_mm))}];
        for (let idx = 0; idx < 2; idx++) {
          const inp = inputs[idx];
          inp.focus();
          setter.call(inp, vals[idx]);
          inp.dispatchEvent(new Event('input', { bubbles: true }));
          inp.dispatchEvent(new Event('change', { bubbles: true }));
          inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
          inp.blur();
        }
        return inputs.map(i => i.value);
      `);
      await sleep(400);
    }

    // Switch back to 漫反射 tab for clean display
    await clickChannelTab('漫反射');
    await sleep(1000);

    // Optional: trigger fresh cloud render (handles both initial 极速渲染 button and open preview box 重试/渲染 toggle)
    const parseRenderEnd = (b64) => {
      if (!b64) return null;
      const m = Buffer.from(b64, 'base64').slice(0, 900).toString('latin1').match(/"end_time":(\d+)/);
      return m ? m[1] : null;
    };
    const getRenderB64 = () => cdp.evalJson(`
      for (const e of document.querySelectorAll('div')) {
        const bg = getComputedStyle(e).backgroundImage || '';
        const idx = bg.indexOf('base64,');
        if (idx > 0 && bg.length > 20000) {
          let s = bg.slice(idx + 7);
          const q = s.search(/["')]/);
          if (q > 0) s = s.slice(0, q);
          return s;
        }
      }
      return null;
    `);
    const prevRenderEnd = parseRenderEnd(await getRenderB64());

    if (opts.render) {
      const rpt = await cdp.evalJson(`
        const fast = Array.from(document.querySelectorAll('*')).find(e => e.children.length === 0 && ['极速渲染','重试'].includes((e.textContent||'').trim()));
        if (fast) { const r = fast.getBoundingClientRect(); return { kind: 'direct', x: r.x + r.width / 2, y: r.y + r.height / 2 }; }
        const topR = Array.from(document.querySelectorAll('div, span, button')).find(e => e.children.length === 0 && (e.textContent||'').trim() === '渲染' && e.getBoundingClientRect().y < 60);
        if (topR) { const r = topR.getBoundingClientRect(); return { kind: 'toggle', x: r.x + r.width / 2, y: r.y + r.height / 2 }; }
        return null;
      `);
      if (rpt) {
        await cdp.clickAt(rpt.x, rpt.y);
        if (rpt.kind === 'toggle') {
          await sleep(600);
          const stillOpen = await getRenderB64();
          if (!stillOpen) await cdp.clickAt(rpt.x, rpt.y);
        }
        for (let w = 0; w < 25; w++) {
          await sleep(1000);
          const cur = await getRenderB64();
          const curEnd = parseRenderEnd(cur);
          if (cur && curEnd && curEnd !== prevRenderEnd) break;
        }
      }
    }

    // Optional: click 保存, fill 材质名称 + pick official 渲染分类, and confirm save!
    let saveResult = null;
    if (opts.save) {
      const spt = await cdp.evalJson(`
        const el = Array.from(document.querySelectorAll('button, span, div')).find(e => e.children.length === 0 && (e.textContent||'').trim() === '保存' && e.getBoundingClientRect().y > 800);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
      `);
      if (spt) {
        await cdp.clickAt(spt.x, spt.y);
        await sleep(1200);
        const targetCat = PRESET_TO_RENDER_CATEGORY[spec.preset] || '板材材质';
        const saveName = `${spec.displayName}-4通道PBR`;
        await cdp.evalJson(`
          const inp = Array.from(document.querySelectorAll('input')).find(i => i.value === 'albedo' || (i.getBoundingClientRect().x > 300 && i.getBoundingClientRect().x < 700 && i.getBoundingClientRect().y > 300 && i.getBoundingClientRect().y < 520));
          if (inp) {
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            inp.focus();
            setter.call(inp, ${JSON.stringify(saveName)});
            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
            inp.blur();
          }
          return true;
        `);
        await sleep(300);
        const ddPt = await cdp.evalJson(`
          const inp = Array.from(document.querySelectorAll('input')).find(i => (i.placeholder||'').includes('请选择'));
          if (!inp) return null;
          const r = inp.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        `);
        let pickedCat = null;
        if (ddPt) {
          await cdp.clickAt(ddPt.x, ddPt.y);
          await sleep(500);
          const pickPt = await cdp.evalJson(`
            const all = Array.from(document.querySelectorAll('li, [role=option], [class*=option], [class*=menu-item], [class*=MenuItem]'))
              .filter(e => e.children.length <= 2 && (e.innerText||'').trim().length > 0 && e.getBoundingClientRect().width > 40 && e.getBoundingClientRect().height > 16 && e.getBoundingClientRect().height < 55);
            const targetEl = all.find(e => e.innerText.trim() === ${JSON.stringify(targetCat)})
              || all.find(e => e.innerText.trim().includes(${JSON.stringify(targetCat)}))
              || all.find(e => e.getBoundingClientRect().y > 450);
            if (!targetEl) return null;
            targetEl.scrollIntoView({ block: 'center' });
            const r = targetEl.getBoundingClientRect();
            return { text: targetEl.innerText.trim(), x: r.x + r.width/2, y: r.y + r.height/2 };
          `);
          if (pickPt) {
            pickedCat = pickPt.text;
            await cdp.clickAt(pickPt.x, pickPt.y);
            await sleep(400);
          }
        }
        const submitPt = await cdp.evalJson(`
          const btns = Array.from(document.querySelectorAll('button')).filter(b => (b.innerText||'').trim() === '保存');
          const m = btns.find(b => { const r = b.getBoundingClientRect(); return r.y > 450 && r.y < 850; });
          if (!m) return null;
          const r = m.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        `);
        if (submitPt) {
          await cdp.clickAt(submitPt.x, submitPt.y);
          await sleep(3000);
        }
        saveResult = { savedName: saveName, renderCategory: pickedCat };
      }
    }

    const finalDims = await cdp.evalJson(`
      return Array.from(document.querySelectorAll('input'))
        .filter(i => (i.type === 'text' || i.type === 'number') && i.getBoundingClientRect().x > 760 && i.getBoundingClientRect().y > 65 && i.getBoundingClientRect().y < 125)
        .map(i => i.value);
    `);

    // Wait for cloud render to finish if triggered, then extract full-res 1024x768 V-Ray render + editor screenshot
    for (let w = 0; w < 25; w++) {
      const busy = await cdp.evalJson(`
        const t = document.body ? (document.body.innerText || '') : '';
        return t.includes('渲染中') || t.includes('上传中');
      `);
      if (!busy) break;
      await sleep(600);
    }
    await sleep(1200);

    let fullRenderPath = null;
    try {
      const b64 = await cdp.evalJson(`
        for (const e of document.querySelectorAll('div')) {
          const bg = getComputedStyle(e).backgroundImage || '';
          const idx = bg.indexOf('base64,');
          if (idx > 0 && bg.length > 20000) {
            let s = bg.slice(idx + 7);
            const q = s.search(/["')]/);
            if (q > 0) s = s.slice(0, q);
            return s;
          }
        }
        return null;
      `);
      if (b64) {
        fullRenderPath = path.join(matDir, 'kjl_render_1024x768.jpg');
        fs.writeFileSync(fullRenderPath, Buffer.from(b64, 'base64'));
      }
    } catch {}

    // Capture crisp 1440x1000 live editor screenshot
    const previewPath = path.join(matDir, 'kjl_realtime_3d_preview.png');
    try {
      await cdp.send('Page.enable');
      await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
      await sleep(500);
      const { data } = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(previewPath, Buffer.from(data, 'base64'));
      await cdp.send('Emulation.clearDeviceMetricsOverride');
    } catch {}

    console.log(JSON.stringify({
      ok: true,
      cdpPort,
      template: templateName,
      finalDims,
      uploaded,
      skipped: skippedTabs,
      previewPath,
      fullRenderPath,
      saveTriggered: Boolean(opts.save),
      saveResult,
    }, null, 2));
  } finally {
    cdp.close();
  }
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
