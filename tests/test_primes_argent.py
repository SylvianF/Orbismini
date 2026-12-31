"""Prix de l'argent calculés (cours Kitco × primes gold.fr envoyées par Orbis), GitHub simulé."""

import unittest
from unittest.mock import patch

import orbiscan_pc as P
import primes_argent as PA


def body(at="2026-12-30T10:00:00+00:00", **primes):
    produits = [{"cle": k, "nom": n, "fin": f, "prime": primes.get(k, p)} for k, n, f, p in PA.DEFAULTS]
    return {"format": 1, "argent": {"at": at, "produits": produits}}


class FakeFiles:
    def __init__(self):
        self.files, self.writes = {}, 0

    def read(self, token, branch, file):
        if (branch, file) not in self.files:
            return 404, {}, None
        return 200, PA.json.loads(self.files[branch, file][0]), self.files[branch, file][1]

    def write(self, token, branch, file, sha, text, message):
        self.writes += 1
        self.files[branch, file] = (text, "v%d" % self.writes)
        return 200, "v%d" % self.writes


class PrimesTests(unittest.TestCase):
    def setUp(self):
        self.gh = FakeFiles()
        for name, fn in (("read_file", self.gh.read), ("write_file", self.gh.write)):
            p = patch.object(P, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def test_default_primes_match_gold_fr_29_12(self):
        # Maple Leaf = cours × 31,103 g × 1,206 (prime gold.fr du 29/12/2026).
        out = PA.compute({"price": 2240.0, "quotedAt": "2026-12-29T17:00:00+00:00"})
        prices = {p["name"]: p["price"] for p in out["products"]}
        self.assertEqual(len(prices), 19)
        self.assertEqual(prices["Maple Leaf 1 Oz"], round(2240 * 31.103 / 1000 * 1.206, 2))
        self.assertEqual(prices["Lingot Argent 1Kg"], round(2240 * 0.999 * 1.22, 2))
        self.assertEqual(prices["Koala Argent 1Kg 2025-2026"], round(2240 * 0.999 * 1.35, 2))
        self.assertTrue(out["computed"])
        self.assertEqual(out["primesFrom"], "gold.fr du 29/12/2026")
        self.assertTrue(all(p["status"] == "available" for p in out["products"]))

    def test_orbis_primes_kept_on_github_and_used_by_key(self):
        s = PA.Store(token="jeton")
        self.assertEqual(s.get(), {})
        self.assertEqual(s.put(body(maple=30.0)), ["argent"])
        again = PA.Store(token="jeton")                       # Render a redémarré
        self.assertEqual(again.get()["argent"]["at"], "2026-12-30T10:00:00+00:00")
        out = PA.compute({"price": 2000.0}, again.get())
        maple = next(p for p in out["products"] if p["name"] == "Maple Leaf 1 Oz")
        self.assertEqual(maple["price"], round(2000 * 31.103 / 1000 * 1.30, 2))
        self.assertEqual(out["primesFrom"], "Orbis")

    def test_older_metal_refused(self):
        s = PA.Store(token="jeton")
        s.put(body(at="2026-12-30T10:00:00+00:00", maple=30.0))
        self.assertEqual(s.put(body(at="2026-12-29T10:00:00+00:00", maple=10.0)), [])
        self.assertEqual(s.get()["argent"]["produits"][1]["prime"], 30.0)
        self.assertEqual(s.put(body(at="2026-12-30T10:00:00+00:00", maple=25.0)), ["argent"])  # même « at » : pris

    def test_platinum_kept_apart(self):
        s = PA.Store(token="jeton")
        b = {"format": 1, "platine": {"at": "2026-12-30T10:00:00Z",
                                      "produits": [{"cle": "pt_lingot", "nom": "Lingot Platine", "fin": 999.5, "prime": 8}]}}
        self.assertEqual(s.put(b), ["platine"])
        self.assertNotIn("argent", s.get())

    def test_bad_input_refused(self):
        s = PA.Store(token="jeton")
        for bad in ({"format": 2, "argent": body()["argent"]},
                    {"format": 1},
                    body(maple=250.0), body(maple=-21.0), body(maple="20"),
                    body(at="2026-12-30T10:00:00")):            # sans fuseau
            with self.assertRaises(ValueError):
                s.put(bad)
        self.assertEqual(self.gh.writes, 0)

    def test_without_token_kept_in_memory(self):
        s = PA.Store(token="")
        s.put(body(maple=21.0))
        self.assertEqual(s.get()["argent"]["produits"][1]["prime"], 21.0)
        self.assertEqual(self.gh.writes, 0)


class SilverLiveTests(unittest.TestCase):
    def test_gold_fr_refused_then_computed_and_retried_after_an_hour(self):
        import server
        from urllib.error import HTTPError

        calls = []

        def refused(path):
            calls.append(path)
            raise HTTPError(server.BASE + path, 403, "Forbidden", None, None)

        server._goldfr_failed[0] = float("-inf")
        with patch.object(server, "fetch", refused), \
                patch("kitco.fetch_quote", lambda s: {"price": 2000.0, "quotedAt": "x"}), \
                patch.object(PA.STORE, "peek", lambda: {}), \
                patch.object(server.time, "time", lambda: 1000.0):
            out = server.silver_live()
            self.assertTrue(out["computed"])
            self.assertEqual([p["name"] for p in out["products"]], server.SILVER_LABELS)
            server.silver_live()
            self.assertEqual(len(calls), 1)                   # pas de nouvel essai avant une heure
        with patch.object(server, "fetch", refused), \
                patch("kitco.fetch_quote", lambda s: {"price": 2000.0}), \
                patch.object(PA.STORE, "peek", lambda: {}), \
                patch.object(server.time, "time", lambda: 1000.0 + 3600):
            server.silver_live()
            self.assertEqual(len(calls), 2)
        server._goldfr_failed[0] = float("-inf")

    def test_labels_match_server(self):
        import server
        self.assertEqual([d[1] for d in PA.DEFAULTS], server.SILVER_LABELS)


if __name__ == "__main__":
    unittest.main()
