"""Build the Piemonte Nord viewer (web/index.html) from the Valle d'Aosta viewer.

Base: src/base.html = vda-3d branch prova-elytra (main + fixes: virtual child quadrants, retries, no 404 for
land cover at 10-11, Auto quality, elytra flight). Ported from claude/vda-edifici: place names + search,
lakes as flat water, bridges (src/port_*.js). Region-specific bits are replaced here; every replacement
must match exactly once.
usage: python3 web/build.py [out.html]
"""
import os, sys
D = os.path.dirname(os.path.abspath(__file__))
src = lambda n: open(os.path.join(D, 'src', n), encoding='utf-8').read()
s = src('base.html')


def rep(old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        sys.exit(f'expected {count} match(es), found {n}: {old[:90]!r}')
    s = s.replace(old, new)


# ---- texts, region, attributions
rep("<title>Valle d'Aosta 3D</title>",
    "<title>Nord del Piemonte 3D</title>\n<meta name=\"claude:search\" content=\"Modello 3D navigabile del nord del Piemonte (Verbano-Cusio-Ossola, Novara, Biella, Vercelli) dal rilievo LiDAR regionale: si ruota, si zooma, si vola e si cammina tra montagne, laghi, paesi e boschi. Sfondo nero, rilievo a colori, nomi dei luoghi e ricerca.\">")
rep('aria-label="Modello 3D della Valle d\'Aosta"', 'aria-label="Modello 3D del nord del Piemonte"')
rep("<h1>Valle d'Aosta</h1>", "<h1>Nord del Piemonte</h1>")
i = s.index('<p>Terreno LiDAR a passo 2 m'); j = s.index('</p>', i) + 4
s = s[:i] + ('<p>Verbano-Cusio-Ossola, Novara, Biella e Vercelli · terreno LiDAR a passo 5 m; edifici, boschi, acque e nomi da OpenStreetMap</p>\n'
             '  <div id="srch" role="search"><input id="sq" type="search" placeholder="Cerca un luogo" aria-label="Cerca un luogo" autocomplete="off" role="combobox" aria-expanded="false" aria-controls="sl" aria-autocomplete="list"><ul id="sl" role="listbox" aria-label="Suggerimenti"></ul></div>') + s[j:]
i = s.index('<span>DTM e DSM: Regione Autonoma'); j = s.index('</span>', i) + 7
s = s[:i] + ('<span>DTM: Regione Piemonte, Ripresa aerea ICE 2009-2011, <a href="https://creativecommons.org/licenses/by/4.0/deed.it" target="_blank" rel="noopener">CC BY 4.0</a>'
             ' · Chiome: Meta e WRI, CC BY 4.0 · Mappa: © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">contributori OpenStreetMap</a> (ODbL)</span>') + s[j:]
i = s.index('<span id="oattr" hidden>'); j = s.index('</span>', i) + 7
s = s[:i] + ('<span id="oattr" hidden>Foto aeree: Ripresa aerea ICE 2009-2011, Regione Piemonte – <a href="https://creativecommons.org/licenses/by/4.0/deed.it" target="_blank" rel="noopener">CC BY 4.0</a>'
             ' – modificata (ricampionata, ritagliata e compressa per la visualizzazione 3D)</span>') + s[j:]
rep("""<button data-lay="water" aria-pressed="true">Acque</button><button data-lay="cover" aria-pressed="true">Colori suolo</button>""",
    """<button data-lay="brg" aria-pressed="true">Ponti</button><button data-lay="water" aria-pressed="true">Acque</button><button data-lay="cover" aria-pressed="true">Colori suolo</button><button data-lay="names" aria-pressed="true">Nomi</button>""")
rep('<canvas id="view"', '<div id="lab" aria-hidden="true"></div>\n<canvas id="view"')
i = s.index('</style>'); s = s[:i] + src('port_css.css') + '\n@media (max-width:600px){#srch{margin-top:8px;width:calc(100vw - 150px)}}\n' + s[i:]
rep("localStorage.getItem('vda-q')", "localStorage.getItem('pn-q')")
rep("localStorage.setItem('vda-q',", "localStorage.setItem('pn-q',")
rep("const ORTO = new URLSearchParams(location.search).get('orto') || 'https://lennygr.github.io/vda-3d-orto/';",
    "const ORTO = new URLSearchParams(location.search).get('orto') ?? (document.querySelector('meta[name=pn-orto]')?.content || 'orto/');")
rep("const LAT = 45.74 * Math.PI / 180, LON = 7.32;                       // Aosta",
    "const LAT = 45.75 * Math.PI / 180, LON = 8.25;                       // centre of the area (Varallo)")
rep("""  controls.target.set(0, 1500 * exag, 0);
  camera.position.set(8000, 62000, 72000);""",
    """  const D = Math.max(M.w, M.h) * M.cell;          // whole area from the south
  controls.target.set(0, 900 * exag, D * 0.05);
  camera.position.set(D * 0.04, D * 0.62, D * 0.78);""")
rep("// shareable view in the address: #E,N,distance,azimuth,elevation (UTM ED50 metres, degrees)",
    "// shareable view in the address: #E,N,distance,azimuth,elevation (UTM 32N WGS84 metres, degrees)")

# ---- grid cell: the Valle d'Aosta viewer assumed 2 m at level 9 in a few places
rep("new THREE.Vector3(ox + N * GRP * 2, 5000, oz + N * GRP * 2)", "new THREE.Vector3(ox + N * GRP * M.cell, 5000, oz + N * GRP * M.cell)")
rep("codes[i] = mort(Math.min(63, Math.max(0, Math.floor(cx[i] / 64))), Math.min(63, Math.max(0, Math.floor(cz[i] / 64))));",
    "codes[i] = mort(Math.min(63, Math.max(0, Math.floor(cx[i] / CELL64))), Math.min(63, Math.max(0, Math.floor(cz[i] / CELL64))));")
rep("function buildBuildings(b) {", "function buildBuildings(b) {\n  const CELL64 = N * GRP * M.cell / 64;           // 64 x 64 Morton cells per area (= level-11 tiles)")
rep("  const q = M.q, f2 = 2 / t.s, lim = N * t.s / 2, h = t.h, gx0 = t.tx * N * t.s / 2, gy0 = t.ty * N * t.s / 2;",
    "  const C9 = M.cell, q = M.q, f2 = C9 / t.s, lim = N * t.s / C9, h = t.h, gx0 = t.tx * N * t.s / C9, gy0 = t.ty * N * t.s / C9;")
rep("      tmpP.set(u * 2 + (rnd - 0.5) * 1.2, gy, v * 2 + (r2 - 0.5) * 1.2);",
    "      tmpP.set(u * C9 + (rnd - 0.5) * 0.8 * C9, gy, v * C9 + (r2 - 0.5) * 0.8 * C9);")

# ---- feature coordinates: unit and offset from features.json (Valle d'Aosta: 0.1 m, 200 m)
rep("function features(){", "function features(pu,po){")
rep("bP[o++]=dv.getUint16(s+7+4*j,true)/10-OFFM;bP[o++]=dv.getUint16(s+9+4*j,true)/10-OFFM;",
    "bP[o++]=dv.getUint16(s+7+4*j,true)*pu-po;bP[o++]=dv.getUint16(s+9+4*j,true)*pu-po;")
rep("lP[o++]=dv.getUint16(s+4+4*j,true)/10-OFFM;lP[o++]=dv.getUint16(s+6+4*j,true)/10-OFFM;",
    "lP[o++]=dv.getUint16(s+4+4*j,true)*pu-po;lP[o++]=dv.getUint16(s+6+4*j,true)*pu-po;")
rep("  const {id,buf,parents,kind}=e.data;", "  const {id,buf,parents,kind,pu=0.1,po=200}=e.data;")
rep("kind==='feat'?features():", "kind==='feat'?features(pu,po):")
rep("""const decode = (buf, kind, parents) => new Promise((res, rej) => {
  const id = ++wid; wq.set(id, d => d.error ? rej(new Error(d.error)) : res(d));
  workers[id % workers.length].postMessage({ id, buf, parents, kind }, [buf]);""",
    """const decode = (buf, kind, parents) => new Promise((res, rej) => {
  const id = ++wid; wq.set(id, d => d.error ? rej(new Error(d.error)) : res(d));
  const pu = FX && FX.u || 0.1, po = (FX && FX.off || 2000) * pu;
  workers[id % workers.length].postMessage({ id, buf, parents, kind, pu, po }, [buf]);""")

# ---- ported features: water material for lakes, bridges, lakes, names + search
rep("const matC = new THREE.LineBasicMaterial({ color: 0x3a3a3a });", src('port_water.js') + "\nconst matC = new THREE.LineBasicMaterial({ color: 0x3a3a3a });")
rep("/* ---------- terrain sampling ---------- */", src('port_bridges_lakes.js') + "\n\n" + src('port_names.js') + "\n\n/* ---------- terrain sampling ---------- */")
rep("const show = { trees: true, bld: true, water: true, cover: true };",
    "const show = { trees: true, bld: true, water: true, cover: true, names: true, brg: true };")
rep("""  buildQ.sort((a, b) => a[0] - b[0]); treeQ.sort((a, b) => a[0] - b[0]);""",
    """  for (const m of lakeGroups) m.visible = show.water && m.userData.box.distanceToPoint(camera.position) < 25000 + N * GRP * M.cell;
  for (const m of bridgeGroups) m.visible = show.brg && m.userData.box.distanceToPoint(camera.position) < AREA_DIST;
  buildQ.sort((a, b) => a[0] - b[0]); treeQ.sort((a, b) => a[0] - b[0]);""")
rep("""  if (drawn) { dirty = false; updateSunLight(); select(); selectShadow(); shadowCheck(); renderer.render(scene, camera); }""",
    """  if (drawn) { dirty = false; updateSunLight(); select(); selectShadow(); shadowCheck(); renderer.render(scene, camera); }
  updateLabels(drawn);""")
rep("""    if (OM) { $('#surf').hidden = false; $('#oattr').hidden = false; }""",
    """    if (OM) { $('#surf').hidden = false; $('#oattr').hidden = false; if (OM.px > 256) DEV.otex = Math.round(DEV.otex * (MOBILE ? 0.6 : 0.8)); }
    const lakesP = fetch('lakes.json').then(r => r.ok ? r.json() : null).catch(() => null);
    const bridgesP = fetch('bridges.json').then(r => r.ok ? r.json() : null).catch(() => null);
    const namesP = fetch('names.json').then(r => r.ok ? r.json() : null).catch(() => null);""")
rep("""    $('#load').classList.add('gone'); canvas.focus(); loop();""",
    """    $('#load').classList.add('gone'); canvas.focus(); loop();
    lakesP.then(J => { if (J) { buildLakes(J); dirty = true; } });
    bridgesP.then(J => { if (J) { buildBridges(J); dirty = true; } });
    namesP.then(J => { if (J) { initNames(J); labDirty = true; } });""")

# ---- photo tiles: format and size from orto.json (Valle d'Aosta: avif, 256 px)
rep("const r = await fetch(`${ORTO}${e.k}/${e.x >> 4}_${e.y >> 4}/${e.x}_${e.y}.avif`, { signal: ctl.signal });",
    "const ob = OM.base && OM.base[e.k] ? new URL(OM.base[e.k], new URL(ORTO, location.href)).href : ORTO;   // levels split over several sites\n  const r = await fetch(`${ob}${e.k}/${e.x >> 4}_${e.y >> 4}/${e.x}_${e.y}.${OM.fmt || 'avif'}`, { signal: ctl.signal });")
rep("u.oLod.value = Math.max(0, Math.log2(6 / (tu.oSpan.value / tu.oRect.value.z / 256)));",
    "u.oLod.value = Math.max(0, Math.log2(6 / (tu.oSpan.value / tu.oRect.value.z / (OM.px || 256))));")

for bad in ('Valle', 'Aosta', 'vda-3d', 'ED50'):
    left = [ln.strip()[:100] for ln in s.split('\n') if bad in ln]
    if left:
        print('note:', bad, 'still in', len(left), 'lines:', left[:4])
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(D, 'index.html')
open(out, 'w', encoding='utf-8').write(s)
print('written', out, len(s), 'bytes')
