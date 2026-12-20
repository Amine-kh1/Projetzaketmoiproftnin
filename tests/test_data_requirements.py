import unittest

from skillmatch.engine import analyze, analyze_many


# Offre fictive. Les deux langues et les missions répètent volontairement des critères.
OFFER = """Missions
Collaborer avec les équipes sur la traçabilité des données.
Participer à l'exploration des données.
Profil recherché
Expérience confirmée en tant que Data Analyst.
Maîtrise de la solution Ab Initio.
Compétences en analyse et traitement des données (Data Processing).
Modèles descriptifs et prédictifs.
Connaissance des enjeux de Data Governance, Data Quality et Data Lineage.
Synthèse et communication.
Une expérience dans le secteur bancaire serait appréciée.
Merci de préciser votre TJM ainsi que votre disponibilité."""

REQUIRED = {
    'data_analyst', 'ab_initio', 'analyse_donnees', 'data_processing', 'modeles_descriptifs',
    'modeles_predictifs', 'data_governance', 'data_quality', 'data_lineage', 'synthese', 'communication',
}


class DataRequirementTests(unittest.TestCase):
    def test_bilingual_mentions_share_one_weight_and_keep_source_evidence(self):
        cv = ('J’ai piloté la gouvernance des données et documenté la traçabilité des données.\n'
              'J’ai vérifié la qualité des données et construit des modèles descriptifs.')
        result = analyze(cv, OFFER)
        by_id = {row['id']: row for row in result['requirements']}
        self.assertEqual(len(result['requirements']), 13)
        self.assertEqual({key for key, row in by_id.items() if row['weight'] == 3}, REQUIRED)
        self.assertEqual(by_id['secteur_bancaire']['weight'], 1)
        self.assertEqual(by_id['travail_equipe']['weight'], 2)
        self.assertEqual((result['earned_weight'], result['total_weight'], result['score']), (12, 36, 33))
        self.assertEqual(by_id['modeles_predictifs']['status'], 'missing')
        for row in by_id.values():
            self.assertIn(row['offer_evidence']['term'], row['offer_evidence']['excerpt'])
            if row['status'] == 'matched':
                self.assertIn(row['cv_evidence']['term'], cv)

    def test_only_documented_relevant_actions_score(self):
        cv = ('Profil : Data Analyst junior.\nCompétences : Python, SQL et Power BI.\n'
              'J’ai appliqué des contrôles pour repérer les valeurs manquantes et éliminer les doublons.')
        result = analyze(cv, OFFER)
        covered = [row['id'] for row in result['requirements'] if row['status'] == 'matched']
        self.assertEqual(covered, ['data_quality'])
        self.assertEqual((result['earned_weight'], result['total_weight'], result['score']), (3, 36, 8))

    def test_misleading_cv_never_scores_in_single_or_batch_analysis(self):
        cv = ('Je recherche une première expérience en tant que Data Analyst.\n'
              'J’ai assisté à la construction de modèles descriptifs.\n'
              'J’ai travaillé sur la paie, le DPO suivait les enjeux de Data Governance.\n'
              'J’ai développé un outil de synthèse vocale.\n'
              'Je n’ai jamais assuré la communication.\n'
              'Je souhaite travailler en équipe.\n'
              'Mes collègues font de l’analyse de données.')
        result = analyze(cv, OFFER)
        self.assertEqual(result, analyze_many(cv, [OFFER, 'SQL obligatoire.'])[0])
        self.assertEqual((result['earned_weight'], result['total_weight'], result['score']), (0, 36, 0))
        self.assertEqual(sum(r['status'] == 'uncertain' for r in result['requirements']), 7)

    def test_shared_nouns_and_repeated_aliases(self):
        cv = 'J’ai conçu un modèle prédictif et traité les données.'
        for pair in ('Modèles descriptifs et prédictifs', 'Modèles prédictifs et descriptifs',
                     'Analyse et traitement des données', 'Traitement et analyse des données'):
            with self.subTest(pair=pair):
                both = analyze(cv, f'Prérequis\n{pair}.')
                self.assertEqual((both['earned_weight'], both['total_weight']), (3, 6))
                either = analyze(cv, 'Prérequis\n' + pair.replace(' et ', ' ou ') + '.')
                group, = either['requirements']
                self.assertEqual(len(group['alternatives']), 2)
                self.assertEqual((either['earned_weight'], either['total_weight']), (3, 3))
        repeated = analyze(cv, 'Prérequis\nModèles descriptifs et prédictifs.\n'
                               'Modélisation prédictive exigée.\nModèle prédictif obligatoire.')
        self.assertEqual((repeated['earned_weight'], repeated['total_weight']), (3, 6))

    def test_negations_and_third_party_actions_do_not_leak_points(self):
        cases = (
            'Je ne maîtrise pas les modèles descriptifs et prédictifs.',
            'Je n’ai aucune expérience en Data Quality, en Data Lineage et en Data Processing.',
            'Je n’ai pas de compétences en analyse et traitement des données.',
            'Je souhaite utiliser Ab Initio et construire des modèles prédictifs.',
            'Mon collègue a assuré la Data Quality et documenté la traçabilité des données.',
            'J’ai consulté la documentation Ab Initio et lu un article sur la Data Governance.',
            'J’ai réalisé des calculs ab initio en chimie quantique.',
        )
        for cv in cases:
            with self.subTest(cv=cv):
                self.assertEqual(analyze(cv, OFFER)['earned_weight'], 0)
        cv = 'Mon collègue a assuré la Data Quality et j’ai documenté la traçabilité des données.'
        matched = [r['id'] for r in analyze(cv, OFFER)['requirements'] if r['status'] == 'matched']
        self.assertEqual(matched, ['data_lineage'])
