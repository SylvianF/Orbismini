"""Bordereau de précommande saisi sur le téléphone (PDF A4) : ReportLab, ses polices Vera
et proposition_pdf.py (aides de dessin), rien d'autre.

Copie fidèle, pour Orbismini (« Envoyer au client » de l'application iPhone, demande de
Sylvian du 28/11/2026), du bordereau d'Orbis (pdf_document.make_pdf) et de son calcul
(precommande.Precommande.calculate), sans ce que le téléphone ne saisit pas : grille des FC,
fiche client, plan de règlement, sachets et tubes. Orbis ne s'en sert pas lui-même. À chaque
changement de make_pdf ou de calculate, reporter ici, puis prévenir la session Orbismini
pour qu'elle recopie ce fichier tel quel (avec proposition_pdf.py).

make(lines, client, agency, contact, now=None, logo=None, margin=True, shipping=False)
  -> octets du PDF ; ValueError avec un message à montrer tel quel.
totals(lines, margin=True, shipping=False)
  -> montants calculés, en texte « 1234.50 », pour l'affichage pendant la saisie.

- lines : [{name, qty, reference, fc, metal}]
  · name : désignation imprimée (obligatoire) ;
  · qty : nombre de pièces ou de lingots, entier > 0 ;
  · reference : cours en € par unité, > 0 (« 1 234,50 » ou 1234.5) ;
  · fc : frais de courtage en %, de 0 à 100 ;
  · metal : « Or », « Argent », « Platine »… (facultatif) ; la TVA de 20 % s'applique,
    comme dans Orbis, aux lignes dont le nom contient « lingot » et dont le métal est
    l'argent ou le platine (sans metal : le nom contient « argent » ou « platine »).
- client : {name, phone, email} (seul le nom est obligatoire ; address, postalCode et city
  sont imprimés s'ils sont donnés) ;
- agency : {company, address, phone, email, iban, bic} : mentions de l'agence et
  coordonnées bancaires imprimées en bas (le client verse les fonds par virement) ;
- contact : « Votre contact : … » ;
- margin : marge d'erreur de 3 % du total brut (cochée par défaut dans Orbis) ;
- shipping : port, emballage et assurance, 30 € (décoché par défaut dans Orbis) ;
- logo : chemin du logo (logo-impression.jpg à côté de ce fichier par défaut).
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO

from proposition_pdf import A4, Canvas, Feuille, HexColor, black, euro, mm, white, wrap

MAX_LINES = 60
INCOMPLETE = "Une ligne est incomplète. Vérifiez le cours, la quantité et les FC %."


def _number(value):
    """Nombre saisi (« 1 234,50 », 1234.5) ; ValueError s'il n'en est pas un."""
    try:
        n = Decimal(
            str(value).replace(" ", "").replace(" ", "").replace(" ", "").replace(",", ".")
        )
        if not n.is_finite() or abs(n) > Decimal("1000000000000"):
            raise ValueError()
        return n
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Saisissez un nombre valide.")


def _rounded(n):
    return n.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def _fixed(n):
    return format(_rounded(n), ".2f").replace(".", ",")


def _taxed(line):
    """Lingot d'argent ou de platine : TVA de 20 % ajoutée (precommande.silver_bar)."""
    name = str(line.get("name") or "").lower()
    metal = line.get("metal")
    return "lingot" in name and (
        metal in ("Argent", "Platine") if metal else ("argent" in name or "platine" in name)
    )


