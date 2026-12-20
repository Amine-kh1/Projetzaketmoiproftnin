import unittest

from skillmatch.engine import analyze


class OpenEvidenceTests(unittest.TestCase):
    def test_confirmed_role_requires_more_than_a_title_goal_or_brief_assignment(self):
        offer = 'Profil recherché\nExpérience confirmée en tant que Data Analyst.'
        for cv in (
            'Profil : Data Analyst confirmé.',
            'Je recherche une première expérience en tant que Data Analyst.',
            'J’ai travaillé pendant un mois en tant que Data Analyst.',
            'J’ai travaillé en tant que Data Analyst pendant une semaine.',
            'J’ai exercé en tant que Data Analyst.',
            'Mon collègue a une expérience confirmée en tant que Data Analyst.',
        ):
            with self.subTest(cv=cv):
                result = analyze(cv, offer)
                self.assertEqual(result['requirements'][0]['status'], 'uncertain')
                self.assertEqual(result['earned_weight'], 0)
        cv = 'Profil : Data Analyst.\nJ’ai exercé pendant cinq ans en tant que Data Analyst.'
        item, = analyze(cv, offer)['requirements']
        self.assertEqual(item['status'], 'matched')
        self.assertIn('cinq ans', item['cv_evidence']['excerpt'])
        self.assertEqual(analyze('J’ai une expérience confirmée en tant que Data Analyst.', offer)['score'], 100)

    def test_ordinary_role_does_not_impose_a_minimum_duration(self):
        cv = 'J’ai travaillé pendant un mois en tant que chef de projet.'
        result = analyze(cv, 'Prérequis\nExpérience en tant que chef de projet.')
        self.assertEqual(result['score'], 100)

    def test_sector_experience_is_optional_and_requires_personal_evidence(self):
        offer = ('Notre client du secteur bancaire recrute.\nProfil recherché\n'
                 'Une expérience dans le secteur bancaire serait appréciée.')
        for cv in (
            'Le client est un acteur du secteur bancaire.',
            'Je souhaite travailler dans le secteur bancaire.',
            'Je recherche une expérience dans le secteur bancaire.',
            'Mon collègue a une expérience dans le secteur bancaire.',
            'J’ai suivi une formation sur le secteur bancaire.',
            'Mes collègues ont une expérience dans le secteur bancaire.',
            'Compétences : secteur bancaire.',
        ):
            with self.subTest(cv=cv):
                result = analyze(cv, offer)
                item, = result['requirements']
                self.assertEqual((item['id'], item['priority']), ('secteur_bancaire', 'preferred'))
                self.assertEqual((result['earned_weight'], result['total_weight']), (0, 1))
        self.assertEqual(analyze('J’ai travaillé dans le secteur bancaire.', offer)['score'], 100)
        self.assertEqual(analyze('Secteur bancaire.', 'Notre client du secteur bancaire recrute.')['requirements'], [])

    def test_other_sector_keeps_requested_priority(self):
        result = analyze(
            'Cinq ans d’expérience dans le secteur industriel.',
            'Expérience dans le secteur industriel obligatoire.',
        )
        self.assertEqual((result['earned_weight'], result['total_weight']), (3, 3))

    def test_synthesis_must_be_a_personal_deliverable_in_the_right_sense(self):
        offer = 'Prérequis\nSynthèse obligatoire.'
        for cv in (
            'J’ai développé un outil de synthèse vocale.',
            'J’ai produit une synthèse vocale.',
            'Compétences : SQL et Python.\nJ’ai reçu une synthèse.',
            'Compétences : SQL et Python.\nLa synthèse était disponible sur le serveur.',
        ):
            with self.subTest(cv=cv):
                self.assertEqual(analyze(cv, offer)['score'], 0)
        cv = 'J’ai assuré la communication des résultats et produit une synthèse des écarts chaque mois.'
        self.assertEqual(analyze(cv, offer)['score'], 100)

    def test_incidental_and_third_party_mentions_are_not_personal_evidence(self):
        offer = 'Prérequis\nModèles actuariels obligatoires.'
        for cv in (
            'J’ai assisté à la construction de modèles actuariels.',
            'J’ai travaillé sur la paie, le DPO suivait les modèles actuariels.',
            'Le DPO assurait la production des modèles actuariels.',
        ):
            with self.subTest(cv=cv):
                self.assertEqual(analyze(cv, offer)['score'], 0)
        cv = 'Mes missions incluaient la construction de modèles actuariels.'
        self.assertEqual(analyze(cv, offer)['score'], 100)
