"""Comparaison d'un profil partiel à des exigences de diplôme, de langue et de durée."""

import unittest

from skillmatch.engine import analyze, analyze_many


class PartialQualificationTests(unittest.TestCase):
    def test_partial_profile_keeps_weights_and_evidence(self):
        cv = ("Bac+3 obtenu en RH. J’ai utilisé Linux pendant huit mois. "
              "Français courant. Anglais en cours d’apprentissage.")
        offer = ("Profil recherché\nFormation Bac+2 minimum en Ressources Humaines.\n"
                 "Français courant et anglais technique.\nUn an minimum de Linux.")
        result = analyze(cv, offer)
        self.assertEqual((result["score"], result["earned_weight"], result["total_weight"]), (50, 6, 12))
        requirements = {item["id"]: item for item in result["requirements"]}
        self.assertEqual({key: item["status"] for key, item in requirements.items()}, {
            "diplome_bac2": "matched", "francais": "matched", "anglais": "uncertain", "linux": "uncertain",
        })
        self.assertEqual(requirements["diplome_bac2"]["cv_evidence"]["excerpt"], "Bac+3 obtenu en RH")
        self.assertIn("8 mois", requirements["linux"]["reason"])
        self.assertIn("1 an", requirements["linux"]["reason"])
        self.assertIn("apprentissage", requirements["anglais"]["reason"])

    def test_only_explicit_minimum_accepts_a_higher_degree(self):
        offers = ["Bac+2 minimum", "Au moins Bac+2", "Bac+2 au minimum", "Bac+2", "Bac+4 minimum",
                  "Bac+2 et un an minimum de Linux.", "Bac+2/Bac+3"]
        results = analyze_many("Bac+3", offers)
        self.assertEqual([result["score"] for result in results], [100, 100, 100, 0, 0, 0, 100])
        self.assertEqual(analyze("Bac+4", "Bac+2/Bac+3")["score"], 0)

    def test_pending_degrees_never_satisfy_a_minimum(self):
        for cv in ("Bac+3 en cours", "Bac+3 en RH en cours", "Bac+3 en droit en cours",
                   "Bac+3 en ressources humaines (en cours)",
                   "Bac+3 en comptabilité en cours", "Je prépare un Bac+3.", "Bac+3 non obtenu."):
            with self.subTest(cv=cv):
                result = analyze(cv, "Bac+2 minimum")
                self.assertEqual(result["earned_weight"], 0)
                self.assertEqual(result["requirements"][0]["status"], "uncertain")
        self.assertEqual(analyze("Bac+3 en RH et anglais en cours.", "Bac+2 minimum")["score"], 100)
        self.assertEqual(analyze("Bac+3 en RH en cours et Bac+3 obtenu en droit.", "Bac+2 minimum")["score"], 100)

    def test_technical_english_requires_explicit_evidence(self):
        for cv, score in [("Anglais.", 0), ("Anglais technique.", 100),
                          ("Support technique en anglais.", 0), ("Anglais en cours d’apprentissage.", 0)]:
            with self.subTest(cv=cv):
                self.assertEqual(analyze(cv, "Anglais technique.")["score"], score)
        self.assertEqual(analyze("Linux.", "Linux technique.")["score"], 100)
