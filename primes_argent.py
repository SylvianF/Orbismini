"""Prix des pièces et lingots d'argent calculés : cours Kitco Bid (€/kg) × poids fin × (1 + prime).

gold.fr refuse la lecture automatique depuis fin décembre 2026 (403, vérification Cloudflare) ;
on ne contourne pas cette protection. Orbis envoie les primes de gold.fr (/api/orbis/primes,
clé X-Alert-Key) ; elles sont gardées sur GitHub (branche « alertes », fichier primes.json),
car Render efface ses fichiers à chaque redémarrage. Tant que rien n'est arrivé d'Orbis, les
primes relevées sur gold.fr le 29/12/2026 servent.

Contrôlé sur les prix gold.fr des 09, 28 et 29/12/2026 : écart sous 0,15 %.
"""

import json
import threading
from datetime import datetime, timezone

import orbiscan_pc

BRANCH = "alertes"
FILE = "primes.json"
METALS = ("argent", "platine")
PRIME_MIN, PRIME_MAX = -20.0, 200.0
MAX_PRODUCTS = 60

# Clé d'Orbis, nom affiché ici (SILVER_LABELS du serveur), poids fin (g), prime gold.fr du 29/12.
DEFAULTS = [
    ("lingot", "Lingot Argent 1Kg", 999.0, 22.0),
    ("maple", "Maple Leaf 1 Oz", 31.103, 20.6),
    ("vienna", "Vienna Philharmonic 1 Oz", 31.103, 20.7),
    ("kangourou", "Kangourou 1 Oz", 31.103, 19.0),
    ("britannia", "Britannia 1 Oz", 31.103, 20.2),
    ("eagle", "American Eagle 1 Oz", 31.103, 26.0),
    ("krugerrand", "Krugerrand Argent 1 Oz", 31.103, 20.7),
    ("panda", "China Panda 30g 2025-26", 29.97, 43.0),
    ("kookaburra", "Kookaburra 1 Oz", 31.103, 43.0),
    ("koala", "Koala 1 Oz", 31.103, 43.0),
    ("kookaburra_kg", "Kookaburra 1Kg (2008-2018)", 999.0, 35.0),
    ("koala_kg", "Koala Argent 1Kg 2025-2026", 999.0, 35.0),
    ("turin20", "20 Francs Turin en Argent", 13.6, 12.0),
    ("hercule50", "50 Francs Hercule", 27.0, 11.0),
    ("semeuse5", "5 Francs Semeuse en Argent", 10.02, 10.0),
    ("hercule10", "10 Francs Hercule", 22.5, 11.0),
    ("turin10", "10 Francs Turin", 6.8, 12.0),
    ("ecu5", "5 Francs Hercule en Argent (Ecu)", 22.5, 20.0),
    ("franc100", "100 Francs en Argent", 13.5, 10.0),
]
DEFAULTS_AT = "2026-12-29T17:40:21+00:00"
NOTE = "Prix calculés : cours du métal × prime gold.fr"


def _moment(value):
    """Date ISO avec fuseau → datetime UTC ; ValueError sinon."""
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("« at » attendu (date ISO).")
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("« at » illisible (date ISO attendue).") from None
    if at.tzinfo is None:
        raise ValueError("« at » sans fuseau horaire.")
    return at.astimezone(timezone.utc)


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(what + " : nombre attendu.")
    value = float(value)
    if not low <= value <= high:
        raise ValueError(what + " hors limites.")
    return value


def clean_metal(block, metal):
    """Bloc d'un métal envoyé par Orbis, vérifié : {"at", "produits": [{cle, nom, fin, prime}]}."""
    if not isinstance(block, dict):
        raise ValueError(metal + " : objet attendu.")
    at = _moment(block.get("at"))
    items = block.get("produits")
    if not isinstance(items, list) or not items or len(items) > MAX_PRODUCTS:
        raise ValueError(metal + " : liste de produits attendue.")
    products, seen = [], set()
    for p in items:
        if not isinstance(p, dict):
            raise ValueError(metal + " : produit illisible.")
        key = p.get("cle")
        if not isinstance(key, str) or not key.strip() or len(key) > 40:
            raise ValueError(metal + " : « cle » attendue.")
        key = key.strip()
        if key in seen:
            raise ValueError(metal + " : « " + key + " » en double.")
        seen.add(key)
        name = p.get("nom")
        products.append({
            "cle": key,
            "nom": name.strip()[:80] if isinstance(name, str) else key,
            "fin": _number(p.get("fin"), 0.001, 100000, key + " : poids fin"),
            "prime": _number(p.get("prime"), PRIME_MIN, PRIME_MAX, key + " : prime"),
        })
    return {"at": at.isoformat(), "produits": products}


