"""Proposition de rachat et mise en page du bordereau de précommande (PDF A4) ; seules
dépendances : ReportLab et le dossier « polices » à côté de ce fichier.

Fabriqués à l'identique par Orbis (pdf_document : make_purchase_pdf, make_pdf) et par
Orbismini, qui en garde une copie (« Envoyer au client » de l'application iPhone, demandes
de Sylvian des 26 et 28/11/2026). À chaque changement de ce fichier ou des polices, prévenir
la session Orbismini pour qu'elle recopie le fichier et le dossier « polices » tels quels.

make(rows, client, agency, contact, now=None, internal=False, logo=None) -> octets du PDF
- rows : lignes de l'estimation (window.GoldEstimate.snapshot() d'estimation.js : name,
  quantity, count, mode, titre, reference, resole, productId, lingot, percent, result {gross,
  tax, net, taxLabel, taxRate, taxBase}) ;
- client : {name, address, postalCode, city, phone, email} (seul le nom est obligatoire) ;
- agency : {company, address, phone, email, review}, mentions de l'agence ; review
  (facultatif) : lien de sa page Google pour la noter, imprimé en code QR ;
- contact : prénom du collaborateur (« Votre contact ») ;
- internal : True ajoute les lignes de commission (impression interne d'Orbis, jamais pour
  le client) ;
- logo : chemin du logo (logo-impression.jpg à côté de ce fichier par défaut).
bordereau(...) : voir sa description plus bas.
Polices : Cormorant Garamond et Source Sans 3 (licence libre OFL, usage commercial permis),
renommées Orbis-… (polices/LICENCE.txt) ; Bitstream Vera de ReportLab pour Feuille.
"""

import sys
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if (_HERE / "vendor" / "reportlab").is_dir():
    sys.path.insert(0, str(_HERE / "vendor"))  # Orbis : ReportLab livré avec le programme
import reportlab
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import registerFont, stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

_FONT_DIR = Path(reportlab.__file__).parent / "fonts"
registerFont(TTFont("GoldRegular", str(_FONT_DIR / "Vera.ttf")))
registerFont(TTFont("GoldBold", str(_FONT_DIR / "VeraBd.ttf")))
LOGO = _HERE / "logo-impression.jpg"


def euro(n):
    """1 234,50 € (arrondi au centime le plus proche, comme Orbis)."""
    n = Decimal(n).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return format(n, ",.2f").replace(",", " ").replace(".", ",") + " €"


def wrap(text, width, size, font="GoldRegular"):
    lines = []
    for paragraph in str(text or "").splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            if line and stringWidth(line + " " + word, font, size) > width:
                lines.append(line)
                line = ""
            for char in word:
                if stringWidth(line + char, font, size) > width:
                    lines.append(line)
                    line = ""
                line += char
            line += " "
        lines.append(line.strip())
    return lines


class Feuille:
    """Aides de dessin de l'attestation de provenance des fonds (attestation_fonds.py) :
    texte et paragraphe, en police Vera."""

    def __init__(self, page, size=9, leading=1.22, logo=None):
        self.page, self.size, self.leading = page, size, leading
        self.logo = logo or LOGO
        self.width, self.height = A4
        self.left = 20 * mm
        self.right = self.width - self.left

    def label(self, x, y, text, size=None, font="GoldRegular", color=black, align="left"):
        page = self.page
        page.setFont(font, size or self.size)
        page.setFillColor(color)
        {"left": page.drawString, "right": page.drawRightString, "center": page.drawCentredString}[align](x, y, str(text))

    def block(self, x, y, text, w, size=None, font="GoldRegular", color=black, leading=None):
        size = size or self.size
        for line in wrap(text, w, size, font):
            self.label(x, y, line, size, font, color)
            y -= leading or size * self.leading
        return y


# ---------------------------------------------------------------------------------------
# Mise en page des documents remis au client : bordereau de précommande et proposition de
# rachat (maquettes validées par Sylvian le 04/12/2026). Polices libres (OFL) du dossier
# « polices » : à recopier avec ce fichier dans Orbismini.
# ---------------------------------------------------------------------------------------
TITRE, TEXTE, MOYEN, GRAS = "Orbis-Titre", "Orbis-Texte", "Orbis-Texte-Moyen", "Orbis-Texte-Gras"
for _name in (TITRE, TEXTE, MOYEN, GRAS):
    registerFont(TTFont(_name, str(_HERE / "polices" / (_name + ".ttf"))))
