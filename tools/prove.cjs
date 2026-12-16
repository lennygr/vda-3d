// Prove del visualizzatore (workflow prove-sito): node tools/prove.cjs <indirizzo> <cartella risultati>
// Chrome headless con rendering software: gli FPS non contano, si misurano richieste, MB, livelli scaricati,
// draw call e triangoli dell'ultimo fotogramma disegnato, memoria JS e tempo per finire di caricare.
const { chromium } = require('playwright-core');
const fs = require('fs'), path = require('path');
const [, , BASE, OUT] = process.argv;
fs.mkdirSync(OUT, { recursive: true });
const VIEWS = JSON.parse(process.env.VIEWS || '{}');
if (!Object.keys(VIEWS).length) Object.assign(VIEWS, { orta: '453807,5071732,3000,200,35', stresa: '463534,5081822,4000,250,30', macugnaga: '419890,5091123,7000,270,25', biella: '425944,5046267,2500,0,40', domodossola: '445369,5107068,5000,180,30', novara: '470440,5032567,3000,0,45' });
const DEVICES = {
  pc: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  tel: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }
};
const SETTLE_MAX = 150e3;
// qualità fissa «Media» per confronti ripetibili (con il rendering software la qualità Auto dipende dal caso)
const QHOOK = `try { localStorage.setItem('vda-q', '1'); localStorage.setItem('pn-q', '1'); } catch (e) {}`;
const sleep = ms => new Promise(r => setTimeout(r, ms));

// draw call e triangoli per fotogramma (pass delle ombre compreso)
const GLHOOK = `(() => {
  const S = window.__gl = { frames: 0, last: { calls: 0, tris: 0 }, max: { calls: 0, tris: 0 } };
  let cur = { calls: 0, tris: 0 };
  const raf = window.requestAnimationFrame.bind(window);
  const flush = () => { if (cur.calls) { S.frames++; S.last = cur; S.max.calls = Math.max(S.max.calls, cur.calls); S.max.tris = Math.max(S.max.tris, cur.tris); } cur = { calls: 0, tris: 0 }; raf(flush); };
  raf(flush);
  const prim = (m, c, n = 1) => (m === 4 ? c / 3 : m === 5 ? Math.max(0, c - 2) : 0) * n;
  for (const C of [window.WebGL2RenderingContext, window.WebGLRenderingContext]) {
    if (!C) continue; const p = C.prototype, de = p.drawElements, da = p.drawArrays, dei = p.drawElementsInstanced, dai = p.drawArraysInstanced;
    p.drawElements = function (m, c, t, o) { cur.calls++; cur.tris += prim(m, c); return de.call(this, m, c, t, o); };
    p.drawArrays = function (m, f, c) { cur.calls++; cur.tris += prim(m, c); return da.call(this, m, f, c); };
    if (dei) p.drawElementsInstanced = function (m, c, t, o, n) { cur.calls++; cur.tris += prim(m, c, n); return dei.call(this, m, c, t, o, n); };
    if (dai) p.drawArraysInstanced = function (m, f, c, n) { cur.calls++; cur.tris += prim(m, c, n); return dai.call(this, m, f, c, n); };
  }
})();`;