class Store:
    """Dernières primes reçues d'Orbis, gardées sur GitHub (en mémoire seulement sans jeton)."""

    def __init__(self, token=None):
        if token is None:
            import os
            token = os.environ.get("ORBISCAN_GITHUB_TOKEN", "").strip()
        self.token = token
        self.lock = threading.RLock()
        self.data = None
        self.sha = None

    def _load(self):
        if self.data is not None:
            return
        if not self.token:
            self.data = {}
            return
        status, data, sha = orbiscan_pc.read_file(self.token, BRANCH, FILE)
        if data is None:
            raise PermissionError("Primes illisibles pour l’instant, réessaie dans une minute (GitHub %s)" % status)
        self.data, self.sha = (data if isinstance(data, dict) else {}), sha

    def get(self):
        """Dernier objet reçu d'Orbis, ou {} si rien."""
        with self.lock:
            self._load()
            return json.loads(json.dumps(self.data))

    def peek(self):
        """Comme get(), mais {} si GitHub ne répond pas (le calcul des prix ne doit pas en dépendre)."""
        try:
            return self.get()
        except PermissionError:
            return {}

    def put(self, body):
        """Primes envoyées par Orbis. Un métal n'est pris que si son « at » est au moins aussi
        récent que celui déjà gardé. Rend la liste des métaux pris."""
        if not isinstance(body, dict) or body.get("format") != 1:
            raise ValueError("« format »: 1 attendu.")
        fresh = {m: clean_metal(body[m], m) for m in METALS if m in body}
        if not fresh:
            raise ValueError("Aucun métal (argent, platine).")
        with self.lock:
            self._load()
            data = json.loads(json.dumps(self.data))
            taken = []
            for metal, block in fresh.items():
                old = data.get(metal)
                if old and _moment(old["at"]) > _moment(block["at"]):
                    continue
                data[metal] = block
                taken.append(metal)
            if not taken:
                return taken
            data["format"] = 1
            if self.token:
                text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False)
                status, sha = orbiscan_pc.write_file(self.token, BRANCH, FILE, self.sha, text,
                                                     "Primes gold.fr reçues d’Orbis : " + ", ".join(taken))
                if sha is None:
                    self.data = None          # relire au prochain passage
                    raise PermissionError("Primes non enregistrées, réessaie dans une minute (GitHub %s)" % status)
                self.sha = sha
            self.data = data
            return taken


STORE = Store()


def compute(quote, received=None):
    """Prix de l'argent depuis le cours Kitco (dict de kitco.fetch_quote("AG")) et les primes
    reçues d'Orbis (Store.get()), rapprochées par « cle » ; primes du 29/12 à défaut."""
    bid = quote.get("price") if isinstance(quote, dict) else None
    if not isinstance(bid, (int, float)) or bid <= 0:
        raise ValueError("Cours de l’argent indisponible")
    block = (received or {}).get("argent") or {}
    theirs = {p["cle"]: p for p in block.get("produits") or []}
    products = []
    for key, label, fin, prime in DEFAULTS:
        p = theirs.get(key)
        if p:
            fin, prime = p["fin"], p["prime"]
        price = round(bid * fin / 1000 * (1 + prime / 100) + 1e-9, 2)
        products.append({"name": label, "price": price, "status": "available"})
    now = datetime.now(timezone.utc).isoformat()
    return {
        "products": products,
        "updatedAt": now,
        "source": "Kitco (cours de l’argent) × primes gold.fr",
        "computed": True,
        "note": NOTE,
        "silverBid": bid,
        "quotedAt": quote.get("quotedAt"),
        "primesAt": block.get("at") or DEFAULTS_AT,
        "primesFrom": "Orbis" if theirs else "gold.fr du 29/12/2026",
    }
