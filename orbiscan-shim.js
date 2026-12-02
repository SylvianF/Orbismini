// Orbiscan dans Orbismini : raccord chargé avant le code de la page Orbiscan du PC.
// La page croit parler au relais du PC sur le Wi-Fi ; ses appels passent en fait par
// Orbismini (/api/orbiscan/pc/<PC>/…, orbiscan_tunnel.py). Chaque photo est chiffrée ici,
// sur le téléphone, avec la clé publique du PC (RSA-OAEP 2048 + AES-256-GCM) : Orbismini
// ne la voit jamais en clair, et refuse toute photo qui ne l'est pas.
(() => {
  'use strict';
  const HOME = window.ORBISCAN_HOME;
  const send = window.fetch.bind(window);
  const keys = {}; // PC → clé publique {n, e}

  try {
    localStorage.setItem('gtaxHelpSeen', '1'); // pas d'aide « écran d'accueil » dans Orbismini
  } catch {}

  // ---- Couleurs du thème d'Orbismini (Saphir, Onyx, Perle), demande de Sylvian du 01/12/2026 ----
  // Seulement l'état ordinaire de la page (pièce d'identité…) : le bleu nuit du RIB, le bordeaux de
  // la pièce de monnaie et le vert de la facture restent, ils disent d'un coup d'œil ce que le PC
  // demande. Les boutons gardent le rouge GtaX (« seuls les boutons rouges se touchent »).
  // Mêmes couleurs que l'application (Theme, ios/Shared/Config.swift).
  const PALETTES = {
    dark: { bg1: '#1b2a34', bg2: '#121d25', card: '#1f313d', line: '#344853', text: '#edf2f5', muted: '#b5c7d3', gold: '#e9bf75', up: '#8fdfb0', down: '#ff9ca4' },
    graphite: { bg1: '#202021', bg2: '#161617', card: '#252626', line: '#373738', text: '#f2f1f0', muted: '#c5c4c3', gold: '#e9bf75', up: '#8fdfb0', down: '#ff9ca4' },
    light: { bg1: '#f7f1e6', bg2: '#ece3d3', card: '#ffffff', line: '#d6c7ad', text: '#21292f', muted: '#556774', gold: '#ca8d20', up: '#2d9f5c', down: '#cc0010' },
  };
  let chosen = 'dark';
  try {
    chosen = localStorage.getItem('orbismini-theme') || 'dark';
  } catch {}
  const p = PALETTES[chosen] || PALETTES.dark,
    B = 'html body:not(.orbis):not(.piece):not(.facture)';
  const theme = document.createElement('style');
  theme.textContent = `
    ${B} { background: ${p.bg2}; color: ${p.text}; }
    ${B} header { background: ${p.bg1}; border-bottom-color: ${p.line}; }
    ${B} header .pc, ${B} footer, ${B} .hint, ${B} .cuit, ${B} .banner small, ${B} .state, ${B} .card p,
    ${B} .guide p, ${B} .guide small, ${B} .wait small { color: ${p.muted}; }
    ${B} .hint b, ${B} .banner, ${B} .side h2 { color: ${p.text}; }
    ${B} h1, ${B} .card h2 { color: ${p.gold}; }
    ${B} .side, ${B} .card, ${B} .guide, ${B} .help { background: ${p.card}; box-shadow: none; border: 1px solid ${p.line}; }
    ${B} .guide img, ${B} .guide svg { background: #fff; border-radius: 8px; }
    ${B} .help { color: ${p.text}; }
    ${B} .state.ok { color: ${p.up}; }
    ${B} .state.err, ${B} .msg-err { color: ${p.down}; }
    ${B} label.btn.again, ${B} #id-sides.step-verso [data-side=recto] label.btn { background: transparent; }
    ${B} button.btn.secondary { background: transparent; color: ${p.text}; border-color: ${p.line}; }
    ${B} .code { background: ${p.bg1}; color: ${p.text}; }
    ${B} .wait { background: ${p.up}22; color: ${p.up}; }
    ${B} .expired { background: ${p.down}22; color: ${p.down}; }
  `;
  document.head.append(theme);

  // ---- Facture fournie à Orbis : même traitement que le Ticket de frais (demande de Sylvian, 02/12/2026) ----
  // Photo recadrée sur la carte d'échelle (scan-feuille.js, copie de scan_feuille.js d'Orbis) puis
  // mise au propre (scan-propre.js), sur le téléphone, avant l'aperçu et « Envoyer la page » : la
  // page Orbiscan reçoit la photo traitée à la place de l'originale (elle-même ne fait que la réduire).
  // Traitement impossible : la photo part telle quelle, Orbis la recadre à la réception.
  for (const src of ['/scan-feuille.js', '/scan-propre.js']) {
    const s = document.createElement('script');
    s.src = src;
    s.async = false;
    document.head.append(s);
  }
  window.addEventListener(
    'change',
    async e => {
      const input = e.target;
      if (!(input instanceof HTMLInputElement) || input.type !== 'file' || !input.closest('[data-side=facture]')) return;
      if (input.dataset.propre === '1') {
        delete input.dataset.propre; // photo déjà traitée : à la page
        return;
      }
      const file = input.files && input.files[0];
      if (!file || !window.GoldScanLook) return;
      e.stopImmediatePropagation();
      const state = input.closest('.side')?.querySelector('.state');
      if (state) {
        state.className = 'state busy';
        state.textContent = 'recadrage sur la carte…';
      }
      let out = file;
      const url = URL.createObjectURL(file);
      try {
        const jpeg = await window.GoldScanLook(url);
        out = new File([Uint8Array.from(atob(jpeg), c => c.charCodeAt(0))], 'facture.jpg', { type: 'image/jpeg' });
      } catch {
        /* photo gardée telle quelle */
      } finally {
        URL.revokeObjectURL(url);
      }
      try {
        const list = new DataTransfer();
        list.items.add(out);
        input.files = list.files;
      } catch {
        /* téléphone trop ancien : la photo d'origine part */
      }
      input.dataset.propre = '1';
      input.dispatchEvent(new Event('change', { bubbles: true }));
    },
    true
  );
  // La page change son adresse (/t, /p/…) : on la garde sous /orbiscan/ pour qu'un rechargement marche.
  for (const name of ['replaceState', 'pushState']) {
    const original = history[name].bind(history);
    history[name] = (state, title, url) =>
      original(state, title, typeof url === 'string' && /^\/(?!orbiscan\/)/.test(url) ? '/orbiscan' + url : url);
  }

  async function peers() {
    const r = await send('/api/orbiscan/peers', { cache: 'no-store' });
    const data = await r.json().catch(() => ({ peers: [] }));
    const list = data.peers || [];
    for (const p of list) keys[p.pc] = p.key;
    // Le PC qui sert la page en premier : la page lui donne l'adresse '' (la sienne).
    list.sort((a, b) => (a.pc === HOME ? -1 : b.pc === HOME ? 1 : 0));
    return list;
  }

  const bytes = s => new TextEncoder().encode(s);
  async function seal(pc, path, blob) {
    if (!keys[pc]) await peers();
    const k = keys[pc];
    if (!k) throw new TypeError('PC introuvable');
    const pub = await crypto.subtle.importKey(
      'jwk',
      { kty: 'RSA', n: k.n, e: k.e, alg: 'RSA-OAEP-256', ext: true },
      { name: 'RSA-OAEP', hash: 'SHA-256' },
      false,
      ['encrypt']
    );
    const aes = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt']);
    const wrapped = new Uint8Array(
      await crypto.subtle.encrypt({ name: 'RSA-OAEP' }, pub, await crypto.subtle.exportKey('raw', aes))
    );
    const iv = crypto.getRandomValues(new Uint8Array(12));
    // Le chemin (/api/upload/<demande>/<côté>) est lié au chiffrement : le PC refuse une photo déplacée.
    const sealed = new Uint8Array(
      await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: bytes(path) }, aes, await blob.arrayBuffer())
    );
    // OSC1 | longueur de la clé enveloppée (2 octets) | clé enveloppée | iv (12) | photo chiffrée + étiquette
    const head = new Uint8Array([79, 83, 67, 49, wrapped.length >> 8, wrapped.length & 255]);
    return new Blob([head, wrapped, iv, sealed]);
  }

  window.fetch = async (input, opts = {}) => {
    let url = typeof input === 'string' ? input : input.url;
    // L'ancienne adresse locale (http://orbiscan.local…) : inaccessible depuis Orbismini.
    if (/^[a-z]+:\/\//i.test(url) && !url.startsWith(location.origin)) throw new TypeError('hors Orbismini');
    url = url.replace(location.origin, '');
    if (url === '/api/peers') {
      const list = await peers();
      return new Response(JSON.stringify({ peers: list.map(p => ({ pc: p.pc, name: p.name, url: p.url })) }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.startsWith('/api/') && !url.startsWith('/api/orbiscan/')) url = '/api/orbiscan/pc/' + HOME + url;
    const m = url.match(/^\/api\/orbiscan\/pc\/([\w-]+)(\/api\/upload\/.*)$/);
    if (m && opts.body instanceof Blob) {
      opts = {
        ...opts,
        body: await seal(m[1], m[2], opts.body),
        headers: { 'Content-Type': 'application/x-orbiscan-chiffre' },
      };
    }
    return send(url, opts);
  };

  document.addEventListener('DOMContentLoaded', () => {
    const foot = document.querySelector('footer');
    if (foot) foot.textContent = 'Par Orbismini : photos chiffrées sur ce téléphone, lisibles seulement par le PC.';
  });
})();
