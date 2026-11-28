"""Bordereau de précommande saisi sur le téléphone (onglet Achat/Vente → « Bordereau de
précommande ») : le même bordereau qu’Orbis, fabriqué par precommande_pdf.py (copie tel quel du
module d’Orbis, prévenu par la session Orbis à chaque changement).

- Produits proposés : cotations CPoR (pièces et lingots d’or) et argent, avec leur cours du jour
  par unité ; la désignation et le cours restent modifiables sur le téléphone.
- Mentions des agences : agences-proposition.json (public) ; IBAN et BIC : réglages de Render
  IBAN_<VILLE> et BIC_<VILLE> (IBAN_NANCY, BIC_NANCY…), jamais dans le dépôt public.
Rien n’est gardé ici : le PDF est fabriqué, rendu au téléphone, puis oublié.
"""

import os
import unicodedata

import proposition

LIMIT = 200   # caractères au plus pour chaque champ saisi sur le téléphone


def _env_key(city):
    plain = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode()
    return "".join(c for c in plain.upper() if c.isalnum())


def agency(city):
    """Mentions de l’agence et coordonnées bancaires ; LookupError si l’une manque."""
    known = proposition.agencies()
    if city not in known:
        raise LookupError("Mentions de l’agence « " + city[:30] + " » pas encore fournies par Orbis.")
    key = _env_key(city)
    iban = os.environ.get("IBAN_" + key, "").strip()
    bic = os.environ.get("BIC_" + key, "").strip()
    if not iban or not bic:
        raise LookupError("IBAN et BIC de l’agence de " + city + " pas encore réglés sur Render (IBAN_" + key + ", BIC_" + key + ").")
    return dict(known[city], iban=iban, bic=bic)


def products(silver_loader=None):
    """Produits proposés à la saisie : [{name, metal, reference}] (cours € par unité)."""
    out = []
    try:
        import cpor

        for p in cpor.live()["products"]:
            if p.get("price") and not p.get("suspended"):
                out.append(dict(name=p["name"], metal="Or", reference=str(p["price"])))
    except Exception:
        pass
    if silver_loader:
        try:
            for p in silver_loader()["products"]:
                if p.get("price") and p.get("status") == "available":
                    out.append(dict(name=p["name"], metal="Argent", reference=str(p["price"])))
        except Exception:
            pass
    return {"products": out}


def _lines(body):
    lines = body.get("lines") if isinstance(body, dict) else None
    if not isinstance(lines, list) or not lines or len(lines) > 60:
        raise ValueError("Ajoute au moins une ligne au bordereau.")
    return [{k: str(l.get(k) or "").strip()[:300 if k == "name" else 40] for k in ("name", "qty", "reference", "fc", "metal")}
            for l in lines if isinstance(l, dict)]


def make(body, now=None):
    """Octets du PDF ; ValueError si la demande est incomplète, LookupError si l’agence manque."""
    import precommande_pdf

    if not isinstance(body, dict):
        raise ValueError("Demande illisible.")
    lines = _lines(body)
    city = str(body.get("agence") or "").strip()
    given = body.get("client") if isinstance(body.get("client"), dict) else {}
    client = {k: str(given.get(k) or "").strip()[:LIMIT] for k in ("name", "phone", "email")}
    contact = str(body.get("contact") or "").strip()[:LIMIT]
    return precommande_pdf.make(lines, client, agency(city), contact, now=now or proposition.paris_now(),
                                margin=body.get("margin") is not False, shipping=body.get("shipping") is True)