OR = HexColor("#9c7a35")
PALE = HexColor("#f7f2e7")
FILET = HexColor("#e4dccb")
ENCRE = HexColor("#22211d")
GRIS = HexColor("#6f6c64")
ETOILE = HexColor("#fbbc04")  # jaune des étoiles de Google
# Page Google de l'agence où le client donne sa note (code QR du pied de page).
AVIS_GOOGLE = "https://search.google.com/local/writereview?placeid="
# Du plus aéré au plus serré : le premier qui tient sur la page est gardé.
DENSITES = [
    dict(name=10, detail=8, lead=12, dlead=10, pad=14, low=30, inline=False),
    dict(name=9.5, detail=7.8, lead=11, dlead=9.5, pad=9, low=22, inline=True),
    dict(name=9, detail=7.4, lead=10.5, dlead=9, pad=6, low=17, inline=True),
]


def nombre(n):
    """1 234,50 (sans le symbole €)."""
    return euro(n)[:-2]


def pourcent(n):
    return format(Decimal(n), ".2f").replace(".", ",") + " %"


def moins(text):
    """Signe moins typographique (−) à l'affichage."""
    return "−" + text[1:] if text.startswith("-") else text


class Mise:
    """Aides de dessin des documents remis au client : texte, petites capitales, filets,
    cartes pâles, tableau, totaux, pied de page avec le code QR des avis Google."""

    def __init__(self, page, logo=None):
        self.c = page
        self.logo = logo or LOGO
        self.width, self.height = A4
        self.left = 18 * mm
        self.right = self.width - self.left
        self.avail = self.right - self.left
        self.base = 14 * mm
        self.floor = self.base + 34  # rien plus bas : le pied de page

    def text(self, x, y, s, size=9, font=TEXTE, color=ENCRE, align="left", spacing=0):
        s, c = str(s), self.c
        c.setFillColor(color)
        if spacing:
            w = stringWidth(s, font, size) + spacing * max(len(s) - 1, 0)
            x = x - w if align == "right" else x - w / 2 if align == "center" else x
            t = c.beginText()
            t.setFont(font, size)
            t.setCharSpace(spacing)
            t.setTextOrigin(x, y)
            t.textOut(s)
            t.setCharSpace(0)
            c.drawText(t)
            return
        c.setFont(font, size)
        {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, y, s)

    def caps(self, x, y, s, size=7.2, color=OR, align="left"):
        """Petites capitales espacées : titres de rubrique."""
        self.text(x, y, str(s).upper(), size, GRAS, color, align, spacing=0.9)

    def hline(self, y, x0=None, x1=None, color=FILET, width=0.6):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(self.left if x0 is None else x0, y, self.right if x1 is None else x1, y)

    def box(self, x, y, w, h, fill=PALE, radius=3):
        self.c.setFillColor(fill)
        self.c.roundRect(x, y, w, h, radius, fill=1, stroke=0)

    def check(self, x, y, checked, size=7):
        """Case à cocher, coin bas gauche en (x, y) ; cochée : une croix."""
        c = self.c
        c.setStrokeColor(ENCRE)
        c.setLineWidth(0.7)
        c.rect(x, y, size, size, fill=0, stroke=1)
        if checked:
            c.setLineWidth(1)
            c.line(x + 1.5, y + 1.5, x + size - 1.5, y + size - 1.5)
            c.line(x + 1.5, y + size - 1.5, x + size - 1.5, y + 1.5)

    def header(self, agency, contact, title, subtitle="Ne constitue pas une facture"):
        """Logo, agence à droite, filet doré, titre et « Votre contact » ; renvoie le y suivant."""
        top = self.height - 16 * mm
        logo_w = 92 * mm
        self.c.drawImage(str(self.logo), self.left, top - logo_w * 60 / 656, width=logo_w, height=logo_w * 60 / 656)
        room = self.avail - logo_w - 14
        reach = "  ·  ".join(str(v) for v in [agency.get("phone"), agency.get("email")] if v)
        y = top - 1
        for i, value in enumerate([agency.get("company"), agency.get("address"), reach]):
            font = MOYEN if i == 0 else TEXTE
            for line in wrap(value, room, 8.2, font) if value else []:
                self.text(self.right, y, line, 8.2, font, ENCRE if i == 0 else GRIS, "right")
                y -= 10.5
        rule = min(top - 32, y + 2)
        self.hline(rule, color=OR, width=0.9)
        ty = rule - 34
        self.text(self.left, ty, title, 25, TITRE)
        self.caps(self.left + 1, ty - 15, subtitle, 7, GRIS)
        if contact:
            self.caps(self.right, ty + 4, "Votre contact", 7, GRIS, "right")
            self.text(self.right, ty - 9, contact, 10.5, MOYEN, ENCRE, "right")
        return ty - 34

    def cards(self, y, client, side_title, side):
        """Carte du client à gauche ; à droite, « side_title » et ses lignes : (libellé,
        valeur), None pour un filet, (libellé, "date" ou "ligne") pour une case à remplir à
        la main. Renvoie le y suivant."""
        gap = 8
        w = (self.avail - gap) / 2
        inner = w - 24
        names = wrap(client.get("name", ""), inner, 11.5, GRAS)
        place = " ".join(str(v) for v in [client.get("postalCode"), client.get("city")] if v)
        reach = "  ·  ".join(str(v) for v in [client.get("phone"), client.get("email")] if v)
        lines = []
        for value in [client.get("address"), place]:
            lines += wrap(value, inner, 8.8, TEXTE) if value else []
        if reach and stringWidth(reach, TEXTE, 8.8) <= inner:
            lines.append(reach)
        else:
            for value in [client.get("phone"), client.get("email")]:
                lines += wrap(value, inner, 8.8, TEXTE) if value else []
        client_h = 30 + 13 * (len(names) - 1) + (13 + 11 * (len(lines) - 1) if lines else 0) + 10
        steps, yy = [], -30
        for item in side:
            steps.append(yy)
            yy -= 9 if item is None else 18 if item[1] in ("date", "ligne") else 12.5
        side_h = -min((s for s, item in zip(steps, side) if item is not None), default=-30) + 10
        h = max(72, client_h, side_h)
        self.box(self.left, y - h, w, h)
        self.c.setFillColor(OR)
        self.c.rect(self.left, y - h, 2.2, h, fill=1, stroke=0)
        self.caps(self.left + 12, y - 15, "Client")
        yy = y - 30
        for line in names:
            self.text(self.left + 12, yy, line, 11.5, GRAS)
            yy -= 13
        for line in lines:
            self.text(self.left + 12, yy, line, 8.8)
            yy -= 11
        x = self.left + w + gap
        self.box(x, y - h, w, h)
        self.caps(x + 12, y - 15, side_title)
        for step, item in zip(steps, side):
            sy = y + step
            if item is None:
                self.hline(sy + 5, x + 12, x + w - 12)
                continue
            label, value = item
            self.text(x + 12, sy, label, 8.8, TEXTE, GRIS)
            if value == "date":
                self.text(x + w - 12, sy, "___ / ___ / ______", 9.5, TEXTE, GRIS, "right")
            elif value == "ligne":
                self.c.setStrokeColor(GRIS)
                self.c.setLineWidth(0.6)
                self.c.line(x + w - 12 - 78, sy - 1, x + w - 12, sy - 1)
            else:
                self.text(x + w - 12, sy, value, 8.8, MOYEN, ENCRE, "right")
        return y - h - 22

    def table(self, y, columns, heads, rows, density=0, grow=0, centered=()):
        """columns : largeurs relatives ; rows : [{cells, detail, small}] ; une cellule peut
        être une liste (valeur, puis détail gris dessous). Valeurs sur la ligne du nom du
        produit (les FC sont relus ainsi : legacy_pdfs.fees_in_text). grow : hauteur ajoutée
        à chaque ligne (place libre de la page) ; centered : numéros des colonnes centrées
        (les autres, sauf la première, à droite). Renvoie le bas."""
        d = DENSITES[density]
        xs = [self.left]
        for part in columns:
            xs.append(xs[-1] + self.avail * part)

        def place(i):
            if i in centered:
                return (xs[i] + xs[i + 1]) / 2, "center"
            return xs[i + 1] - 2, "right"

        for i, head in enumerate(heads):
            if i == 0:
                self.caps(xs[0] + 2, y, head, 7, GRIS)
            else:
                self.caps(*place(i)[:1], y, head, 7, GRIS, place(i)[1])
        y -= 7
        self.hline(y, color=OR, width=0.8)
        room = xs[1] - xs[0] - 8
        for row in rows:
            cells, detail, small = row["cells"], row.get("detail") or "", row.get("small")
            size = d["name"] - (1 if small else 0)
            font = TEXTE if small else MOYEN
            names = wrap(cells[0], room, size, font)
            inline = (
                detail
                and d["inline"]
                and len(names) == 1
                and stringWidth(names[0], font, size) + 6 + stringWidth(detail, TEXTE, d["detail"]) <= room
            )
            details = wrap(detail, room, d["detail"], TEXTE) if detail and not inline else []
            under = max([len(v) - 1 for v in cells[1:] if isinstance(v, list)] + [len(details)])
            block = len(names) * d["lead"] + under * d["dlead"]
            h = max(d["low"] - (8 if small else 0), block + d["pad"]) + (0 if small else grow)
            first = y - (h - block) / 2 - d["lead"] * 0.75
            yy = first
            for line in names:
                self.text(xs[0] + 2, yy, line, size, font, GRIS if small else ENCRE)
                yy -= d["lead"]
            if inline:
                self.text(xs[0] + 8 + stringWidth(names[0], font, size), first, detail, d["detail"], TEXTE, GRIS)
            for line in details:
                self.text(xs[0] + 2, yy + 1, line, d["detail"], TEXTE, GRIS)
                yy -= d["dlead"]
            for i, value in enumerate(cells[1:], start=1):
                last = i == len(cells) - 1
                for k, part in enumerate(value if isinstance(value, list) else [value]):
                    if not part:
                        continue
                    x, align = place(i)
                    if k == 0:
                        bold = last and not small
                        self.text(x, first, part, size, GRAS if bold else TEXTE, GRIS if small else ENCRE, align)
                    else:
                        line_y = first - d["lead"] - (k - 1) * d["dlead"] + 1
                        self.text(x, line_y, part, d["detail"], TEXTE, GRIS, align)
            y -= h
            self.hline(y)
        return y

    def totals(self, x0, y, lines, grand, extra=()):
        """lines : (libellé, montant, style) ; style « strong » (suivi d'une « note » grise
        sans montant) ; grand : (libellé, montant) dans le bandeau doré ; extra : lignes
        sous le bandeau. Renvoie le bas."""
        for label, value, style in lines:
            if style == "note":
                self.text(x0 + 2, y + 2, label, 7.8, TEXTE, GRIS)
                y -= 6
                self.hline(y, x0, self.right)
                y -= 11
                continue
            strong = style == "strong"
            self.text(x0 + 2, y, label, 9.6 if strong else 9.2, GRAS if strong else TEXTE, ENCRE if strong else GRIS)
            self.text(self.right - 2, y, value, 9.6 if strong else 9.2, GRAS if strong else MOYEN, ENCRE, "right")
            if strong:
                y -= 12
                continue
            y -= 6
            self.hline(y, x0, self.right)
            y -= 11
        y -= 4
        self.c.setFillColor(OR)
        self.c.roundRect(x0, y - 22, self.right - x0, 34, 3, fill=1, stroke=0)
        self.text(x0 + 12, y - 9, grand[0], 12.5, TITRE, white)
        self.text(self.right - 12, y - 9, grand[1], 15, GRAS, white, "right")
        y -= 34
        for label, value in extra:
            y -= 4
            self.text(x0 + 2, y, label, 9, MOYEN, ENCRE)
            self.text(self.right - 2, y, value, 9, GRAS, ENCRE, "right")
            y -= 13
        return y

    def qr(self, value, x, y, size=44):
        """Code QR de `value`, coin bas gauche en (x, y)."""
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing

        q = QrCodeWidget(value, barLevel="M")
        q.barFillColor = ENCRE
        b = q.getBounds()
        d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
        d.add(q)
        renderPDF.draw(d, self.c, x, y)

    def footer(self, review=None, suivi=None):
        """Filet doré, code QR vers la page Google où le client note l'agence (s'il est
        connu), numéro de page. suivi : {numero, code, lien, adresse} : à gauche, code QR de
        la page où le client suit sa commande, avec le n° et le code à taper sans lui."""
        base = self.base
        self.hline(base + 30, color=OR, width=0.7)
        x = self.right
        if suivi and suivi.get("lien"):
            size = 44
            self.qr(suivi["lien"], self.left - 3, base - 18, size)
            tx = self.left + size + 4
            self.caps(tx, base + 17, "Suivez votre commande", 7.2)
            # Le numéro seul, sans « N° » (il commence déjà par une lettre : Sylvian, 09/12/2026).
            self.text(tx, base + 4, suivi["numero"] + "   ·   code " + suivi["code"], 9.5, GRAS)
            self.text(tx, base - 7, "Flashez ce code ou rendez-vous sur " + suivi["adresse"], 7, TEXTE, GRIS)
        if review:
            size = 44
            self.qr(review, self.right - size + 3, base - 18, size)
            x = self.right - size - 4
            # Cinq étoiles jaunes, comme sur Google : on comprend d'un coup d'œil à quoi sert
            # le code (Sylvian, 04/12/2026).
            self.stars(x, base + 18)
            self.text(x, base + 4, "Votre avis compte", 7.8, MOYEN, ENCRE, "right")
            self.text(x, base - 5, "flashez ce code", 7, TEXTE, GRIS, "right")
        self.text(x, base - 15, "Page 1 / 1", 6.8, TEXTE, GRIS, "right")

    def stars(self, right, y, radius=4.4, gap=9.8, color=ETOILE):
        """Cinq étoiles pleines, la dernière finissant à `right` ; y : leur centre."""
        import math

        self.c.setFillColor(color)
        for i in range(5):
            cx = right - radius - i * gap
            path = self.c.beginPath()
            for k in range(10):
                r = radius if k % 2 == 0 else radius * 0.45
                angle = math.pi / 2 + k * math.pi / 5
                point = (cx + r * math.cos(angle), y + r * math.sin(angle))
                path.moveTo(*point) if k == 0 else path.lineTo(*point)
            path.close()
            self.c.drawPath(path, fill=1, stroke=0)


