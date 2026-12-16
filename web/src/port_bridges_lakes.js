/* ---------- bridges (bridges.json, tools/bridges.py): decks, parapets and piers, grouped by 4 km area ---------- */
const bridgeGroups = [];
const matBr = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
const BR_TOP = [L3([86, 86, 88]), L3([110, 106, 100]), L3([120, 96, 70]), L3([92, 84, 78])], BR_SIDE = L3([168, 162, 150]);
function buildBridges(J) {
  const AR = N * GRP * M.cell, groups = new Map();
  for (const [kind, w, z0, z1, xy, piers] of J.b) {
    const ax = Math.floor((xy[0] - M.x0) / AR), ay = Math.floor((M.y0 - xy[1]) / AR), gk = ax + '_' + ay;
    let g = groups.get(gk);
    if (!g) { const [ox, oz] = tileOrigin(9, ax * GRP, ay * GRP); g = { ox, oz, P: [], C: [], Nn: [] }; groups.set(gk, g); }
    const tri = (a, b, c, col) => {
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const l = Math.hypot(nx, ny, nz) || 1;
      if (ny < -1e-6) { nx = -nx; ny = -ny; nz = -nz; g.P.push(...a, ...c, ...b); } else g.P.push(...a, ...b, ...c);   // winding follows the normal
      for (let i = 0; i < 3; i++) { g.Nn.push(nx / l, ny / l, nz / l); g.C.push(...col); }
    };
    const quad = (a, b, c, d, col) => { tri(a, b, c, col); tri(a, c, d, col); };
    const n = xy.length / 2, pts = [], sl = [0];
    for (let i = 0; i < n; i++) pts.push([xy[2 * i] - Xc - g.ox, Yc - xy[2 * i + 1] - g.oz]);
    for (let i = 1; i < n; i++) sl.push(sl[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
    const L = sl[n - 1] || 1, th = kind === 2 ? 0.45 : 1.3, par = kind === 2 ? 1.0 : 0.9, top = BR_TOP[kind];
    const L_ = [], R_ = [], Z = [];
    for (let i = 0; i < n; i++) {                // mitred offsets at the vertices
      const a = pts[Math.max(0, i - 1)], b = pts[Math.min(n - 1, i + 1)];
      let dx = b[0] - a[0], dz = b[1] - a[1]; const l = Math.hypot(dx, dz) || 1; dx /= l; dz /= l;
      const z = z0 + (z1 - z0) * sl[i] / L; Z.push(z);
      L_.push([pts[i][0] - dz * w / 2, pts[i][1] + dx * w / 2]); R_.push([pts[i][0] + dz * w / 2, pts[i][1] - dx * w / 2]);
    }
    const v = (p, y) => [p[0], y, p[1]];
    for (let i = 0; i < n - 1; i++) {
      const za = Z[i], zb = Z[i + 1];
      quad(v(L_[i], za), v(R_[i], za), v(R_[i + 1], zb), v(L_[i + 1], zb), top);                         // deck
      quad(v(L_[i], za - th), v(R_[i], za - th), v(R_[i + 1], zb - th), v(L_[i + 1], zb - th), BR_SIDE);  // underside
      quad(v(L_[i], za - th), v(L_[i + 1], zb - th), v(L_[i + 1], zb + par), v(L_[i], za + par), BR_SIDE); // side + parapet
      quad(v(R_[i], za - th), v(R_[i + 1], zb - th), v(R_[i + 1], zb + par), v(R_[i], za + par), BR_SIDE);
    }
    for (let i = 0; i < piers.length; i += 2) {   // piers: a slab across the deck, down to the ground
      const sp = piers[i], zg = piers[i + 1] - 1; let j = 1; while (j < n - 1 && sl[j] < sp) j++;
      const f = (sp - sl[j - 1]) / ((sl[j] - sl[j - 1]) || 1), cx = pts[j - 1][0] + (pts[j][0] - pts[j - 1][0]) * f, cz = pts[j - 1][1] + (pts[j][1] - pts[j - 1][1]) * f;
      let dx = pts[j][0] - pts[j - 1][0], dz = pts[j][1] - pts[j - 1][1]; const l = Math.hypot(dx, dz) || 1; dx /= l; dz /= l;
      const zt = z0 + (z1 - z0) * sp / L - th, hw = w * 0.32, hd = 0.9;
      const c = (a, b) => [cx + dx * a - dz * b, cz + dz * a + dx * b];
      const q = [c(-hd, -hw), c(hd, -hw), c(hd, hw), c(-hd, hw)];
      for (let k = 0; k < 4; k++) quad(v(q[k], zg), v(q[(k + 1) % 4], zg), v(q[(k + 1) % 4], zt), v(q[k], zt), BR_SIDE);
    }
  }
  for (const g of groups.values()) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(g.P, 3)); geo.setAttribute('normal', new THREE.Float32BufferAttribute(g.Nn, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(g.C, 3)); geo.computeBoundingSphere();
    const m = new THREE.Mesh(geo, matBr); m.position.set(g.ox, 0, g.oz); m.castShadow = m.receiveShadow = true; m.visible = false;
    m.userData.box = new THREE.Box3(new THREE.Vector3(g.ox, -100, g.oz), new THREE.Vector3(g.ox + N * GRP * M.cell, 5000, g.oz + N * GRP * M.cell));
    terrain.add(m); bridgeGroups.push(m);
  }
}

/* ---------- lakes (lakes.json, tools/lakes.py): flat water at the lake level, grouped by 4 km area ---------- */
const lakeGroups = [];
function buildLakes(J) {
  const AR = N * GRP * M.cell, groups = new Map();
  for (const [z, ...rings] of J.l) {
    const xy = rings[0], ax = Math.floor((xy[0] - M.x0) / AR), ay = Math.floor((M.y0 - xy[1]) / AR), gk = ax + '_' + ay;
    let g = groups.get(gk);
    if (!g) { const [ox, oz] = tileOrigin(9, ax * GRP, ay * GRP); g = { ox, oz, P: [], UV: [], r: 0 }; groups.set(gk, g); }
    const loc = r => { const v = []; for (let i = 0; i < r.length; i += 2) v.push(new THREE.Vector2(r[i] - Xc - g.ox, Yc - r[i + 1] - g.oz)); return v; };
    const outer = loc(rings[0]), holes = rings.slice(1).map(loc), all = outer.concat(...holes);
    for (const t of THREE.ShapeUtils.triangulateShape(outer, holes)) {
      const [a, b, c] = t.map(k => all[k]);
      for (const p of (b.y - a.y) * (c.x - a.x) - (b.x - a.x) * (c.y - a.y) > 0 ? [a, b, c] : [a, c, b]) {   // front face up
        g.P.push(p.x, z + 0.35, p.y); g.UV.push((p.x + g.ox) * WATER_UV, (p.y + g.oz) * WATER_UV);
      }
    }
    for (const p of outer) g.r = Math.max(g.r, Math.hypot(p.x - AR / 2, p.y - AR / 2));
  }
  for (const g of groups.values()) {
    const geo = new THREE.BufferGeometry(), n = g.P.length / 3;
    geo.setAttribute('position', new THREE.Float32BufferAttribute(g.P, 3)); geo.setAttribute('uv', new THREE.Float32BufferAttribute(g.UV, 2));
    geo.setAttribute('normal', new THREE.Float32BufferAttribute(new Float32Array(n * 3).map((_, i) => i % 3 === 1 ? 1 : 0), 3)); geo.computeBoundingSphere();
    const m = new THREE.Mesh(geo, matWL); m.position.set(g.ox, 0, g.oz); m.receiveShadow = true; m.visible = false;
    geo.computeBoundingBox();                      // a big lake reaches far beyond the area of its first vertex
    const bb = geo.boundingBox;
    m.userData.box = new THREE.Box3(new THREE.Vector3(g.ox + Math.min(0, bb.min.x), -100, g.oz + Math.min(0, bb.min.z)), new THREE.Vector3(g.ox + Math.max(AR, bb.max.x), 5000, g.oz + Math.max(AR, bb.max.z)));
    terrain.add(m); lakeGroups.push(m);
  }
}
