"""Bordereau de précommande saisi sur le téléphone (PDF A4) : proposition_pdf.py (dessin
commun avec Orbis, proposition_pdf.bordereau), ses polices et ReportLab, rien d'autre.

Copie fidèle, pour Orbismini (« Envoyer au client » de l'application iPhone, demande de
Sylvian du 28/11/2026), du bordereau d'Orbis (pdf_document.make_pdf) et de son calcul
(precommande.Precommande.calculate), sans ce que le téléphone ne saisit pas : grille des FC,
fiche client, plan de règlement (toujours « Virement bancaire »), sachets et tubes. Orbis ne
s'en sert pas lui-même. À chaque changement de make_pdf ou de calculate, reporter ici, puis
prévenir la session Orbismini pour qu'elle recopie ce fichier tel quel (avec
proposition_pdf.py et le dossier « polices »).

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
  coordonnées bancaires imprimées en bas (le client verse les fonds par virement) ; city
  (« Fait à Nancy, le … ») et review (lien de la page Google pour noter l'agence, imprimé en
  code QR) sont facultatifs ;
- contact : prénom du collaborateur (« Votre contact ») ;
- margin : marge d'erreur de 3 % du total brut (cochée par défaut dans Orbis) ;
- shipping : port, emballage et assurance, 30 € (décoché par défaut dans Orbis) ;
- logo : chemin du logo (logo-impression.jpg à côté de ce fichier par défaut).
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from proposition_pdf import bordereau, euro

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
    payments = ["Virement bancaire : " + euro(t["total"])]
    return bordereau(
        a,
        str(contact or ""),
        client,
        [dict(name=r["name"], qty=str(int(r["qty"])), reference=r["reference"], fc=r["fc"], unit=r["unit"], total=r["total"]) for r in rows],
        t,
        payments,
        now or datetime.now(),
        margin=with_margin,
        logo=logo,
    )