def _une_page(draw, title, author="Orbis"):
    """PDF d'une page, dessiné à la densité la plus aérée qui tient (draw(page, densité,
    place) rend le point le plus bas atteint ; place : hauteur libre au bas de la page, que
    le dessin final répartit) ; None si rien ne tient."""
    floor = Mise(None).floor
    for density in range(len(DENSITES)):
        low = draw(Canvas(BytesIO(), pagesize=A4), density, 0)
        if low >= floor:
            output = BytesIO()
            page = Canvas(output, pagesize=A4, pageCompression=1)
            page.setTitle(title)
            page.setAuthor(author)
            draw(page, density, max(0, low - floor - 12))
            page.showPage()
            page.save()
            return output.getvalue()
    return None


def _portable_lisible(tel):
    """« 06 12 34 56 78 » d'après le numéro tapé (0612345678, +33 6…, 33612345678)."""
    d = "".join(ch for ch in str(tel or "") if ch.isdigit())
    d = d[4:] if d.startswith("0033") else d[2:] if d.startswith("33") and len(d) == 11 else d
    d = d if d.startswith("0") else "0" + d
    return " ".join(d[i:i + 2] for i in range(0, 10, 2)) if len(d) == 10 else str(tel or "").strip()


def bordereau(agency, contact, client, rows, amounts, payments, now, seals=None, margin=True, logo=None, suivi=None, sms=None, mention=None):
    """Octets du PDF « Bordereau de précommande », commun à Orbis (pdf_document.make_pdf) et
    au téléphone (precommande_pdf.make) ; ValueError s'il ne tient pas sur une page.

    - agency : {company, address, phone, email, iban, bic, city, review} (city : « Fait à … » ;
      review : lien des avis Google, code QR ; tous deux facultatifs) ;
    - client : {name, address, postalCode, city, phone, email} ;
    - rows : [{name, qty, reference, fc, unit, total}] ; montants en Decimal, qty en texte ;
    - amounts : {baseAmount, brut, fees, vat, provision, seals, shipping, total} (Decimal),
      tvaMarge : TVA sur la marge des pièces d'argent françaises (tva_marge.py), ligne
            imprimée si elle n'est pas nulle, et
      sms : suivi par SMS facturé (complet, du 11 au 20/12/2026 ; offert ensuite), ligne imprimée
            s'il a un prix ;
    - payments : lignes « Chèque N° 1234567 : 1 234,56 € », « Espèces : 700,00 € »… : relues
      dans le PDF (tracking.payments_from_text, reglements_bons, reprise) ; garder ce format
      et le titre « RÈGLEMENTS » ;
    - seals : {count, paid, amount, composition} (sachets préparés, facturés) ; None sur le
      téléphone, qui n'en saisit pas ;
    - margin : marge d'erreur de 3 % cochée ;
    - suivi : suivi de la commande par le client (Orbis, suivi_client.imprime) : {numero},
      imprimé sous le titre, et, une fois la page de suivi en ligne, code, lien et adresse,
      imprimés en bas à gauche avec un code QR ; None sur le téléphone ;
    - sms : réponse du client à « Ajouter au suivi par SMS ? » (True / False), imprimée cochée
      sous les conditions, à côté de sa signature ; None (téléphone, prise d'informations) :
      rien d'imprimé ;
    - mention : phrase ajoutée aux conditions (TVA sur la marge des pièces d'argent
      françaises, tva_marge.MENTION) ; None : rien.
    """
    a = amounts
    sealed = bool(seals and seals.get("count"))
    side = []
    if sealed:
        side += [("Sachets préparés", str(seals["count"])), ("Facturés", str(seals["paid"]) + " · " + euro(seals["amount"])), None]
    side += [("Date retenue pour la facturation", "date"), ("N° ODA envoyé", "ligne")]
    table_rows = [
        dict(cells=[r["name"], str(r["qty"]), nombre(r["reference"]), pourcent(r["fc"]), nombre(r["unit"]), euro(r["total"])])
        for r in rows
    ]
    lines = [
        ("Total des produits", euro(a["brut"]), "strong"),
        ("dont cours " + euro(a["baseAmount"]) + " et courtage " + euro(a["fees"]), None, "note"),
    ]
    if a["vat"]:
        lines.append(("TVA 20 % (lingots argent)", "+ " + euro(a["vat"]), ""))
    if a.get("tvaMarge"):
        lines.append(("TVA sur la marge (pièces argent)", "+ " + euro(a["tvaMarge"]), ""))
    if margin:
        lines.append(("Marge d’erreur 3 %", "+ " + euro(a["provision"]), ""))
    if seals is not None:  # Orbis : sachets scellés (pas sur le téléphone)
        lines.append(("Frais de scellés", "+ " + euro(a.get("seals") or 0), ""))
    lines.append(("Port, emballage, assurance", "+ " + euro(a["shipping"]), ""))
    if a.get("sms"):
        lines.append(("Suivi par SMS", "+ " + euro(a["sms"]), ""))
    conditions = (
        "Le montant est estimatif. Le cours définitif est celui du lendemain de la réception des fonds. "
        + ("La marge d’erreur de 3 % couvre une hausse éventuelle du cours. " if margin else "")
        + "La différence entre la somme versée et la somme facturée sera restituée par chèque."
        + (" " + mention if mention else "")
    )
    city = str(agency.get("city") or "").strip()
    made = ("Fait à " + city + ", le " if city else "Fait le ") + now.strftime("%d/%m/%Y à %H:%M")
    # Accord du client pour le suivi par SMS (sms_client.py), couvert par sa signature : la
    # preuve écrite de son consentement (demandée par Brevo, 09/12/2026).
    tel = _portable_lisible(client.get("phone")) if sms is True else ""
    consent = [] if sms is None else [
        (sms is True, "J’accepte de recevoir par SMS" + (", au " + tel + "," if tel else "")
         + " le suivi de ma commande et, le lendemain de sa remise, une demande d’avis sur l’agence."),
        (sms is False, "Je ne souhaite pas recevoir de SMS."),
    ]

    def draw(page, density, spare):
        # Place libre (1 à 5 lignes, le cas courant) : plus d'air entre les blocs, signature
        # plus grande ; le reste au-dessus des conditions, en bas. Les lignes de produits
        # restent serrées (choix de Sylvian, 04/12/2026).
        grow = 0
        air = min(spare * 0.12, 30)
        m = Mise(page, logo)
        subtitle = "Ne constitue pas une facture" + ("   ·   " + suivi["numero"] if suivi else "")
        y = m.header(agency, contact, "Bordereau de précommande", subtitle) - air
        y = m.cards(y, client, "Réservé à l’agence", side) - air
        # Colonne « Cours » centrée sur le milieu de la page : elle coupe le couloir vertical
        # que dessinaient les deux cartes, le tableau et les totaux (Sylvian, 04/12/2026).
        y = m.table(
            y,
            [0.36, 0.08, 0.12, 0.11, 0.15, 0.18],
            ["Produit", "Qté", "Cours", "Courtage", "Prix unit.", "Montant"],
            table_rows,
            density,
            grow,
            centered=(2,),
        )
        if sealed and str(seals.get("composition") or "").strip():
            y -= 13
            for line in wrap("Scellés : " + str(seals["composition"]), m.avail, 8, TEXTE):
                m.text(m.left, y, line, 8, TEXTE, GRIS)
                y -= 10
        y -= 26 + air
        top = y
        end = m.totals(m.left + m.avail * 0.52, y, lines, ("Total à verser", euro(a["total"])))
        # À gauche des totaux : règlements, puis coordonnées bancaires.
        w = m.avail * 0.46
        m.caps(m.left, top + 2, "Règlements")
        yy = top - 13
        for payment in payments:
            for part in wrap(payment, w, 9.5, MOYEN):
                m.text(m.left, yy, part, 9.5, MOYEN)
                yy -= 12.5
        box_top = yy - 9
        bank = wrap(agency.get("company", ""), w - 20, 8.8, TEXTE)
        box_h = 42 + 14 * (len(bank) + 1)
        m.box(m.left, box_top - box_h, w, box_h)
        m.caps(m.left + 10, box_top - 14, "Coordonnées bancaires")
        by = box_top - 29
        for line in bank:
            m.text(m.left + 10, by, line, 8.8)
            by -= 14
        for label, value in (("IBAN", agency.get("iban", "")), ("BIC", agency.get("bic", ""))):
            m.text(m.left + 10, by, label, 7.5, GRAS, GRIS)
            m.text(m.left + 36, by, value, 9.5, MOYEN)
            by -= 14
        # Conditions à gauche, signature du client à droite : en bas de la page quand il
        # reste de la place (peu de lignes), avec un cadre de signature plus grand.
        y = min(end, box_top - box_h) - 34
        half = (m.avail - 10) / 2
        cond = wrap(conditions, half - 6, 8.5, TEXTE)
        choices = [(checked, wrap(s, half - 18, 8.5, TEXTE)) for checked, s in consent]
        # Hauteur de la colonne de gauche sous le filet : le cadre de signature descend au moins
        # aussi bas.
        left = 12 + 11.5 * len(cond) + (18 + sum(11.5 * len(parts) + 2 for _c, parts in choices) if choices else 0)
        sign_h = max(76 + min(spare * 0.3, 64), left + 6)
        if spare > 0:
            y = m.floor + 12 + sign_h - 6
        m.hline(y + 14)
        sign_top = y + 2
        m.caps(m.left, y - 6, "Conditions", 7, GRIS)
        y -= 20
        for line in cond:
            m.text(m.left, y, line, 8.5)
            y -= 11.5
        if choices:
            y -= 4
            m.caps(m.left, y, "Suivi par SMS", 7, GRIS)
            y -= 14
            for checked, parts in choices:
                m.check(m.left, y - 1, checked)
                for line in parts:
                    m.text(m.left + 12, y, line, 8.5)
                    y -= 11.5
                y -= 2
        x = m.left + half + 10
        m.c.setStrokeColor(FILET)
        m.c.setLineWidth(0.8)
        m.c.roundRect(x, sign_top + 4 - sign_h, half, sign_h, 3, fill=0, stroke=1)
        m.caps(x + 10, sign_top - 10, "Bon pour accord · signature du client", 7, GRIS)
        m.text(x + 10, sign_top - 24, made, 8.8, MOYEN)
        m.footer(agency.get("review"), suivi)
        return min(sign_top + 4 - sign_h, y + 8)

    pdf = _une_page(draw, "Bordereau de précommande")
    if pdf is None:
        raise ValueError(
            "Le bordereau est trop volumineux pour rester lisible sur une page. Réduisez les descriptions ou répartissez les produits sur deux bordereaux."
        )
    return pdf


