"""Bordereau de précommande saisi sur le téléphone (precommande.py, routes /api/precommande)."""

import io
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import precommande as PC
import proposition as PR

try:
    import reportlab  # noqa: F401

    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False

AGENCIES = {"Nancy": dict(company="EURL Essai", address="1 rue de l’Essai\n54000 NANCY", phone="03 00 00 00 00",
                          email="nancy@exemple.fr")}
BANK = {"IBAN_NANCY": "FR7600000000000000000000000", "BIC_NANCY": "ESSAFRPPXXX"}
LINE = dict(name="Lingot 1 kg", qty="1", reference="98 500,00", fc="2", metal="Or")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "agences.json"
        path.write_text(json.dumps(AGENCIES), encoding="utf-8")
        p = patch.object(PR, "AGENCIES", path)
        p.start()
        self.addCleanup(p.stop)

    def body(self, **more):
        return dict(dict(agence="Nancy", contact="Sylvian", client=dict(name="DUPONT Jean", phone="06 12 34 56 78"),
                         lines=[LINE, dict(name="Lingot argent 1 kg", qty=2, reference="1100", fc="5", metal="Argent")]), **more)


class AgencyTests(Base):
    def test_bank_details_from_render_only(self):
        with patch.dict(os.environ, {k: "" for k in BANK}):
            with self.assertRaises(LookupError) as e:
                PC.agency("Nancy")
            self.assertIn("IBAN_NANCY", str(e.exception))
        with patch.dict(os.environ, BANK):
            self.assertEqual(PC.agency("Nancy")["bic"], "ESSAFRPPXXX")
            with self.assertRaises(LookupError):
                PC.agency("Calais")
        self.assertEqual(PC._env_key("Besançon"), "BESANCON")


@unittest.skipUnless(HAS_REPORTLAB, "reportlab absent (requirements.txt)")
class PrecommandeTests(Base):
    def test_pdf(self):
        with patch.dict(os.environ, BANK):
            pdf = PC.make(self.body(), now=datetime(2026, 11, 28, 10, 0))
        self.assertTrue(pdf.startswith(b"%PDF"))

    @unittest.skipUnless(HAS_REPORTLAB, "reportlab absent")
    def test_french_silver_coins_margin_vat(self):
        # Règle de Sylvian du 20/12/2026 (Orbis 3.1.139) : pas de stock sur le téléphone, chaque
        # pièce compte commandée au cours ; même résultat que l'essai de référence d'Orbis.
        import precommande_pdf as P

        lines = [
            dict(name="50 Francs Hercule", qty="100", reference="38,68", fc="10", metal="Argent"),
            dict(name="5 Francs Hercule (Ecu)", qty="3", reference="30", fc="4,5", metal="Argent"),
            dict(name="Maple Leaf 1 Oz", qty="2", reference="65,41", fc="4,5", metal="Argent"),
        ]
        self.assertEqual(P.totals(lines)["tvaMarge"], "77.81")  # 100 × 20 % × 3,87 + 3 × 20 % × 1,35
        with patch.dict(os.environ, BANK):
            pdf = PC.make(self.body(lines=lines), now=datetime(2026, 12, 20, 10, 0))
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_incomplete(self):
        with patch.dict(os.environ, BANK):
            with self.assertRaises(ValueError):
                PC.make(self.body(lines=[LINE, dict(name="Napoléon", qty="", reference="", fc="")]))
            with self.assertRaises(ValueError):
                PC.make(self.body(lines=[]))

    def test_routes(self):
        import server

        def call(path, body):
            h = server.Handler.__new__(server.Handler)
            raw = json.dumps(body).encode()
            h.path = path
            h.headers = {"Content-Length": str(len(raw))}
            h.rfile = io.BytesIO(raw)
            out = []
            h.send_json = lambda data, status=200: out.append((status, data))
            h.send_bytes = lambda status, ctype, data: out.append((status, ctype, data[:4]))
            h.guard = lambda path: True
            h.do_POST()
            return out[0]

        with patch.dict(os.environ, {k: "" for k in BANK}):
            self.assertEqual(call("/api/precommande", self.body())[0], 503)    # IBAN pas encore réglé
        with patch.dict(os.environ, BANK):
            self.assertEqual(call("/api/precommande", self.body()), (200, "application/pdf", b"%PDF"))
            self.assertEqual(call("/api/precommande", self.body(client=dict(name=" ")))[0], 400)

    def test_not_public(self):
        import server

        for route in ("/precommande.py", "/precommande_pdf.py"):
            self.assertFalse(server.public(route), route)