function netLog(page) {
  const L = { req: 0, done: 0, failed: 0, aborted: 0, s404: 0, bytes: 0, pending: new Set(), lastChange: Date.now(), byKind: {}, errors: [] };
  const kind = u => {
    let m;
    if ((m = u.match(/(?:vda-3d-orto|orto)\/(\d+)\//))) return 'foto' + m[1];
    if ((m = u.match(/\/t\/(\d+)\//))) return 'terreno' + m[1];
    if ((m = u.match(/\/c\/(\d+)\//))) return 'colori' + m[1];
    if (/\/f\/\d+_\d+\.png/.test(u)) return 'oggetti';
    return 'altro';
  };
  page.on('request', r => { L.req++; L.pending.add(r); L.lastChange = Date.now(); });
  page.on('requestfailed', r => { L.pending.delete(r); L.lastChange = Date.now(); const t = r.failure() && r.failure().errorText || ''; if (/ABORT/i.test(t)) L.aborted++; else { L.failed++; L.errors.push(t + ' ' + r.url()); } });
  page.on('requestfinished', async r => {
    L.pending.delete(r); L.lastChange = Date.now(); L.done++;
    const res = await r.response().catch(() => null); if (!res) return;
    const k = kind(r.url()), e = L.byKind[k] || (L.byKind[k] = { n: 0, kb: 0, s404: 0 });
    if (res.status() === 404) { L.s404++; e.s404++; return; }
    const sz = +(res.headers()['content-length'] || 0) || (await r.sizes().catch(() => ({ responseBodySize: 0 }))).responseBodySize;
    e.n++; e.kb += sz / 1024; L.bytes += sz;
  });
  return L;
}

async function snap(page, L, t0) {
  const s = await page.evaluate(() => ({ gl: window.__gl && { last: window.__gl.last, max: window.__gl.max, frames: window.__gl.frames }, net: document.querySelector('#net').textContent, q: document.querySelector('#q').textContent,
    heapMB: performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : null,
    qual: (document.querySelector('[data-ql=auto]') || {}).textContent })).catch(e => ({ err: String(e) }));
  return { s: Math.round((Date.now() - t0) / 1000), richieste: L.req, MB: +(L.bytes / 1e6).toFixed(1), in_corso: L.pending.size, s404: L.s404, falliti: L.failed, annullati: L.aborted, ...s };
}

async function run(browser, dev, view) {
  const ctx = await browser.newContext(DEVICES[dev]);
  ctx.setDefaultTimeout(90e3);
  await ctx.addInitScript(GLHOOK); await ctx.addInitScript(QHOOK);
  try { return await run1(ctx, dev, view); } finally { await ctx.close().catch(() => {}); }
}
async function run1(ctx, dev, view) {
  const page = await ctx.newPage(), L = netLog(page), logs = [];
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') logs.push(m.type() + ': ' + m.text().slice(0, 200)); });
  page.on('pageerror', e => logs.push('pageerror: ' + e.message));
  const t0 = Date.now(), serie = [];
  await page.goto(BASE + '#' + VIEWS[view], { waitUntil: 'domcontentloaded', timeout: 90e3 });
  await page.waitForSelector('#load.gone', { timeout: 90e3 }).catch(() => logs.push('base non caricata in 90 s'));
  let shot15 = false, quiet = 0, finito = null;
  while (Date.now() - t0 < SETTLE_MAX) {
    await sleep(1000);
    const el = (Date.now() - t0) / 1000;
    if (!shot15 && el >= 15) { shot15 = true; await page.screenshot({ path: path.join(OUT, `${dev}-${view}-15s.jpg`), type: 'jpeg', quality: 70 }); serie.push(await snap(page, L, t0)); }
    const net = await page.textContent('#net').catch(() => '');
    quiet = L.pending.size === 0 && /caricati/.test(net) && Date.now() - L.lastChange > 1500 ? quiet + 1 : 0;
    if (quiet >= 4) { finito = Math.round(el - 4); break; }
    if ([30, 60, 90, 120].some(x => Math.abs(el - x) < 0.6)) serie.push(await snap(page, L, t0));
  }
  const fine = await snap(page, L, t0);
  await page.screenshot({ path: path.join(OUT, `${dev}-${view}-fine.jpg`), type: 'jpeg', quality: 72 });
  const r = { dev, view, finito_s: finito, fine, serie, perTipo: Object.fromEntries(Object.entries(L.byKind).sort().map(([k, v]) => [k, { n: v.n, MB: +(v.kb / 1024).toFixed(2), s404: v.s404 }])), errori: L.errors.slice(0, 10), console: logs.slice(0, 15) };
  return r;
}

// volo: entra in Volo, razzo, picchiata, cabrata, poi giù fino a toccare terra; letture dell'HUD
async function flight(browser, dev, view) {
  const ctx = await browser.newContext(DEVICES[dev]);
  ctx.setDefaultTimeout(90e3);
  await ctx.addInitScript(GLHOOK); await ctx.addInitScript(QHOOK);
  try { return await flight1(ctx, dev, view); } finally { await ctx.close().catch(() => {}); }
}
async function flight1(ctx, dev, view) {
  const page = await ctx.newPage(), logs = [];
  page.on('pageerror', e => logs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') logs.push('error: ' + m.text().slice(0, 200)); });
  await page.goto(BASE + '#' + VIEWS[view], { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#load.gone', { timeout: 60e3 });
  await sleep(8000);
  const hud = async l => ({ l, q: await page.textContent('#q'), modo: await page.getAttribute('[data-mode][aria-pressed=true]', 'data-mode'), toast: await page.$eval('#toast', e => e.textContent).catch(() => null) });
  const out = [];
  const tap = async sel => { if (dev === 'tel') await page.tap(sel); else await page.click(sel); };
  await tap('[data-mode=fly]');
  const elytra = await page.$('#rk');
  if (!elytra) return { dev, view, nota: 'versione senza ali: prova del volo saltata' };
  await sleep(2000); out.push(await hud('planata 2 s'));
  if (dev === 'tel') await page.tap('#rk'); else await page.keyboard.press('Space');
  await sleep(2500); out.push(await hud('dopo il razzo'));
  await page.screenshot({ path: path.join(OUT, `${dev}-${view}-volo.jpg`), type: 'jpeg', quality: 72 });
  if (dev === 'pc') {
    await page.keyboard.down('KeyS'); await sleep(1500); await page.keyboard.up('KeyS'); out.push(await hud('cabrata 1,5 s'));
    await page.keyboard.down('KeyW'); await sleep(3000); out.push(await hud('picchiata 3 s'));
    const t0 = Date.now();
    while (Date.now() - t0 < 120e3 && (await page.getAttribute('[data-mode][aria-pressed=true]', 'data-mode')) === 'fly') await sleep(500);
    await page.keyboard.up('KeyW');
    out.push(await hud(`a terra dopo ${Math.round((Date.now() - t0) / 1000)} s`));
    await page.screenshot({ path: path.join(OUT, `${dev}-${view}-atterrato.jpg`), type: 'jpeg', quality: 72 });
    await page.keyboard.press('KeyR'); await sleep(2500); out.push(await hud('decollo con razzo da terra'));
  }
  return { dev, view, letture: out, console: logs };
}

const launch = () => chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--enable-precise-memory-info'] });
async function fresh(fn) { const b = await launch(); try { return await fn(b); } finally { await b.close().catch(() => {}); } }   // un browser per prova: una pagina bloccata non rallenta le altre
(async () => {
  const res = { url: BASE, quando: new Date().toISOString(), viste: [], volo: [] };
  for (const dev of ['pc', 'tel']) for (const view of Object.keys(VIEWS)) {
    try { res.viste.push(await fresh(b => run(b, dev, view))); } catch (e) { res.viste.push({ dev, view, errore: String(e) }); }
    fs.writeFileSync(path.join(OUT, 'risultati.json'), JSON.stringify(res, null, 1));
    console.log(dev, view, JSON.stringify(res.viste.at(-1).fine || res.viste.at(-1)));
  }
  for (const [dev, view] of [['pc', Object.keys(VIEWS)[0]], ['tel', Object.keys(VIEWS)[2] || Object.keys(VIEWS)[0]]]) {
    try { res.volo.push(await fresh(b => flight(b, dev, view))); } catch (e) { res.volo.push({ dev, view, errore: String(e) }); }
    console.log('volo', JSON.stringify(res.volo.at(-1)));
  }
  fs.writeFileSync(path.join(OUT, 'risultati.json'), JSON.stringify(res, null, 1));
})();