def make(rows, client, agency, contact, now=None, internal=False, logo=None):
    """Octets du PDF « Proposition de rachat » ; ValueError si une ligne est incohérente."""

    def amount(value):
        try:
            n = Decimal(str(value))
            if not n.is_finite() or abs(n) > Decimal("1e12"):
                raise ValueError()
            return n
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError("Montant de proposition invalide.")

    def percent_text(rate):
        return format(rate * 100, ".2f").replace(".", ",")

    internal = internal is True
    if not isinstance(rows, list) or not rows or len(rows) > 100:
        raise ValueError("Complétez les lignes de la proposition avant impression.")
    # Lingots (1 kg et plus, pas les lingotins ; choix de Sylvian, 22/11/2026) : 25 % du
    # net versé le jour même, le solde 10 jours plus tard ; le reste est réglé ce jour.
    def is_lingot(row):
        # « lingot » envoyé par l'écran (estimation.js) ; ligne sans lui : le lingot 1 kg.
        return row.get("lingot", row.get("productId") == "cpor") is True

    split_lingot = any(isinstance(row, dict) and is_lingot(row) for row in rows)
    lingot_net = Decimal(0)
    groups = {}
    totals = {key: Decimal(0) for key in ["gross", "tax", "net"]}
    prepared = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("result"), dict):
            raise ValueError("Une ligne est incomplète.")
        result = row["result"]
        values = {key: amount(result.get(key)) for key in totals}
        count = amount(row.get("count"))
        if (
            count <= 0
            or min(values.values()) < 0
            or abs(values["gross"] - values["tax"] - values["net"]) > Decimal(".001")
        ):
            raise ValueError("Les montants de la proposition sont incohérents.")
        title = str(row.get("name", "")).strip()
        mode = str(row.get("mode", ""))
        if mode == "Boursable":
            # « Cours de la pièce / du lingotin / du lingot » : pas de cours CPoR pour
            # toutes les pièces (5 F Semeuse…), le libellé suit l'objet.
            lowered = title.lower()
            label = (
                "Cours du lingotin"
                if "lingotin" in lowered
                else "Cours du lingot"
                if "lingot" in lowered or row.get("productId") == "cpor"
                else "Cours de la pièce"
            )
            quote = amount(row.get("reference") or 0)
            mode = (
                label + " : " + euro(quote)
                if quote > 0
                else label + " : indisponible"
            )
        resole = amount(row.get("resole") or 0)
        if resole < 0:
            raise ValueError("Ressemelage invalide.")
        details = " · ".join(
            str(value)
            for value in [
                row.get("titre", ""),
                mode,
                "Ressemelage du certificat : −" + euro(resole) if resole else "",
            ]
            if value
        )
        if not title or len(title + details) > 2000:
            raise ValueError("La désignation du produit est invalide.")
        tax_label = str(result.get("taxLabel", ""))
        rate = amount(result.get("taxRate"))
        base = amount(result.get("taxBase"))
        if len(tax_label) > 60 or not 0 <= rate <= 1 or base < 0:
            raise ValueError("Détail de taxe invalide.")
        key = (tax_label, rate)
        group = groups.setdefault(key, dict(base=Decimal(0), tax=Decimal(0)))
        group["base"] += base
        group["tax"] += values["tax"]
        for key in totals:
            totals[key] += values[key]
        if is_lingot(row):
            lingot_net += values["net"]
        before = values["gross"]
        unit = values["gross"] / count
        if internal:
            unit = amount(row.get("reference"))
            if unit <= 0:
                raise ValueError(
                    "Référence du produit manquante pour détailler la commission."
                )
            before = (unit * count).quantize(Decimal(".01"), rounding="ROUND_HALF_UP")
        prepared.append(
            dict(
                name=title,
                details=details,
                percent="",
                quantity=str(row.get("quantity", "")),
                unit=euro(unit),
                gross=euro(before),
                tax=tax_label
                + (" " + percent_text(rate) + " %" if rate else "")
                + "\n"
                + ("−" if values["tax"] else "")
                + euro(values["tax"]),
                net=euro(values["net"]),
            )
        )
        if internal:
            commission = before - values["gross"]
            percentage = (
                amount(row.get("percent"))
                if row.get("percent") is not None
                else commission / before * 100
            )
            prepared.append(
                dict(
                    name="Commission "
                    + format(percentage, ".2f").replace(".", ",")
                    + " %",
                    details="",
                    percent="",
                    quantity="",
                    unit=euro(-commission / count),
                    gross=euro(-commission),
                    tax="",
                    net="",
                    commission=True,
                )
            )
    client = dict(client or {})
    if not str(client.get("name") or "").strip():
        raise ValueError("Renseignez le nom du client avant impression.")
    if sum(len(str(v)) for v in client.values()) > 6000:
        raise ValueError("Les coordonnées client sont trop longues.")
    now = now or datetime.now()
    until = now + timedelta(hours=2)
    table_rows = [
        dict(
            cells=[
                row["name"],
                row["quantity"],
                row["unit"],
                row["gross"],
                row["tax"].split("\n") if row["tax"] else "",
                row["net"],
            ],
            detail=row["details"],
            small=row.get("commission"),
        )
        for row in prepared
    ]
    lines = [
        ("Total avant taxes", euro(totals["gross"]), ""),
        ("Total des taxes", moins(euro(-totals["tax"])), ""),
    ]
    extra = []
    if split_lingot:
        balance = lingot_net - (lingot_net * Decimal(".25")).quantize(
            Decimal(".01"), rounding="ROUND_HALF_UP"
        )
        extra = [
            (
                "Versé ce jour 25 %"
                if lingot_net == totals["net"]
                else "Versé ce jour (25 % des lingots)",
                euro(totals["net"] - balance),
            ),
            ("Solde versé le " + (now + timedelta(days=10)).strftime("%d/%m/%Y"), euro(balance)),
        ]
    notice = "Les cours de l’or et de l’argent évoluent : cette proposition est valable 2 heures, jusqu’à l’heure indiquée ci-dessus."

    def draw(page, density, spare):
        m = Mise(page, logo)
        y = m.header(agency, contact, "Proposition de rachat")
        y = m.cards(
            y,
            client,
            "Validité",
            [
                ("Établie le", now.strftime("%d/%m/%Y à %H:%M")),
                ("Valable jusqu’au", until.strftime("%d/%m/%Y à %H:%M")),
                ("Durée", "2 heures"),
            ],
        )
        y = m.table(
            y,
            [0.31, 0.11, 0.13, 0.13, 0.16, 0.16],
            ["Produit", "Qté / poids", "Prix unit. HT", "Total HT", "Taxe", "Net"],
            table_rows,
            density,
        )
        y -= 26
        top = y
        end = m.totals(m.left + m.avail * 0.52, y, lines, ("Net à verser", euro(totals["net"])), extra)
        # Récapitulatif des taxes, à gauche des totaux.
        w = m.avail * 0.46
        m.caps(m.left, top + 2, "Récapitulatif des taxes")
        yy = top - 16
        for i, head in enumerate(["Taxe", "Taux", "Base", "Montant"]):
            m.text(m.left + [0, 0.50, 0.75, 1][i] * w - (0 if i == 0 else 2), yy, head, 7.5, GRAS, GRIS, "left" if i == 0 else "right")
        yy -= 6
        m.hline(yy, m.left, m.left + w, OR, 0.6)
        for (title, rate), group in groups.items():
            yy -= 13
            m.text(m.left, yy, title or "—", 8.6)
            values = [
                percent_text(rate) + " %",
                euro(group["base"]),
                ("−" if group["tax"] else "") + euro(group["tax"]),
            ]
            for k, value in enumerate(values):
                m.text(m.left + [0.50, 0.75, 1][k] * w - 2, yy, value, 8.6, TEXTE, ENCRE, "right")
            yy -= 5
            m.hline(yy, m.left, m.left + w)
        # Durée de validité, rappelée sous les montants.
        y = min(end, yy) - 30
        parts = wrap(notice, m.avail - 24, 9.2, TEXTE)
        h = 14 + 12 * len(parts)
        bottom = y + 9 - h
        m.box(m.left, bottom, m.avail, h)
        m.c.setFillColor(OR)
        m.c.rect(m.left, bottom, 2.2, h, fill=1, stroke=0)
        for part in parts:
            m.text(m.left + 12, y - 7, part, 9.2)
            y -= 12
        m.footer(agency.get("review"))
        return bottom

    pdf = _une_page(draw, "Proposition de rachat")
    if pdf is None:
        raise ValueError(
            "La proposition est trop volumineuse pour rester lisible sur une page. Réduisez les descriptions ou répartissez les lignes."
        )
    return pdf
