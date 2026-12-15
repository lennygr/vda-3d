const waterTex = (() => {
  const S = 128, d = new Uint8Array(S * S * 4), W = [[3, 1, 0.9], [-2, 5, 0.6], [7, -3, 0.35], [1, -9, 0.25], [11, 6, 0.15]];
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    let dx = 0, dy = 0;
    for (const [kx, ky, a] of W) { const c = Math.cos(2 * Math.PI * (kx * x + ky * y) / S + kx) * a; dx += c * kx; dy += c * ky; }
    const nx = -dx * 0.06, ny = -dy * 0.06, l = Math.hypot(nx, ny, 1), o = (y * S + x) * 4;
    d[o] = (nx / l * 0.5 + 0.5) * 255; d[o + 1] = (ny / l * 0.5 + 0.5) * 255; d[o + 2] = (1 / l * 0.5 + 0.5) * 255; d[o + 3] = 255;
  }
  const t = new THREE.DataTexture(d, S, S); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.needsUpdate = true; return t;
})();
const skyTex = (() => {
  const W = 8, H = 32, d = new Uint8Array(W * H * 4);
  for (let y = 0; y < H; y++) {
    const v = y / (H - 1), c = v < 0.5 ? [0.42 + 0.4 * v, 0.55 + 0.32 * v, 0.72 + 0.16 * v].map(q => q * 255) : [70, 76, 84];
    for (let x = 0; x < W; x++) d.set([c[0], c[1], c[2], 255], (y * W + x) * 4);
  }
  const t = new THREE.DataTexture(d, W, H); t.mapping = THREE.EquirectangularReflectionMapping; t.colorSpace = THREE.SRGBColorSpace; t.magFilter = t.minFilter = THREE.LinearFilter; t.needsUpdate = true; return t;
})();
const matWL = new THREE.MeshPhongMaterial({ color: new THREE.Color().setRGB(lin(46), lin(88), lin(108)), specular: new THREE.Color(0.55, 0.55, 0.5), shininess: 120,
  normalMap: waterTex, normalScale: new THREE.Vector2(0.5, 0.5), envMap: skyTex, combine: THREE.MixOperation, reflectivity: 0.2, side: THREE.DoubleSide });
const WATER_UV = 1 / 14;                          // ripple texture repeats every 14 m
