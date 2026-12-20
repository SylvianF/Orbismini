(() => {
  'use strict';
  // Onglet Achat/Vente : « Proposition de rachat » (estimation.js) ou « Bordereau de précommande ».
  // Le bordereau est celui d'Orbis (precommande_pdf.py, fabriqué par le serveur, precommande.py) :
  // lignes {désignation, quantité, cours de référence, FC %, métal}, marge d'erreur de 3 %, port
  // de 30 €, TVA de 20 % sur les lingots d'argent et de platine. Pas d'anciennes précommandes, pas
  // de grille des FC, pas de fiche client, pas de mode de règlement (demande de Sylvian du
  // 28/11/2026). Les totaux sont calculés ici, au centime près comme dans le PDF.
  const view = document.getElementById('view-rachat');
  if (!view) return;
  const MODE = 'orbismini-achat-vente';
  const DRAFT = 'orbismini-precommande'; // lignes et cases cochées, jamais le client
  const KEPT = 'orbismini-proposition'; // agence et contact, partagés avec la proposition (print.js)
  const read = key => {
    try {
      return JSON.parse(localStorage.getItem(key) || 'null');
    } catch {
      return null;
    }
  };
  const write = (key, value) => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {}
  };
  const money = n =>
    Number.isFinite(n) ? n.toLocaleString('fr-FR', { style: 'currency', currency: 'EUR' }) : '—';
  const number = v => {
    const s = String(v ?? '')
      .replace(/[\s  €]/g, '')
      .replace(',', '.');
    return /^\d+(\.\d+)?$/.test(s) ? Number(s) : NaN;
  };
  const round = n => Math.round(n * 100 + 1e-7) / 100;
  const escape = s =>
    String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const METALS = ['Or', 'Argent', 'Platine', 'Palladium'];
  const blank = () => ({ name: '', qty: '1', reference: '', fc: '', metal: 'Or' });

  // ---------------------------------------------------------------- bascule entre les deux documents
  const toggle = document.createElement('div');
  toggle.className = 'av-switch';
  toggle.setAttribute('role', 'group');
  toggle.setAttribute('aria-label', 'Document');
  toggle.innerHTML =
    '<button type="button" data-doc="rachat">Proposition de rachat</button><button type="button" data-doc="precommande">Bordereau de précommande</button>';
  const root = document.createElement('section');
  root.id = 'precommande-client';
  root.className = 'section';
  root.innerHTML =
    '<div class="est-head"><h2>Bordereau de précommande</h2></div><div id="pc-rows"></div><div class="est-add-wrap"><button type="button" id="pc-add">＋ Ajouter une ligne</button></div><div class="pc-options"><label><input type="checkbox" id="pc-margin">Marge d’erreur de 3 %</label><label><input type="checkbox" id="pc-shipping">Port, emballage et assurance (30 €)</label></div><div class="est-summary"><div id="pc-totals"></div></div><div class="pc-client"><div class="est-fields"><label class="pc-wide">Nom et prénom du client<input id="pc-name" autocomplete="off"></label><label>Téléphone<input id="pc-phone" type="tel" autocomplete="off"></label><label>Adresse e-mail<input id="pc-email" type="email" autocomplete="off"></label></div><div class="est-mode pc-agencies"><span>Agence</span><div><button type="button" data-agence="Troyes">Troyes</button><button type="button" data-agence="Nancy">Nancy</button><button type="button" data-agence="Calais">Calais</button></div></div><div class="est-fields"><label class="pc-wide">Votre contact<input id="pc-contact" autocomplete="off" placeholder="Votre prénom"></label></div></div><p id="pc-error" role="alert"></p><div class="est-reset-wrap"><button type="button" id="pc-reset" class="secondary">Réinitialiser</button><button type="button" id="pc-send">Envoyer au client</button></div>';
  view.prepend(toggle, root);
  const $ = id => document.getElementById(id);
  function show(doc) {
    view.dataset.doc = doc;
    toggle.querySelectorAll('button').forEach(b => b.classList.toggle('chosen', b.dataset.doc === doc));
    write(MODE, doc);
    if (doc === 'precommande') loadProducts();
  }
  toggle.addEventListener('click', e => {
    const b = e.target.closest('[data-doc]');
    if (b) show(b.dataset.doc);
  });

  // ---------------------------------------------------------------- produits proposés (cours du jour)
  // Liste vide ou en échec (réseau, serveur qui redémarre) : redemandée à la prochaine saisie.
  let products = null,
    loading = null,
    failed = false;
  function loadProducts() {
    if (products || loading) return;
    loading = fetch('/api/precommande/produits', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : { products: [] }))
      .catch(() => ({ products: [] }))
      .then(d => {
        const list = (d.products || []).filter(p => p && p.name && number(p.reference) > 0);
        products = list.length ? list : null;
        failed = !list.length;
        loading = null;
        const field = document.activeElement;
        if (field?.dataset?.f === 'name' && root.contains(field)) field.dispatchEvent(new Event('focus'));
      });
  }
  // Désignation : on tape, la liste des produits au cours du jour se resserre (accents ignorés) ;
  // un produit choisi remplit la désignation, le métal et le cours. Saisie libre possible.
  const plain = s =>
    String(s)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase();
  function suggest(input, list, l) {
    const words = plain(input.value).trim().split(/\s+/).filter(Boolean);
    if (!products) loadProducts();
    const found = (products || []).filter(p => words.every(w => plain(p.name + ' ' + p.metal).includes(w))).slice(0, 15);
    list.replaceChildren();
    for (const p of found) {
      const b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('role', 'option');
      b.textContent = p.name + ' · ' + p.metal + ' · ' + money(number(p.reference));
      b.addEventListener('pointerdown', e => e.preventDefault());
      b.onclick = () => {
        Object.assign(l, { name: p.name, metal: p.metal, reference: number(p.reference).toFixed(2).replace('.', ',') });
        render();
      };
      list.append(b);
    }
    if (!products && !input.value.trim()) {
      const empty = document.createElement('div');
      empty.className = 'product-empty';
      empty.textContent = failed ? 'Cours indisponibles : saisie libre' : 'Chargement des cours…';
      list.append(empty);
    }
    list.hidden = !list.children.length;
  }

  // ---------------------------------------------------------------- lignes et totaux
  const draft = read(DRAFT) || {};
  let lines = Array.isArray(draft.lines) && draft.lines.length ? draft.lines.map(l => ({ ...blank(), ...l })) : [blank()];
  $('pc-margin').checked = draft.margin !== false;
  $('pc-shipping').checked = draft.shipping === true;
  const save = () => write(DRAFT, { lines, margin: $('pc-margin').checked, shipping: $('pc-shipping').checked });
  const taxed = l => /lingot/i.test(l.name) && (l.metal === 'Argent' || l.metal === 'Platine');
  // Pièces d'argent françaises à la TVA sur la marge (règle de Sylvian du 20/12/2026, comme
  // precommande_pdf.py et tva_marge.py d'Orbis) : 20 % de (prix HT − prix d'achat), payés par le
  // client sur une ligne à part. Le téléphone n'a pas le stock : toutes comptent commandées à
  // Goldtrade au cours, soit 20 % du courtage, arrondi par pièce.
  const MARGIN_VAT = /^(50 francs hercule|10 francs hercule|5 francs semeuse|5 francs hercule|ecu\b|10 francs turin|20 francs turin|100 francs argent)/;
  const marginVat = l =>
    (!l.metal || l.metal === 'Argent') &&
    MARGIN_VAT.test(String(l.name || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/\s+/).filter(Boolean).join(' '));
  function line(l) {
    const q = number(l.qty),
      p = number(l.reference),
      f = number(l.fc);
    const valid = l.name.trim() && Number.isInteger(q) && q > 0 && p > 0 && f >= 0 && f <= 100;
    if (!valid) return null;
    const unit = round(p * (1 + f / 100));
    const tvaM = marginVat(l);
    return { gross: q * p, unit, total: round(q * unit), vat: taxed(l), tvaM, marginVat: tvaM && unit > p ? q * round((unit - p) * 0.2) : 0 };
  }
  function totals() {
    let gross = 0,
      brut = 0,
      taxable = 0,
      tvaMarge = 0;
    const rows = lines.map(line);
    for (const r of rows) {
      if (!r) continue;
      gross += r.gross;
      brut += r.total;
      tvaMarge += r.marginVat;
      if (r.vat) taxable += r.total;
    }
    tvaMarge = round(tvaMarge);
    const provision = $('pc-margin').checked ? round(gross * 0.03) : 0,
      shipping = $('pc-shipping').checked ? 30 : 0,
      vat = round(taxable * 0.2);
    return { rows, gross: round(gross), brut: round(brut), vat, tvaMarge, provision, shipping, total: round(brut + vat + tvaMarge + provision + shipping) };
  }
  function summary() {
    const t = totals();
    lines.forEach((l, i) => {
      const el = $('pc-rows').children[i],
        r = t.rows[i];
      if (!el) return;
      el.querySelector('[data-out="unit"]').textContent = 'P.U. : ' + (r ? money(r.unit) : '—') + (r?.vat ? ' · TVA 20 %' : r?.tvaM ? ' · TVA/M' : '');
      el.querySelector('[data-out="total"]').textContent = 'Montant : ' + (r ? money(r.total) : '—');
    });
    const rows = [
      ['Total brut', t.gross],
      ['Courtage', round(t.brut - t.gross)],
      ['Sous-total produits', t.brut],
      ...(t.vat ? [['TVA 20 % (lingots argent)', t.vat]] : []),
      ...(t.tvaMarge ? [['TVA sur la marge (pièces argent)', t.tvaMarge]] : []),
      ...($('pc-margin').checked ? [['Marge d’erreur 3 %', t.provision]] : []),
      ['Port / emballage / assurance', t.shipping],
    ];
    $('pc-totals').innerHTML =
      rows.map(([k, v]) => `<div class="pc-total"><span>${k}</span><b>${money(v)}</b></div>`).join('') +
      `<div class="pc-total pc-grand"><span>Total à verser</span><strong>${money(t.total)}</strong></div>` +
      (t.rows.some(r => !r) ? '<small class="pc-incomplete">Une ligne incomplète n’est pas comptée.</small>' : '');
    save();
  }
  function render() {
    const box = $('pc-rows');
    box.replaceChildren();
    lines.forEach((l, i) => {
      const el = document.createElement('div');
      el.className = 'est-row';
      el.innerHTML =
        `<div class="est-rowtop"><span class="est-num">${i + 1}.</span><div class="product-search"><input data-f="name" value="${escape(l.name)}" autocomplete="off" placeholder="Désignation (tape pour chercher)" aria-label="Désignation" role="combobox" aria-autocomplete="list"><div class="product-options" role="listbox" hidden></div></div><button type="button" data-action="remove" class="est-remove" title="Supprimer la ligne">×</button></div>` +
        `<div class="est-fields est-two"><label>Quantité<input data-f="qty" inputmode="numeric" value="${escape(l.qty)}"></label>` +
        `<label>FC %<input data-f="fc" inputmode="decimal" value="${escape(l.fc)}" placeholder="Ex. 4"></label>` +
        `<label>Cours / unité (€)<input data-f="reference" inputmode="decimal" value="${escape(l.reference)}"></label>` +
        `<label>Métal<select data-f="metal">${METALS.map(m => `<option${m === l.metal ? ' selected' : ''}>${m}</option>`).join('')}</select></label></div>` +
        '<div class="est-rowbottom"><span data-out="unit"></span><b data-out="total"></b></div>';
      el.addEventListener('input', e => {
        const f = e.target.dataset.f;
        if (!f) return;
        l[f] = e.target.value;
        summary();
      });
      const name = el.querySelector('[data-f="name"]'),
        list = el.querySelector('.product-options');
      name.addEventListener('input', () => suggest(name, list, l));
      name.addEventListener('focus', () => suggest(name, list, l));
      name.addEventListener('blur', () => (list.hidden = true));
      el.querySelector('[data-action="remove"]').onclick = () => {
        lines.splice(i, 1);
        if (!lines.length) lines.push(blank());
        render();
      };
      box.append(el);
    });
    summary();
  }
  $('pc-add').onclick = () => {
    lines.push(blank());
    render();
  };
  $('pc-margin').onchange = $('pc-shipping').onchange = summary;
  $('pc-reset').onclick = () => {
    lines = [blank()];
    for (const id of ['pc-name', 'pc-phone', 'pc-email']) $(id).value = '';
    $('pc-margin').checked = true;
    $('pc-shipping').checked = false;
    $('pc-error').textContent = '';
    render();
  };

  // ---------------------------------------------------------------- agence, contact et envoi
  const kept = () => read(KEPT) || {};
  const keep = v => write(KEPT, { ...kept(), ...v });
  const agencies = [...root.querySelectorAll('[data-agence]')];
  const showAgency = name => agencies.forEach(b => b.classList.toggle('chosen', b.dataset.agence === name));
  agencies.forEach(b =>
    b.addEventListener('click', () => {
      keep({ agence: b.dataset.agence });
      showAgency(b.dataset.agence);
    })
  );
  showAgency(kept().agence);
  $('pc-contact').value = kept().contact || '';
  $('pc-contact').addEventListener('change', () => keep({ contact: $('pc-contact').value.trim() }));
  // Application iPhone à jour : le PDF part par SMS ou e-mail (EstimateShare) ; elle annonce
  // qu'elle sait nommer un bordereau (window.OrbisminiDocuments). Dans Safari : le fichier PDF
  // lui-même par le partage de l'iPhone (Messages, Mail, WhatsApp…), jamais une adresse du site.
  // Safari n'ouvre le partage que sur un toucher : le 1er prépare le PDF, le 2e le partage.
  // Sans partage de fichiers (ordinateur) : PDF téléchargé.
  const share = window.webkit?.messageHandlers?.partager;
  const knows = () => (window.OrbisminiDocuments || []).includes('precommande');
  const send = $('pc-send');
  const fileName = name => 'Bordereau de précommande ' + name.replace(/[\\/:?*"<>|]/g, '') + '.pdf';
  let sharesFiles = false;
  try {
    sharesFiles = !share && !!navigator.canShare?.({ files: [new File(['%PDF'], 'essai.pdf', { type: 'application/pdf' })] });
  } catch {}
  let ready = null; // PDF préparé, oublié dès que le bordereau change
  const label = () => (ready ? 'Partager le PDF' : share || sharesFiles ? 'Envoyer au client' : 'Télécharger le PDF');
  const forget = () => {
    ready = null;
    send.textContent = label();
  };
  root.addEventListener('input', () => ready && forget());
  agencies.forEach(b => b.addEventListener('click', () => ready && forget()));
  send.textContent = label();
  const toBase64 = blob =>
    new Promise((ok, ko) => {
      const reader = new FileReader();
      reader.onload = () => ok(String(reader.result).split(',')[1] || '');
      reader.onerror = () => ko(new Error('PDF illisible'));
      reader.readAsDataURL(blob);
    });
  send.addEventListener('click', async () => {
    const say = text => ($('pc-error').textContent = text);
    if (ready) {
      const file = ready;
      forget();
      return navigator.share({ files: [file], title: file.name }).catch(e => e.name === 'AbortError' || say('Partage impossible : ' + e.message));
    }
    const client = { name: $('pc-name').value.trim(), phone: $('pc-phone').value.trim(), email: $('pc-email').value.trim() };
    const agence = kept().agence;
    if (totals().rows.some(r => !r)) return say('Complète toutes les lignes (désignation, quantité, cours, FC %).');
    if (!client.name) return say('Indique le nom du client.');
    if (!agence) return say('Choisis l’agence du bordereau.');
    if (share && !knows()) return say('Mets à jour Orbismini (TestFlight) pour envoyer un bordereau.');
    const contact = $('pc-contact').value.trim();
    keep({ contact });
    say('');
    send.disabled = true;
    send.textContent = 'Préparation…';
    try {
      const r = await fetch('/api/precommande', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        cache: 'no-store',
        body: JSON.stringify({ agence, contact, client, lines, margin: $('pc-margin').checked, shipping: $('pc-shipping').checked }),
      });
      if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || 'Orbismini ne répond pas (' + r.status + ')');
      const blob = await r.blob();
      if (share) return share.postMessage({ pdf: await toBase64(blob), document: 'precommande', client: client.name, phone: client.phone, email: client.email });
      if (sharesFiles) {
        ready = new File([blob], fileName(client.name), { type: 'application/pdf' });
        return;
      }
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = fileName(client.name);
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) {
      say(e.message || 'Envoi impossible');
    } finally {
      send.disabled = false;
      send.textContent = label();
    }
  });

  render();
  show(read(MODE) === 'precommande' ? 'precommande' : 'rachat');
})();
