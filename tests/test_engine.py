import unittest

from skillmatch.engine import analyze


class EngineTests(unittest.TestCase):
    def test_declined_or_observed_practice_keeps_other_skills(self):
        cv = (
            'Je n’ai pas eu l’occasion de configurer Azure. J’ai utilisé Terraform.\n'
            'Je participais aux réunions SEO sans réaliser d’optimisation.\n'
            'Le siège utilise SAP sans que j’y sois intervenu.'
        )
        result = analyze(cv, 'Prérequis\nAzure, Terraform, SEO et SAP.')
        self.assertEqual({item['name']: item['status'] for item in result['requirements']}, {
            'Microsoft Azure': 'uncertain', 'Terraform': 'matched', 'SEO': 'uncertain', 'SAP': 'uncertain',
        })

    def test_actions_in_cv_cover_the_corresponding_skills(self):
        result = analyze(
            'J’ai piloté un projet de refonte. Je répondais aux demandes des clients.\n'
            'J’animais les réseaux sociaux et je rédigeais des articles en ligne.',
            'Prérequis\nGestion de projet, service client, community management et rédaction web.',
        )
        self.assertEqual(len(result['requirements']), 4)
        self.assertEqual(result['score'], 100)

    def test_explicit_requirements_outside_catalog_in_unstructured_offer(self):
        result = analyze(
            'Compétences : Sage X3 et Minitab.\nJe prévois de me former à Qlik Sense.',
            'Vous maîtrisez Sage X3 et Minitab. Connaissance de Qlik Sense.\nL’équipe utilise FME Flow.',
        )
        self.assertEqual(
            {item['name']: item['status'] for item in result['requirements']},
            {'Sage X3': 'matched', 'Minitab': 'matched', 'Qlik Sense': 'uncertain'},
        )
        self.assertEqual(result['score'], 67)

    def test_weighted_comparison_includes_evidence_and_recommendations(self):
        result = analyze(
            "Projet universitaire réalisé avec Python 3, SQL et Git.",
            "Prérequis\nPython et Power BI.\nAtouts\nGit.",
        )
        requirements = {item["id"]: item for item in result["requirements"]}
        self.assertEqual(result["earned_weight"], 4)
        self.assertEqual(result["total_weight"], 7)
        self.assertEqual(result["score"], 57)
        self.assertEqual(requirements["python"]["status"], "matched")
        self.assertIn("Python 3", requirements["python"]["cv_evidence"]["excerpt"])
        self.assertEqual(requirements["power_bi"]["status"], "missing")
        self.assertIsNone(requirements["power_bi"]["cv_evidence"])
        self.assertEqual(requirements["git"]["priority"], "preferred")
        advice = next(item for item in result["recommendations"] if item["id"] == "power_bi")
        self.assertEqual(advice["priority"], "required")
        self.assertTrue(advice["text"].strip())

    def test_synonym_and_insufficient_language_level(self):
        result = analyze(
            "Projets d’apprentissage automatique avec Python.\nAnglais B1.",
            "Prérequis\nML et anglais B2 minimum.",
        )
        requirements = {item["id"]: item for item in result["requirements"]}
        self.assertEqual(requirements["machine_learning"]["status"], "matched")
        self.assertEqual(requirements["machine_learning"]["offer_evidence"]["term"], "ML")
        self.assertEqual(requirements["anglais"]["status"], "uncertain")
        self.assertEqual(result["score"], 50)

    def test_job_title_does_not_add_a_requirement_to_structured_offer(self):
        result = analyze(
            "Développement Python, requêtes SQL et versionnement Git.",
            "Stage en analyse de données\nPrérequis\nPython, SQL, Git et Power BI.",
        )
        self.assertEqual({item["id"] for item in result["requirements"]}, {"python", "sql", "git", "power_bi"})
        self.assertEqual(result["score"], 75)

    def test_explicit_absence_is_not_a_demonstration(self):
        result = analyze(
            "Administration de postes Linux.\nJe n’ai jamais utilisé Docker.",
            "Prérequis\nUne expérience en Docker est exigée.",
        )
        self.assertEqual(result["requirements"][0]["status"], "uncertain")
        self.assertEqual(result["score"], 0)

    def test_exclusion_is_reversible_and_recomputes_denominator(self):
        cv = "Scripts en Python réalisés dans un projet universitaire."
        offer = "Prérequis\nPython et Power BI."
        original = analyze(cv, offer)
        revised = analyze(cv, offer, ["power_bi"])
        self.assertEqual(original["score"], 50)
        self.assertEqual(revised["score"], 100)
        self.assertEqual(revised["total_weight"], 3)
        self.assertEqual([item["id"] for item in revised["excluded_requirements"]], ["power_bi"])
        self.assertEqual(analyze(cv, offer, []), original)

    def test_no_explicit_requirement_yields_an_undefined_score(self):
        result = analyze("Gestion de tableaux dans Excel.", "Stage de découverte.\nPrise de poste en mars.")
        self.assertIsNone(result["score"])
        self.assertEqual(result["total_weight"], 0)
        self.assertEqual(result["requirements"], [])

    def test_contact_details_do_not_become_skills_or_evidence(self):
        result = analyze(
            "Contact : expert.docker@example.test\nTéléphone : 0600000000\nProjet réalisé avec Python.",
            "Prérequis\nPython et Docker.",
        )
        docker = next(item for item in result["requirements"] if item["id"] == "docker")
        self.assertEqual(docker["status"], "missing")
        self.assertNotIn("example.test", str(result))
        self.assertNotIn("0600000000", str(result))
