/* ---------- place names: labels on the terrain and search ---------- */
let NAMES = null, shown = [], labT = 0, labDirty = true;
const labEl = $('#lab'), v3 = new THREE.Vector3(), labM = new THREE.Matrix4();
const CLS_IT = ['Città', 'Comune', 'Paese', 'Frazione', 'Cima', 'Colle', 'Rifugio', 'Bivacco', 'Lago', 'Ghiacciaio'];
const norm = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function initNames(J) {
  NAMES = J.p.map(([c, E, Nn, ele, w, name, alt]) => {
    let imp, maxd;                                 // importance (0..1) and farthest distance at which the name is shown (m)
    if (c === 0) { imp = 1; maxd = 3e5; }
    else if (c === 1) { imp = .8; maxd = 4.5e4; }
    else if (c === 2) { imp = .55; maxd = 1.6e4; }
    else if (c === 3) { imp = .3; maxd = 6e3; }
    else if (c === 4) { const e = ele || 2000; imp = Math.min(.98, Math.max(.3, (e - 1500) / 3300)); maxd = e >= 4000 ? 3e5 : e >= 3500 ? 7e4 : e >= 3000 ? 3.5e4 : e >= 2500 ? 1.6e4 : 8e3; }
    else if (c === 5) { imp = .4; maxd = 1e4; }
    else if (c === 6) { imp = .45; maxd = 1.2e4; }
    else if (c === 7) { imp = .35; maxd = 7e3; }
    else if (c === 8) { imp = Math.min(.75, .3 + Math.log10(1 + w) / 4); maxd = w > 50 ? 4e4 : w > 5 ? 1.4e4 : 6e3; }
    else { imp = Math.min(.8, .35 + Math.log10(1 + w) / 5); maxd = w > 300 ? 7e4 : w > 50 ? 3e4 : 1.2e4; }
    const sh = name.split(/ [/-] /)[0];
    return { c, x: E - Xc, z: Yc - Nn, ele, w, name, sh, key: norm(name + '|' + (alt || '')), sk: norm(sh), imp, maxd, h: null, ht: -1e9, el: null };
  });
}
function nameHeight(n, now) {
  if (now - n.ht > 1500) {                         // terrain refines while loading: resample now and then
    const h = heightAt(n.x, n.z); n.ht = now;
    n.h = (n.c === 4 || n.c === 5) && n.ele ? Math.max(n.ele, h ?? 0) : h;
  }
  return n.h;
}
function occluded(n, cam) {
  const ox = cam.x, oy = cam.y, oz = cam.z, tx = n.x, ty = n.y + 8 * exag, tz = n.z;
  const L = Math.hypot(tx - ox, tz - oz), steps = Math.min(60, Math.max(10, L / 120 | 0));
  for (let i = 1; i < steps; i++) {
    const f = (i / steps) * 0.985, h = heightAt(ox + (tx - ox) * f, oz + (tz - oz) * f);
    if (h !== null && h * exag > oy + (ty - oy) * f + 1) return true;
  }
  return false;
}
function labelHtml(n) {
  const el = document.createElement('b'); el.className = 'c' + n.c;
  el.textContent = (n.c === 4 ? '▲ ' : '') + n.sh;
  if ((n.c === 4 || n.c === 5) && n.ele) { const i = document.createElement('i'); i.textContent = n.ele.toLocaleString('it-IT'); el.append(i); }
  return el;
}
function placeLabel(n) {
  v3.set(n.x, n.y, n.z).project(camera);
  n.sx = (v3.x + 1) / 2 * innerWidth; n.sy = (1 - v3.y) / 2 * innerHeight;
  n.el.style.transform = `translate(${n.sx.toFixed(1)}px,${n.sy.toFixed(1)}px) translate(-50%,-100%) translateY(-3px)`;
  return v3.z < 1;
}
function selectLabels() {
  const now = performance.now(), cam = camera.position, W = innerWidth, H = innerHeight;
  const cand = [];
  for (const n of NAMES) {
    const dx = n.x - cam.x, dz = n.z - cam.z;
    if (dx * dx + dz * dz > n.maxd * n.maxd) continue;
    const h = nameHeight(n, now); if (h === null) continue;
    n.y = h * exag; v3.set(n.x, n.y, n.z);
    const d = v3.distanceTo(cam); v3.project(camera);
    if (v3.z > 1 || v3.x < -1.02 || v3.x > 1.02 || v3.y < -1.02 || v3.y > 1.1) continue;
    n.sx = (v3.x + 1) / 2 * W; n.sy = (1 - v3.y) / 2 * H;
    n.score = n.imp * (1 - 0.6 * Math.min(1, d / n.maxd)) + (n.el ? 0.06 : 0);
    cand.push(n);
  }
  cand.sort((a, b) => b.score - a.score);
  const rects = [], keep = new Set(); let tests = 0;
  for (const el of document.querySelectorAll('#ttl>*, #ctl>*, #hint, #stat>*')) {   // keep clear of the interface
    const b = el.getBoundingClientRect(); if (b.width) rects.push([b.left, b.top, b.right, b.bottom]);
  }
  const maxLab = Math.min(70, Math.round(W * H / 14000));
  for (const n of cand) {
    if (keep.size >= maxLab || tests > 160) break;
    const fs = n.c === 0 ? 16 : n.c <= 1 ? 14 : n.c === 3 ? 11 : 12;
    const w = (n.sh.length + (n.c === 4 ? 2 : 0) + ((n.c === 4 || n.c === 5) && n.ele ? 5 : 0)) * fs * 0.56 + 6, hh = fs + 4;
    const r = [n.sx - w / 2 - 3, n.sy - hh - 6, n.sx + w / 2 + 3, n.sy + 2];
    if (rects.some(q => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1])) continue;
    tests++;
    if (occluded(n, cam)) continue;
    rects.push(r); keep.add(n);
  }
  for (const n of shown) if (!keep.has(n)) { n.el.remove(); n.el = null; }
  shown = [...keep];
  for (const n of shown) { if (!n.el) { n.el = labelHtml(n); labEl.append(n.el); } placeLabel(n); }
}
function updateLabels(rendered) {
  if (!NAMES) return;
  if (!show.names) { if (shown.length) { for (const n of shown) { n.el.remove(); n.el = null; } shown = []; } return; }
  const now = performance.now();
  if (!labM.equals(camera.matrixWorld)) { labM.copy(camera.matrixWorld); labDirty = true; }
  if ((labDirty || rendered) && now - labT > 200) { labT = now; labDirty = false; selectLabels(); return; }
  if (rendered || labDirty) for (const n of shown) placeLabel(n);
}
// fly to a place: target, final distance, keeping the azimuth
function flyView(to, dist) {
  const from = controls.target.clone(), off0 = camera.position.clone().sub(from), d0 = off0.length();
  const az = Math.atan2(off0.x, -off0.z), e = Math.max(0.5, Math.asin(off0.y / d0));
  const dir0 = off0.clone().normalize(), dir1 = new THREE.Vector3(Math.sin(az) * Math.cos(e), Math.sin(e), -Math.cos(az) * Math.cos(e));
  const hop = Math.min(3, from.distanceTo(to) / Math.max(d0, dist) * 0.6), t0 = performance.now(), dur = 1600;
  anim = () => {
    const f = Math.min(1, (performance.now() - t0) / dur), k = f < .5 ? 4 * f * f * f : 1 - Math.pow(-2 * f + 2, 3) / 2;
    controls.target.lerpVectors(from, to, k);
    const len = Math.exp(Math.log(d0) * (1 - k) + Math.log(dist) * k) * (1 + Math.sin(Math.PI * f) * hop);
    camera.position.copy(controls.target).addScaledVector(dir0.clone().lerp(dir1, k).normalize(), len); dirty = true;
    if (f >= 1) { anim = null; viewToHash(); }
  };
}
const GODIST = [14000, 4500, 2500, 1400, 3500, 2200, 1100, 900, 1800, 5000];
function goToName(n) {
  if (mode !== 'orbit') setMode('orbit');
  const h = heightAt(n.x, n.z) ?? n.ele ?? 1500;
  let d = GODIST[n.c];
  if (n.c === 8 || n.c === 9) d = Math.min(9000, Math.max(d, Math.sqrt(n.w * 1e4) * 3));
  flyView(new THREE.Vector3(n.x, Math.max(h, n.c === 4 ? n.ele || 0 : 0) * exag, n.z), d);
}
{
  const inp = $('#sq'), ul = $('#sl'); let res = [], sel = -1;
  const close = () => { ul.innerHTML = ''; res = []; sel = -1; inp.setAttribute('aria-expanded', 'false'); };
  const pickRes = i => { const n = res[i]; if (!n) return; inp.value = n.sh; close(); inp.blur(); goToName(n); };
  const mark = () => { [...ul.children].forEach((li, i) => li.setAttribute('aria-selected', i === sel)); if (sel >= 0) ul.children[sel].scrollIntoView({ block: 'nearest' }); };
  inp.addEventListener('input', () => {
    const q = norm(inp.value.trim()); ul.innerHTML = ''; sel = -1;
    if (!NAMES || q.length < 2) { close(); return; }
    const sc = n => (n.sk.startsWith(q) ? 3 : n.sk.includes(' ' + q) || n.sk.includes("'" + q) ? 2 : n.key.includes(q) ? 1 : 0);
    res = NAMES.map(n => [sc(n), n]).filter(a => a[0]).sort((a, b) => b[0] - a[0] || b[1].imp - a[1].imp || a[1].sh.length - b[1].sh.length).slice(0, 8).map(a => a[1]);
    res.forEach((n, i) => {
      const li = document.createElement('li'); li.setAttribute('role', 'option'); li.id = 'so' + i;
      li.textContent = n.sh; const sp = document.createElement('span');
      sp.textContent = CLS_IT[n.c] + (n.ele && n.c >= 4 && n.c <= 7 ? ' · ' + n.ele.toLocaleString('it-IT') + ' m' : '');
      li.append(sp); li.addEventListener('pointerdown', e => { e.preventDefault(); pickRes(i); }); ul.append(li);
    });
    inp.setAttribute('aria-expanded', res.length ? 'true' : 'false');
  });
  inp.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'ArrowDown' && res.length) { sel = (sel + 1) % res.length; mark(); e.preventDefault(); }
    else if (e.key === 'ArrowUp' && res.length) { sel = (sel - 1 + res.length) % res.length; mark(); e.preventDefault(); }
    else if (e.key === 'Enter') { pickRes(sel < 0 ? 0 : sel); e.preventDefault(); }
    else if (e.key === 'Escape') { close(); inp.blur(); }
  });
  inp.addEventListener('blur', () => setTimeout(close, 150));
}