def _calculate(lines, margin, shipping):
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise ValueError("Le bordereau compte trop de lignes.")
    gross = brut = taxable = Decimal(0)
    rows = []
    for line in lines:
        line = line if isinstance(line, dict) else {}
        row = dict(valid=False, unit=None, total=None, vat=_taxed(line))
        try:
            name = str(line.get("name") or "").strip()
            q, p, f = _number(line.get("qty")), _number(line.get("reference")), _number(line.get("fc"))
            row.update(name=name, qty=q, reference=p, fc=f)
            row["valid"] = bool(name) and len(name) <= 300 and q > 0 and q == q.to_integral_value() and p > 0 and 0 <= f <= 100
        except ValueError:
            pass
        if row["valid"]:
            unit = _rounded(p * (1 + f / 100))
            total = q * unit
            gross += q * p
            brut += total
            if row["vat"]:
                taxable += total
            row.update(unit=unit, total=total)
        rows.append(row)
    provision = _rounded(gross * Decimal(".03")) if margin else Decimal(0)
    port = Decimal(30) if shipping else Decimal(0)
    vat = _rounded(taxable * Decimal(".2"))
    t = dict(baseAmount=gross, brut=brut, fees=brut - gross, vat=vat, provision=provision, shipping=port,
             total=brut + vat + provision + port)
    return rows, t


def totals(lines, margin=True, shipping=False):
    """Montants du bordereau pendant la saisie ; une ligne incomplète est ignorée (valid False)."""
    rows, t = _calculate(lines, margin is not False, shipping is True)
    text = lambda n: None if n is None else format(_rounded(n), ".2f")  # noqa: E731
    out = {k: text(v) for k, v in t.items()}
    out["lines"] = [dict(valid=r["valid"], unit=text(r["unit"]), total=text(r["total"]), vat=r["vat"]) for r in rows]
    out["complete"] = bool(rows) and all(r["valid"] for r in rows)
    return out


