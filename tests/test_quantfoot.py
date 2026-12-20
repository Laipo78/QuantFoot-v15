import unittest
from unittest.mock import patch

import quantfoot as qf


def saison(avec_cloture=True):
    matchs = []
    for jour in range(1, 31):
        for h, a, bd, be in (("A", "B", 2, 1), ("C", "D", 0, 0),
                              ("A", "C", 1, 2), ("B", "D", 1, 0)):
            matchs.append({"date": f"2025-01-{jour:02}", "dom": h, "ext": a,
                           "bd": bd, "be": be, "ouverture": {"1": 2.0, "N": 3.5, "2": 4.0},
                           "cloture": {"1": 2.1, "N": 3.4, "2": 3.8} if avec_cloture else None,
                           "a_cloture": avec_cloture})
    return matchs


class TestsQuantFoot(unittest.TestCase):
    def test_controles_internes(self):
        self.assertTrue(all(t["ok"] for t in qf.verifications()))

    def test_cloture_absente(self):
        v = qf.verifier_sur_saison(saison(False), "mul", .8, 6, 1.12, 12, True, .6)
        self.assertTrue(v["ok"])
        self.assertIsNone(v["test"]["cloture"])
        self.assertEqual(v["n_avec_cloture"], 0)
        self.assertIsNone(v["modele_vs_cloture"]["diff"])

    def test_comparaisons_sur_matchs_communs(self):
        matchs = saison()
        for i, m in enumerate(matchs):
            if i % 2:
                m["cloture"] = None
                m["a_cloture"] = False
        v = qf.verifier_sur_saison(matchs, "mul", .8, 6, 1.12, 12, True, .6)
        self.assertTrue(v["ok"])
        self.assertEqual(v["n_avec_cloture"], v["modele_vs_cloture"]["n"])
        self.assertLess(v["n_avec_cloture"], v["n_test"])

    def test_aucun_resultat_du_meme_jour_dans_apprentissage(self):
        original = qf.ModeleButs
        class ModeleChronologique(original):
            def enregistrer(self, dom, ext, bd, be, date=None):
                self.derniere_date = date
                return super().enregistrer(dom, ext, bd, be, date)
            def predire(self, dom, ext, delta=0.0, date_ref=None):
                if getattr(self, "derniere_date", "") >= date_ref:
                    raise AssertionError("Résultat du jour déjà enregistré")
                return super().predire(dom, ext, delta, date_ref)
        with patch.object(qf, "ModeleButs", ModeleChronologique):
            v = qf.verifier_sur_saison(list(reversed(saison())), "mul", .8, 6, 1.12, 12, True, .6)
        self.assertTrue(v["ok"])

    def test_cote_unique_sans_mouvement_invente(self):
        m = qf.ModeleButs()
        for i in range(8):
            m.enregistrer("A", "B", 2, 1, f"2025-01-{i+1:02}")
        a = qf.analyser_match(m, "A", "B", ouverture={"1": 2., "N": 3.5, "2": 4.})
        self.assertIsNone(a["cloture"])
        self.assertIsNone(a["mouvement"])
        self.assertAlmostEqual(sum(a["affiche"].values()), 1.0)


if __name__ == "__main__":
    unittest.main()
