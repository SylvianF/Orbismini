// Mise au propre d'une photo de document, comme un document scanné (scanLook d'Orbis) : recadrée
// sur la feuille ou sur la carte d'échelle (scan-feuille.js, window.GoldSheet), niveaux de gris,
// fond blanc uniforme, texte noir. Partagé par le Ticket de frais (ticket.js) et par les factures
// fournies à Orbis depuis Orbiscan (orbiscan-shim.js). window.GoldScanLook(src) → JPEG en base64.
(() => {
  'use strict';
  // Photo de facture remise au propre, comme un document scanné : niveaux de gris, fond
  // blanc uniforme (ombres et reflets du papier effacés, page par page), texte noir.
  // Le fond est estimé par blocs (le plus clair de chaque bloc, élargi et lissé), puis
  // chaque point est rapporté à ce fond. Renvoie le JPEG en base64.
  async function scanLook(src) {
    const img = new Image();
    // Chargement attendu par onload (decode() ne finit pas dans tous les navigateurs).
    const loaded = new Promise((ok, ko) => {
      img.onload = ok;
      img.onerror = () => ko(new Error('photo illisible'));
    });
    img.src = src;
    await loaded;
    // Feuille A4 blanche sous le ticket : photo recadrée sur la feuille (scan_feuille.js),
    // le ticket garde ainsi sa taille réelle dans le PDF.
    const canvas = window.GoldSheet
      ? window.GoldSheet.canvasOf(img, 2200)
      : (() => {
          const k = Math.min(1, 2200 / Math.max(img.naturalWidth, img.naturalHeight));
          const c = Object.assign(document.createElement('canvas'), {
            width: Math.max(1, Math.round(img.naturalWidth * k)),
            height: Math.max(1, Math.round(img.naturalHeight * k)),
          });
          c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
          return c;
        })();
    const w = canvas.width,
      h = canvas.height;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    const pixels = ctx.getImageData(0, 0, w, h);
    const p = pixels.data;
    const gray = new Float32Array(w * h);
    for (let i = 0, j = 0; j < gray.length; i += 4, j++) gray[j] = 0.299 * p[i] + 0.587 * p[i + 1] + 0.114 * p[i + 2];
    // Fond par blocs : le plus clair de chaque bloc (sur des moyennes 2 × 2, sans le grain).
    const size = Math.max(16, Math.round(Math.max(w, h) / 50));
    const bw = Math.ceil(w / size),
      bh = Math.ceil(h / size);
    let blocks = new Float32Array(bw * bh);
    for (let y = 0; y + 1 < h; y += 2)
      for (let x = 0; x + 1 < w; x += 2) {
        const v = (gray[y * w + x] + gray[y * w + x + 1] + gray[(y + 1) * w + x] + gray[(y + 1) * w + x + 1]) / 4;
        const b = Math.floor(y / size) * bw + Math.floor(x / size);
        if (v > blocks[b]) blocks[b] = v;
      }
    // Élargi (un bloc tout couvert d'encre prend le fond de ses voisins), puis lissé.
    const pass = reduce => {
      const out = new Float32Array(bw * bh);
      for (let by = 0; by < bh; by++)
        for (let bx = 0; bx < bw; bx++) {
          const near = [];
          for (let dy = -1; dy <= 1; dy++)
            for (let dx = -1; dx <= 1; dx++) {
              const yy = by + dy,
                xx = bx + dx;
              if (yy >= 0 && yy < bh && xx >= 0 && xx < bw) near.push(blocks[yy * bw + xx]);
            }
          out[by * bw + bx] = reduce(near);
        }
      blocks = out;
    };
    pass(v => Math.max(...v));
    pass(v => v.reduce((a, b) => a + b, 0) / v.length);
    // Fond agrandi à la taille de la page par le navigateur (lissage bilinéaire, rapide).
    const small = Object.assign(document.createElement('canvas'), { width: bw, height: bh });
    const sctx = small.getContext('2d');
    const map = sctx.createImageData(bw, bh);
    blocks.forEach((v, b) => {
      map.data[b * 4] = map.data[b * 4 + 1] = map.data[b * 4 + 2] = Math.min(255, Math.round(v));
      map.data[b * 4 + 3] = 255;
    });
    sctx.putImageData(map, 0, 0);
    const big = Object.assign(document.createElement('canvas'), { width: w, height: h });
    const bctx = big.getContext('2d', { willReadFrequently: true });
    bctx.imageSmoothingEnabled = true;
    bctx.imageSmoothingQuality = 'high';
    bctx.drawImage(small, 0, 0, w, h);
    const back = bctx.getImageData(0, 0, w, h).data;
    // Papier (≥ 88 % du fond) blanc, encre (≤ 45 %) noire, entre les deux en dégradé.
    const tone = new Uint8ClampedArray(1001);
    for (let r = 0; r <= 1000; r++) tone[r] = Math.round(255 * Math.pow(Math.min(1, Math.max(0, (r / 1000 - 0.45) / 0.43)), 1.5));
    for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
      const g = tone[Math.min(1000, Math.round((1000 * gray[j]) / Math.max(back[i], 40)))];
      p[i] = p[i + 1] = p[i + 2] = g;
    }
    ctx.putImageData(pixels, 0, 0);
    const blob = await new Promise(ok => canvas.toBlob(ok, 'image/jpeg', 0.75));
    if (!blob) throw new Error('mise au propre impossible');
    return await new Promise((ok, ko) => {
      const reader = new FileReader();
      reader.onload = () => ok(String(reader.result).split(',')[1] || '');
      reader.onerror = () => ko(new Error('mise au propre impossible'));
      reader.readAsDataURL(blob);
    });
  }
  window.GoldScanLook = scanLook;
})();
