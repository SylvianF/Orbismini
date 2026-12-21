// Ticket de carburant envoyé depuis la pompe, rangé tout seul par Orbis dans « <Agence> - Orbis range ».
// Sur ce téléphone : photo recadrée sur la feuille A4 (scan-feuille.js) et remise au propre (comme
// scanLook d'Orbis), puis agence, montant et jour scellés ENSEMBLE pour chaque PC jumelé (sa clé
// publique, RSA-OAEP 2048 + AES-256-GCM) et signés avec le secret que seuls ce téléphone et ce PC
// connaissent (jumelage par le code à 2 chiffres affiché sur le PC). Orbismini (tickets_boite.py) ne
// garde qu'un paquet illisible ; le relais du PC refuse tout ticket mal signé.
// Le ticket scellé reste ici (IndexedDB) jusqu'à « rangé », et repart tout seul si Orbismini l'a perdu.
(() => {
  'use strict';
  const view = document.getElementById('view-ticket');
  if (!view) return;
  const CITIES = ['Troyes', 'Nancy', 'Calais']; // ordre voulu par Sylvian partout : Troyes, Nancy, Calais
  // Type de dépense (nom du PDF dans Orbis : « Péage 20.11 (12,40€).pdf »…).
  const KINDS = { carburant: 'Carburant', peage: 'Péage', restaurant: 'Restaurant', parking: 'Parking' };
  const SETTINGS = 'orbismini-tickets';
  const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids.filter(k => k != null && k !== ''));
    return e;
  };
  const bytes = s => new TextEncoder().encode(s);
  const hex = buf => [...new Uint8Array(buf)].map(x => x.toString(16).padStart(2, '0')).join('');
  const b64 = buf => {
    const u = new Uint8Array(buf);
    let s = '';
    for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
    return btoa(s);
  };
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const euro = a => Number(a).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' €';
  // Jour « AAAA-MM-JJ » à l'heure du téléphone, décalé de « back » jours en arrière.
  const isoDay = (back = 0) => {
    const d = new Date();
    d.setDate(d.getDate() - back);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  };
  const OLDEST = 90; // jours : le relais du PC refuse un ticket plus ancien (orbiscan_tickets.py)
  const dayText = d => new Date(d + 'T12:00').toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' });

  // Identifiant secret de ce téléphone (le même que pour l'alerte de cours).
  function device() {
    let id = localStorage.getItem('orbismini-appareil');
    if (!/^[0-9a-f]{32}$/.test(id || '')) {
      id = hex(crypto.getRandomValues(new Uint8Array(16)));
      localStorage.setItem('orbismini-appareil', id);
    }
    return id;
  }
  // Réglages : PC jumelés {pc: {name, key, secret}}, nom du téléphone, dernière agence.
  function settings() {
    try {
      const s = JSON.parse(localStorage.getItem(SETTINGS) || '{}');
      return {
        links: s.links || {},
        phoneName: s.phoneName || '',
        city: CITIES.includes(s.city) ? s.city : '',
        kind: KINDS[s.kind] ? s.kind : 'carburant',
      };
    } catch {
      return { links: {}, phoneName: '', city: '', kind: 'carburant' };
    }
  }
  // Application iPhone : le jumelage (secret et clé publique de chaque PC) est donné à
  // l'application, qui lit elle-même les rappels d'Orbis dans le paquet des Chiffres et scelle
  // ses courriers (fenêtre de la cloche). Rien hors de l'application.
  function shareLinks() {
    const bridge = window.webkit?.messageHandlers?.jumelage;
    if (!bridge) return;
    const s = settings(),
      links = {};
    for (const [pc, l] of Object.entries(s.links))
      if (l && l.secret && l.key && l.key.n && l.key.e) links[pc] = { secret: l.secret, key: { n: l.key.n, e: l.key.e } };
    bridge.postMessage({ links, phoneName: s.phoneName || '' });
  }
  const save = s => {
    localStorage.setItem(SETTINGS, JSON.stringify(s));
    shareLinks();
  };
  shareLinks();

  // ---------------------------------------------------------------- tickets en route (IndexedDB)
  function db() {
    return new Promise((ok, ko) => {
      const r = indexedDB.open('orbismini-tickets', 1);
      r.onupgradeneeded = () => r.result.createObjectStore('outbox', { keyPath: 'id' });
      r.onsuccess = () => ok(r.result);
      r.onerror = () => ko(r.error);
    });
  }
  async function store(mode, fn) {
    const d = await db();
    return new Promise((ok, ko) => {
      const tx = d.transaction('outbox', mode);
      const req = fn(tx.objectStore('outbox'));
      tx.oncomplete = () => ok(req?.result);
      tx.onerror = () => ko(tx.error);
    });
  }
  const outbox = () => store('readonly', s => s.getAll()).then(v => (v || []).sort((a, b) => a.created - b.created));
  const put = t => store('readwrite', s => s.put(t));
  const drop = id => store('readwrite', s => s.delete(id));

  // ---------------------------------------------------------------- chiffrement et signature
  // Même enveloppe que les photos d'Orbiscan : OSC1 | taille | clé AES enveloppée | iv | chiffré.
  async function seal(key, path, data) {
    const pub = await crypto.subtle.importKey(
      'jwk',
      { kty: 'RSA', n: key.n, e: key.e, alg: 'RSA-OAEP-256', ext: true },
      { name: 'RSA-OAEP', hash: 'SHA-256' },
      false,
      ['encrypt']
    );
    const aes = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt']);
    const wrapped = new Uint8Array(
      await crypto.subtle.encrypt({ name: 'RSA-OAEP' }, pub, await crypto.subtle.exportKey('raw', aes))
    );
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const sealed = new Uint8Array(
      await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: bytes(path) }, aes, data)
    );
    const head = new Uint8Array([79, 83, 67, 49, wrapped.length >> 8, wrapped.length & 255]);
    const out = new Uint8Array(head.length + wrapped.length + iv.length + sealed.length);
    out.set(head);
    out.set(wrapped, head.length);
    out.set(iv, head.length + wrapped.length);
    out.set(sealed, head.length + wrapped.length + iv.length);
    return out;
  }
  async function mac(secret, parts) {
    const k = await crypto.subtle.importKey('raw', unb64(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    return hex(await crypto.subtle.sign('HMAC', k, bytes(parts.join('|'))));
  }

  // ---------------------------------------------------------------- photo (comme Orbis)
  // Recadrage sur la feuille puis mise au propre : scan-propre.js (partagé avec Orbiscan).
  const scanLook = src => window.GoldScanLook(src);

  // ---------------------------------------------------------------- envoi et suivi
  async function deliver(t) {
    const r = await fetch('/api/tickets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Appareil': device() },
      body: JSON.stringify({ id: t.id, packets: t.packets }),
      cache: 'no-store',
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(data.error || 'Orbismini ne répond pas (' + r.status + ')');
    return data.state;
  }
  // État de chaque ticket en route ; inconnu d'Orbismini (redémarré) : renvoyé.
  // ---------------------------------------------------------------- propositions de rachat
  // Trace d'une proposition envoyée au client (Rachat → Imprimer → « Envoyer au client », print.js)
  // vers « Dernières propositions » d'Orbis : même enveloppe et même boîte aux lettres que les
  // tickets, id « p<AAAAMMJJ>-<20 hex> », chemin scellé « /proposition/<id> ». Le texte « data » est
  // signé tel quel : mac = HMAC(secret, "proposition1|id|phone|sha256(data)"). Format convenu avec
  // le relais Orbiscan et Orbis (consigne-relais-propositions.md, 27/11/2026). Gardée ici
  // (localStorage) jusqu'à « rangé », renvoyée toute seule si Orbismini l'a perdue.
  const PROPOSALS = 'orbismini-propositions';
  const proposals = () => {
    try {
      return JSON.parse(localStorage.getItem(PROPOSALS) || '[]') || [];
    } catch {
      return [];
    }
  };
  const keepProposals = list => {
    try {
      localStorage.setItem(PROPOSALS, JSON.stringify(list.slice(-20)));
    } catch {}
  };
  // Courrier scellé pour chaque PC jumelé (même enveloppe et même boîte que les tickets), gardé ici
  // jusqu'à « rangé ». payload(link) donne le contenu signé avec le secret de ce jumelage.
  async function courrier(id, path, payload) {
    const links = Object.entries(settings().links);
    if (!links.length) throw new Error('Ce téléphone n’est jumelé avec aucun PC (Scan → Ticket de frais).');
    const p = { id, created: Date.now(), state: 'nouveau', packets: {} };
    for (const [pc, link] of links) p.packets[pc] = b64(await seal(link.key, path, bytes(JSON.stringify(await payload(link)))));
    keepProposals([...proposals(), p]);
    followProposals();
    return id;
  }
  const newId = letter => letter + new Date().toISOString().slice(0, 10).replace(/-/g, '') + '-' + hex(crypto.getRandomValues(new Uint8Array(10)));

  async function proposition(d) {
    const st = settings(),
      links = Object.entries(st.links);
    if (!links.length) return false; // téléphone jamais jumelé avec un PC : pas de trace possible
    const now = new Date();
    const id = newId('p');
    const data = JSON.stringify({
      city: d.city,
      contact: d.contact,
      client: d.client,
      rows: d.rows,
      lines: d.lines || [],
      at: now.toISOString(),
      phoneName: st.phoneName || '',
    });
    const digest = hex(await crypto.subtle.digest('SHA-256', bytes(data)));
    await courrier(id, '/proposition/' + id, async link => ({
      v: 1,
      genre: 'proposition',
      id,
      phone: device(),
      data,
      mac: await mac(link.secret, ['proposition1', id, device(), digest]),
    }));
    return true;
  }
  // « Virement fait » (chiffres.js, section Demandes de virement) : marquage scellé comme un ticket,
  // chemin « /ticket/<id> », mac = HMAC(secret, "virement1|id|rid|qui|quand|phone"). Un nouvel id à
  // chaque appui. Format : consigne-virements-telephone.md (session Orbis, 27/11/2026).
  async function virementFait(rid, qui) {
    const id = newId('v'),
      quand = new Date().toISOString();
    return courrier(id, '/ticket/' + id, async link => ({
      genre: 'virement-fait',
      id,
      phone: device(),
      rid,
      qui,
      quand,
      mac: await mac(link.secret, ['virement1', id, rid, qui, quand, device()]),
    }));
  }
  async function followProposals() {
    const week = Date.now() - 7 * 86400e3;
    const list = proposals().filter(p => p.created > week);
    if (!list.length) return keepProposals([]);
    try {
      const r = await fetch('/api/tickets/etat?ids=' + list.map(p => p.id).join(','), {
        headers: { 'X-Appareil': device() },
        cache: 'no-store',
      });
      const states = (await r.json()).states || {};
      for (const p of list) {
        p.state = states[p.id] === 'inconnu' || !states[p.id] ? await deliver(p).catch(() => p.state) : states[p.id];
      }
    } catch {}
    keepProposals(list.filter(p => p.state !== 'range'));
  }
  window.OrbisminiPropositions = { envoyer: proposition };
  window.OrbisminiCourrier = { virementFait };

  async function follow() {
    followProposals();
    const list = await outbox().catch(() => []);
    const open = list.filter(t => t.state !== 'range');
    if (open.length) {
      try {
        const r = await fetch('/api/tickets/etat?ids=' + open.map(t => t.id).join(','), {
          headers: { 'X-Appareil': device() },
          cache: 'no-store',
        });
        const states = (await r.json()).states || {};
        for (const t of open) {
          let s = states[t.id];
          if (s === 'inconnu') s = await deliver(t).catch(() => 'inconnu');
          if (s && s !== t.state) {
            t.state = s;
            if (s === 'range') {
              t.packets = null; // rangé : plus rien à garder que la trace
              t.filed = Date.now();
            }
            await put(t);
          }
        }
      } catch {}
    }
    // Trace des tickets rangés gardée 3 jours.
    for (const t of list) if (t.state === 'range' && Date.now() - (t.filed || 0) > 3 * 86400e3) await drop(t.id);
    drawList();
  }

  // ---------------------------------------------------------------- jumelage
  async function peers() {
    const r = await fetch('/api/orbiscan/peers', { cache: 'no-store' });
    return ((await r.json().catch(() => ({}))).peers || []).filter(p => p.key);
  }
  async function pair(peer, code, name, msg) {
    const s = settings();
    const secret = b64(crypto.getRandomValues(new Uint8Array(32)));
    const body = await seal(
      peer.key,
      '/api/ticket/pair',
      bytes(JSON.stringify({ code, phone: device(), name, secret }))
    );
    const r = await fetch('/api/orbiscan/pc/' + peer.pc + '/api/ticket/pair', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-orbiscan-chiffre' },
      body,
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok)
      throw Error(
        data.error === 'code'
          ? 'Code refusé. Sur le PC, dans Orbis : Charges → « Téléphones des tickets » → « Relier un téléphone », puis tape le code affiché.'
          : data.error === 'tickets' || r.status === 403
            ? 'Ce PC n’a pas encore la mise à jour des tickets.'
            : data.error || 'Jumelage impossible (' + r.status + ')'
      );
    s.links[peer.pc] = { name: peer.name, key: peer.key, secret };
    s.phoneName = name;
    save(s);
    msg(peer.name + ' : jumelé ✓');
  }
  async function unlink(pc) {
    const s = settings(),
      link = s.links[pc];
    if (!link) return;
    let told = false;
    try {
      const body = await seal(
        link.key,
        '/api/ticket/unlink',
        bytes(JSON.stringify({ phone: device(), mac: await mac(link.secret, ['unlink', device()]) }))
      );
      const r = await fetch('/api/orbiscan/pc/' + pc + '/api/ticket/unlink', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-orbiscan-chiffre' },
        body,
      });
      told = r.ok;
    } catch {}
    delete s.links[pc];
    save(s);
    return told;
  }

  // ---------------------------------------------------------------- écran
  const list = el('div', { className: 'tk-list' });
  async function drawList() {
    const items = await outbox().catch(() => []);
    const words = {
      nouveau: 'Gardé ici, part au retour du réseau',
      attente: 'En attente du PC',
      recu: 'Reçu par le PC',
      range: 'Rangé ✓',
      inconnu: 'Renvoi en cours',
    };
    list.replaceChildren(
      ...(items.length ? [el('h3', { className: 'list-heading', textContent: 'Tickets envoyés' })] : []),
      ...items
        .slice()
        .reverse()
        .map(t =>
          el(
            'div',
            { className: 'tk-item' + (t.state === 'range' ? ' done' : '') },
            el('span', { textContent: (KINDS[t.kind] || 'Carburant') + ' · ' + t.city + ' · ' + euro(t.amount) + ' · ' + dayText(t.day) }),
            el('b', { textContent: words[t.state] || t.state })
          )
        )
    );
  }

  function draw(message) {
    const s = settings();
    const linked = Object.entries(s.links);
    const msg = el('p', { className: 'small tk-msg', textContent: message || '' });
    const say = (text, bad) => {
      msg.textContent = text;
      msg.classList.toggle('tk-bad', !!bad);
    };
    // Agence et type de dépense (retenus d'une fois sur l'autre).
    let city = s.city,
      kind = s.kind;
    const choice = (cls, options, get, set) => {
      const row = el('div', { className: cls, role: 'group' });
      const paint = () =>
        row.replaceChildren(
          ...options.map(([value, label]) =>
            el('button', {
              type: 'button',
              textContent: label,
              className: value === get() ? 'chosen' : '',
              onclick: () => {
                set(value);
                paint();
              },
            })
          )
        );
      paint();
      return row;
    };
    const remember = (k, v) => {
      const st = settings();
      st[k] = v;
      save(st);
    };
    const cityRow = choice('tk-cities', CITIES.map(c => [c, c]), () => city, v => remember('city', (city = v)));
    const kindRow = choice('tk-kinds', Object.entries(KINDS), () => kind, v => remember('kind', (kind = v)));
    // Photo.
    let photo = null;
    const preview = el('img', { className: 'tk-preview', alt: 'Ticket remis au propre', hidden: true });
    const file = el('input', { type: 'file', accept: 'image/*', hidden: true });
    file.setAttribute('capture', 'environment');
    const shoot = el('button', { type: 'button', className: 'secondary', textContent: '📷 Photographier le ticket' });
    shoot.onclick = () => file.click();
    file.onchange = async () => {
      const f = file.files[0];
      file.value = '';
      if (!f) return;
      shoot.disabled = true;
      shoot.textContent = 'Mise au propre…';
      try {
        const url = URL.createObjectURL(f);
        const jpeg = await scanLook(url);
        URL.revokeObjectURL(url);
        photo = { jpeg };
        preview.src = 'data:image/jpeg;base64,' + jpeg;
        preview.hidden = false;
        shoot.textContent = '📷 Reprendre la photo';
        say('');
      } catch (e) {
        say(e.message || 'Photo illisible', true);
        shoot.textContent = '📷 Photographier le ticket';
      } finally {
        shoot.disabled = false;
      }
    };
    // Date du ticket (demande de Sylvian, 21/12/2026) : aujourd'hui par défaut, modifiable. Tant
    // qu'elle n'a pas été changée, elle suit le jour (page restée ouverte la nuit).
    let ownDay = false;
    const day = el('input', { type: 'date', className: 'tk-date' });
    day.setAttribute('aria-label', 'Date du ticket');
    const freshDay = () => {
      day.min = isoDay(OLDEST);
      day.max = isoDay();
      if (!ownDay || !day.value) day.value = isoDay();
    };
    day.onchange = () => {
      ownDay = !!day.value && day.value !== isoDay();
      freshDay(); // date effacée : aujourd'hui
    };
    day.onfocus = freshDay;
    freshDay();
    // Montant.
    const amount = el('input', { inputMode: 'decimal', placeholder: '0,00', autocomplete: 'off' });
    amount.setAttribute('aria-label', 'Montant du ticket en euros');
    const send = el('button', { type: 'button', className: 'primary', textContent: 'Envoyer' });
    send.onclick = async () => {
      const st = settings(),
        links = Object.entries(st.links);
      const value = Number(amount.value.replace(/[\s  €]/g, '').replace(',', '.'));
      if (!links.length) return say('Jumelle d’abord ce téléphone avec un PC (plus bas).', true);
      if (!city) return say('Choisis l’agence.', true);
      if (!photo) return say('Prends d’abord la photo du ticket.', true);
      if (!(value > 0 && value <= 9999.99)) return say('Tape le montant du ticket, par exemple 71,88.', true);
      freshDay();
      const ticketDay = day.value;
      if (ticketDay > isoDay()) return say('La date du ticket est dans le futur.', true);
      if (ticketDay < isoDay(OLDEST)) return say('Ticket trop ancien : le PC accepte jusqu’à ' + OLDEST + ' jours.', true);
      send.disabled = true;
      send.textContent = 'Chiffrement…';
      try {
        const t = {
          id: 't' + ticketDay.replace(/-/g, '') + '-' + hex(crypto.getRandomValues(new Uint8Array(10))),
          city,
          kind,
          amount: value.toFixed(2),
          day: ticketDay,
          created: Date.now(),
          state: 'nouveau',
          packets: {},
        };
        const jpegBytes = unb64(photo.jpeg);
        const jpegHash = hex(await crypto.subtle.digest('SHA-256', jpegBytes));
        for (const [pc, link] of links) {
          const signature = await mac(link.secret, ['ticket2', t.id, t.city, kind, t.amount, t.day, device(), jpegHash]);
          const payload = JSON.stringify({ v: 2, id: t.id, city, kind, amount: t.amount, day: t.day, phone: device(), jpeg: photo.jpeg, mac: signature });
          t.packets[pc] = b64(await seal(link.key, '/ticket/' + t.id, bytes(payload)));
        }
        await put(t); // gardé ici jusqu'à « rangé »
        send.textContent = 'Envoi…';
        try {
          t.state = await deliver(t);
          await put(t);
          draw('Ticket envoyé : ' + KINDS[kind] + ', ' + city + ', ' + euro(t.amount) + ', du ' + dayText(t.day) + '. Le PC le rangera tout seul.');
        } catch (e) {
          draw(
            navigator.onLine === false || e instanceof TypeError
              ? 'Pas de réseau : ticket gardé sur ce téléphone. Il partira tout seul dès que le réseau revient, Orbismini ouvert (ou à sa prochaine ouverture).'
              : 'Ticket gardé sur ce téléphone, envoi réessayé tout seul : ' + e.message
          );
        }
        drawList();
      } catch (e) {
        say(e.message || 'Envoi impossible', true);
        send.disabled = false;
        send.textContent = 'Envoyer';
      }
    };
    // PC jumelés et jumelage.
    const pcs = el(
      'div',
      { className: 'tk-pcs' },
      el('h3', { className: 'list-heading', textContent: 'PC qui reçoivent les tickets' }),
      ...(linked.length
        ? linked.map(([pc, link]) =>
            el(
              'div',
              { className: 'tk-item' },
              el('span', { textContent: link.name }),
              el('button', {
                type: 'button',
                className: 'quiet',
                textContent: 'Délier',
                onclick: async () => {
                  if (!confirm('Délier « ' + link.name + ' » ? Ce PC ne recevra plus les tickets de ce téléphone.')) return;
                  const told = await unlink(pc);
                  draw(told ? link.name + ' délié.' : link.name + ' délié ici. Délie aussi ce téléphone dans Orbis, sur ce PC.');
                },
              })
            )
          )
        : [el('p', { className: 'small', textContent: 'Aucun PC jumelé pour l’instant.' })])
    );
    const pairBox = el('details', { className: 'ga-help' }, el('summary', { textContent: 'Jumeler ce téléphone avec un PC' }));
    const pairMsg = el('p', { className: 'small' });
    const pairList = el('div');
    const name = el('input', { value: s.phoneName, placeholder: 'Nom du téléphone (ex. iPhone Sylvian)', maxLength: 40 });
    name.setAttribute('aria-label', 'Nom du téléphone');
    name.addEventListener('input', () => name.classList.remove('tk-missing'));
    const look = el('button', { type: 'button', className: 'secondary', textContent: 'Chercher les PC' });
    look.onclick = async () => {
      pairMsg.textContent = 'Recherche…';
      const found = await peers().catch(() => []);
      pairMsg.textContent = found.length
        ? 'Sur le PC, dans Orbis : Charges → « Téléphones des tickets » → « Relier un téléphone ». Tape ici le code à 2 chiffres affiché.'
        : 'Aucun PC sur ce réseau : connecte-toi au Wi-Fi du magasin, PC allumé.';
      pairList.replaceChildren(
        ...found.map(peer => {
          const code = el('input', { inputMode: 'numeric', maxLength: 2, placeholder: 'Code' });
          code.setAttribute('aria-label', 'Code à 2 chiffres affiché sur ' + peer.name);
          const go = el('button', { type: 'button', className: 'secondary', textContent: 'Jumeler' });
          // Message juste sous la ligne du PC, case fautive entourée et sélectionnée.
          const rowMsg = el('p', { className: 'small tk-bad tk-pair-msg' });
          const fail = (text, field) => {
            rowMsg.textContent = text;
            for (const f of [name, code]) f.classList.toggle('tk-missing', f === field);
            if (field) {
              field.focus();
              field.scrollIntoView({ block: 'center', behavior: 'smooth' });
            }
          };
          go.onclick = async () => {
            if (!name.value.trim()) return fail('Donne d’abord un nom à ce téléphone (case au-dessus).', name);
            if (!/^\d{2}$/.test(code.value)) return fail('Tape le code à 2 chiffres affiché sur le PC.', code);
            fail('');
            go.disabled = true;
            go.textContent = 'Jumelage…';
            try {
              await pair(peer, code.value, name.value.trim(), t => draw(t));
            } catch (e) {
              fail(e.message);
              go.disabled = false;
              go.textContent = 'Jumeler';
            }
          };
          return el('div', {}, el('div', { className: 'tk-pair' }, el('span', { textContent: peer.name }), code, go), rowMsg);
        })
      );
    };
    pairBox.append(
      el('p', { className: 'small', textContent: 'Une fois par PC, au magasin, sur le Wi-Fi du PC. Les tickets partent ensuite de n’importe où, réseau mobile compris.' }),
      name,
      look,
      pairMsg,
      pairList
    );
    if (!linked.length) pairBox.open = true;
    view.replaceChildren(
      el(
        'section',
        { className: 'section tk' },
        el('div', { className: 'eyebrow', textContent: 'TICKET DE FRAIS' }),
        el('p', { className: 'small', textContent: 'Pose le ticket sur la carte d’échelle ou une feuille A4 blanche : il sera redressé, à sa taille réelle.' }),
        el('label', { className: 'tk-label', textContent: 'Agence' }),
        cityRow,
        el('label', { className: 'tk-label', textContent: 'Type' }),
        kindRow,
        el('label', { className: 'tk-label', textContent: 'Photo' }),
        shoot,
        file,
        preview,
        el('label', { className: 'tk-label', textContent: 'Date du ticket' }),
        day,
        el('label', { className: 'tk-label', textContent: 'Montant (€)' }),
        amount,
        send,
        msg,
        list
      ),
      el('section', { className: 'section' }, pcs, pairBox)
    );
    drawList();
  }

  const visible = () => document.body.dataset.view === 'ticket';
  window.addEventListener('view-changed', () => visible() && (draw(), follow()));
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && follow());
  window.addEventListener('online', () => follow()); // réseau revenu (sortie de parking…) : envoi aussitôt
  draw();
  follow();
  setInterval(() => document.visibilityState === 'visible' && follow(), 60000);
})();
