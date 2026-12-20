import unittest

from skillmatch.engine import analyze


class DurationEvidenceTests(unittest.TestCase):
    offer = "Prérequis : un an de pratique de SOLIDWORKS."

    def test_leading_duration_qualifies_personal_work_in_same_clause(self):
        cv = "Dossier ﬁnalisé. Durant dix-huit mois, j’ai dessiné des pièces sous SOLIDWORKS."
        requirement = analyze(cv, self.offer)["requirements"][0]
        self.assertEqual(requirement["status"], "matched")
        self.assertEqual(requirement["cv_evidence"]["term"], "SOLIDWORKS")
        self.assertEqual(requirement["cv_evidence"]["excerpt"], "Durant dix-huit mois, j’ai dessiné des pièces sous SOLIDWORKS")

    def test_leading_duration_does_not_qualify_unrelated_or_observed_work(self):
        statements = (
            "Durant dix-huit mois, j’ai organisé la documentation. J’ai dessiné des pièces sous SOLIDWORKS.",
            "Durant dix-huit mois, j’ai assisté à des démonstrations de SOLIDWORKS.",
            "Durant dix-huit mois, j’ai analysé les modèles produits par un collègue sous SOLIDWORKS.",
        )
        for cv in statements:
            with self.subTest(cv=cv):
                requirement = analyze(cv, self.offer)["requirements"][0]
                self.assertEqual(requirement["status"], "uncertain")

    def test_written_number_and_half_year_preserve_threshold(self):
        offer = "Prérequis : un an et demi de pratique de SOLIDWORKS."
        for months, expected in (("dix-sept", "uncertain"), ("dix-huit", "matched"), ("vingt et un", "matched")):
            with self.subTest(months=months):
                cv = f"J’ai travaillé sur SOLIDWORKS pendant {months} mois."
                requirement = analyze(cv, offer)["requirements"][0]
                self.assertEqual(requirement["status"], expected)
