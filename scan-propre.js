// Mise au propre d'une photo de document, comme un document scanné (scanLook d'Orbis) : recadrée
// sur la feuille ou sur la carte d'échelle (scan-feuille.js, window.GoldSheet), niveaux de gris,
// fond blanc uniforme, texte noir. Partagé par le Ticket de frais (ticket.js) et par les factures
// fournies à Orbis depuis Orbiscan (orbiscan-shim.js). window.GoldScanLook(src) → JPEG en base64.
(() => {
  'use strict';
  // Photo de facture remise au propre, comme un document scanné : niveaux de gris, fond
  // blanc uniforme (ombres et reflets du papier effacés, page par page), texte noir.
  // Le fond est estimé de deux façons : par blocs (le plus clair de chaque bloc, élargi et
  // lissé : il garde noirs les grands aplats d'encre, logos) et par une « fermeture » fine
  // (plus clair puis plus sombre des voisins, sur une largeur plus grande que les traits du
  // texte : elle suit le papier d'un ticket plus gris que la carte, ses bords et ses ombres).
  // Le fond retenu est la fermeture, sans descendre sous la moitié du fond par blocs. Chaque
  // point est rapporté à ce fond. Renvoie le JPEG en base64.
  // (Tickets trop gris, demande de Sylvian du 11/12/2026 : avant, seul le fond par blocs
  // servait ; la carte blanche autour d'un ticket thermique grisâtre le rendait gris.)

  // Plus grand (ou plus petit) de chaque point et de ses voisins sur « size » points, sur une
  // ligne de « n » valeurs espacées de « step » : file des candidats, une seule passe.
  function slide(src, out, start, n, step, size, bigger) {
    const half = size >> 1,
      q = new Int32Array(n);
    let head = 0,
      tail = 0;
    for (let i = 0; i < n + half; i++) {
      if (i < n) {
        const v = src[start + i * step];
        while (tail > head && (bigger ? src[start + q[tail - 1] * step] <= v : src[start + q[tail - 1] * step] >= v)) tail--;
        q[tail++] = i;
      }
      const c = i - half;
      if (c < 0) continue;
      while (q[head] < c - half) head++;
      out[start + c * step] = src[start + q[head] * step];
    }
  }
  function filter2d(src, w, h, size, kind) {
    const tmp = new Float32Array(w * h),
      out = new Float32Array(w * h);
    if (kind === 'mean') {
      const r = size >> 1;
      for (let y = 0; y < h; y++)
        for (let x = 0; x < w; x++) {
          let s = 0,
            c = 0;
          for (let d = -r; d <= r; d++) {
            const xx = x + d;
            if (xx >= 0 && xx < w) (s += src[y * w + xx]), c++;
          }
          tmp[y * w + x] = s / c;
        }
      for (let x = 0; x < w; x++)
        for (let y = 0; y < h; y++) {
          let s = 0,
            c = 0;
          for (let d = -r; d <= r; d++) {
            const yy = y + d;
            if (yy >= 0 && yy < h) (s += tmp[yy * w + x]), c++;
          }
          out[y * w + x] = s / c;
        }
      return out;
    }
    const bigger = kind === 'max';
    for (let y = 0; y < h; y++) slide(src, tmp, y * w, w, 1, size, bigger);
    for (let x = 0; x < w; x++) slide(tmp, out, x, h, w, size, bigger);
    return out;
  }
  // Valeurs (0-255) d'une petite grille agrandie à la taille de la page par le navigateur
  // (lissage bilinéaire, rapide).
  function enlarge(values, sw, sh, w, h) {
    const small = Object.assign(document.createElement('canvas'), { width: sw, height: sh });
    const sctx = small.getContext('2d');
    const map = sctx.createImageData(sw, sh);
    values.forEach((v, b) => {
      map.data[b * 4] = map.data[b * 4 + 1] = map.data[b * 4 + 2] = Math.min(255, Math.max(0, Math.round(v)));
      map.data[b * 4 + 3] = 255;
    });
    sctx.putImageData(map, 0, 0);
    const big = Object.assign(document.createElement('canvas'), { width: w, height: h });
    const bctx = big.getContext('2d', { willReadFrequently: true });
    bctx.imageSmoothingEnabled = true;
    bctx.imageSmoothingQuality = 'high';
    bctx.drawImage(small, 0, 0, w, h);
    return bctx.getImageData(0, 0, w, h).data;
  }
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
    const coarse = enlarge(blocks, bw, bh, w, h);
    // Fermeture à demi-taille : plus clair des voisins (le texte disparaît), puis plus sombre
    // (les bords du ticket reviennent à leur place), puis lissée.
    const w2 = Math.ceil(w / 2),
      h2 = Math.ceil(h / 2);
    const halfGray = new Float32Array(w2 * h2);
    for (let y = 0; y < h2; y++) for (let x = 0; x < w2; x++) halfGray[y * w2 + x] = gray[Math.min(h - 1, y * 2) * w + Math.min(w - 1, x * 2)];
    const k = Math.max(9, Math.round(Math.max(w, h) / 140)) | 1;
    const closed = filter2d(filter2d(filter2d(halfGray, w2, h2, k, 'max'), w2, h2, k, 'min'), w2, h2, 5, 'mean');
    const fine = enlarge(closed, w2, h2, w, h);
    // Papier (≥ 85 % du fond) blanc, encre (≤ 45 %) noire, entre les deux en dégradé.
    const tone = new Uint8ClampedArray(1001);
    for (let r = 0; r <= 1000; r++) tone[r] = Math.round(255 * Math.pow(Math.min(1, Math.max(0, (r / 1000 - 0.45) / 0.4)), 1.5));
    for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
      const back = Math.max(fine[i], 0.5 * coarse[i], 40);
      const g = tone[Math.min(1000, Math.round((1000 * gray[j]) / back))];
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