def make(lines, client, agency, contact, now=None, logo=None, margin=True, shipping=False):
    """Octets du PDF « Bordereau de précommande »."""
    with_margin = margin is not False
    rows, t = _calculate(lines, with_margin, shipping is True)
    if not rows:
        raise ValueError("Ajoutez au moins un produit.")
    if not all(r["valid"] for r in rows):
        raise ValueError(INCOMPLETE)
    client = dict(client or {})
    if not str(client.get("name") or "").strip():
        raise ValueError("Renseignez le nom du client avant impression.")
    if sum(len(str(v)) for v in client.values()) > 6000:
        raise ValueError("Les coordonnées client sont trop longues.")
    a = dict(agency or {})
    if not all(str(a.get(k) or "").strip() for k in ("company", "iban", "bic")):
        raise ValueError("Les coordonnées bancaires de l'agence manquent.")
    for k in ("address", "phone", "email"):
        a[k] = str(a.get(k) or "")
    output = BytesIO()
    page = Canvas(output, pagesize=A4, pageCompression=1)
    page.setTitle("Bordereau de précommande")
    page.setAuthor("Gold Précommande")
    width = A4[0]
    left = 20 * mm
    right = width - left
    available = right - left
    gold = HexColor("#9c7a35")
    pale = HexColor("#f1ebdd")
    dark = HexColor("#292923")
    sheet = Feuille(page, logo=logo)
    label, block, rule = sheet.label, sheet.block, sheet.rule
    table_top = sheet.header(a, str(contact or ""), "Bordereau de précommande", client, now or datetime.now())
    columns = [available * x for x in [0.34, 0.055, 0.13, 0.09, 0.18, 0.205]]
    x_positions = [left]
    for w in columns:
        x_positions.append(x_positions[-1] + w)
    count = len(rows)
    footer_top = 228
    # Tout doit tenir avant de dessiner : jamais un bordereau coupé sans le dire.
    layout = None
    for size in [9.5, 9, 8.5, 8]:
        min_row = 34 if count <= 2 else 27 if count <= 4 else size + 6
        drawn = []
        for r in rows:
            values = [r["name"], str(int(r["qty"])),_fixed(r["reference"]), _fixed(r["fc"]), _fixed(r["unit"]), _fixed(r["total"])]
            cells = [wrap(v, w - 9, size) for v, w in zip(values, columns)]
            row_height = max(min_row, max(map(len, cells)) * (size + 1.5) + (9 if count <= 4 else 4))
            drawn.append((cells, row_height))
        bottom = table_top - 19 - sum(h for _, h in drawn)
        summary_top = bottom - (16 if count <= 4 else 8)
        summary_step = 17 if count <= 4 else 14
        if summary_top - (8 if t["vat"] else 7) * summary_step >= footer_top + 9:
            layout = (size, drawn, summary_top)
            break
    if layout is None:
        raise ValueError(
            "Le bordereau est trop volumineux pour rester lisible sur une page. Réduisez les descriptions ou répartissez les produits sur deux bordereaux."
        )
    size, drawn, summary_top = layout
    page.setFillColor(pale)
    page.rect(left, table_top - 19, available, 19, fill=1, stroke=0)
    for i, title in enumerate(["Produit", "Qté", "Cours €", "FC %", "Prix unit. €", "Montant €"]):
        label(x_positions[i] + 5 if i == 0 else x_positions[i + 1] - 5, table_top - 12, title, 8, align="left" if i == 0 else "right")
    y = table_top - 19
    for cells, row_height in drawn:
        for i, cell in enumerate(cells):
            baseline = y - ((row_height - len(cell) * (size + 2)) / 2) - size
            for line in cell:
                label(x_positions[i] + 5 if i == 0 else x_positions[i + 1] - 5, baseline, line, size, align="left" if i == 0 else "right")
                baseline -= size + 2
        y -= row_height
        rule(y)
    summary_top = min(summary_top, 425) if count <= 4 else summary_top
    summary_left = right - available * 0.59
    lines_out = [
        ("Total brut", t["baseAmount"]),
        ("Courtage", t["fees"]),
        ("Sous-total produits", t["brut"]),
        ("Port / emballage / assurance", t["shipping"]),
        ("Total à verser", t["total"]),
    ]
    if with_margin:
        lines_out.insert(3, ("Marge d’erreur 3 %", t["provision"]))
    if t["vat"]:
        lines_out.insert(3, ("TVA 20 % (lingots argent)", t["vat"]))
    grand = len(lines_out) - 1
    for i, (title, value) in enumerate(lines_out):
        y = summary_top - i * summary_step
        if i == grand:
            page.setFillColor(dark)
            page.rect(summary_left, y - 6, right - summary_left, summary_step - 1, fill=1, stroke=0)
        color = white if i == grand else black
        label(summary_left + 5, y, title, 11 if i == grand else 9, color=color)
        label(right - 5, y, euro(value), 11 if i == grand else 9, color=color, align="right")
        if i != grand:
            page.setStrokeColor(HexColor("#d5d5d5"))
            page.line(summary_left, y - 5, right, y - 5)
    rule(footer_top, color=gold)
    paragraph = (
        "Le montant est estimatif. Le cours définitif est celui du lendemain de la réception des fonds. "
        + ("La marge d’erreur de 3 % couvre une hausse éventuelle du cours. " if with_margin else "")
        + "La différence entre la somme versée et la somme facturée sera restituée par chèque."
    )
    bottom = block(left, footer_top - 12, paragraph, available, 8)
    label(left, bottom - 27, "COORDONNÉES BANCAIRES", 9, "GoldBold", gold)
    bank = block(left, bottom - 39, a["company"] + "\nIBAN : " + a["iban"] + "\nBIC : " + a["bic"], available, 8.5)
    rule(bank - 5, color=gold)
    label(left + 4, bank - 20, "Date retenue pour la facturation :", 8.5, "GoldBold")
    label(left + available * 0.62, bank - 20, "Signature du client :", 8.5, "GoldBold")
    label(left + 4, bank - 51, "______ / ______ / ____________", 13)
    if bank - 54 < left:
        raise ValueError("Les coordonnées bancaires sont trop longues pour les marges de cette page.")
    page.showPage()
    page.save()
    return output.getvalue()
