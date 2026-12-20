import unittest

from skillmatch.engine import analyze


class CVContextTests(unittest.TestCase):
    def test_a_mention_is_not_always_personal_practice(self):
        cases = {
            'Communication': (
                'Je n’ai jamais assuré la communication.',
                'Mon collègue a assuré la communication.',
                'La communication était assurée par mon collègue.',
                'J’ai configuré les protocoles de communication entre serveurs.',
                'J’ai supervisé la communication entre deux machines.',
            ),
            'Travail en équipe': (
                'Je souhaite travailler en équipe.',
                'Mes collègues ont travaillé en équipe.',
                'Je n’ai jamais travaillé en équipe.',
            ),
            'Analyse de données': (
                'Mes collègues font de l’analyse de données.',
                'Je n’ai jamais fait d’analyse de données.',
                'J’ai consulté un rapport d’analyse de données.',
            ),
            'Data Governance': (
                'J’ai travaillé sur la paie, le DPO suivait les enjeux de Data Governance.',
                'J’ai pris connaissance d’un rapport sur la Data Governance.',
            ),
            'Modèles descriptifs': ('J’ai assisté à la construction de modèles descriptifs.',),
            'Data Quality': (
                'Je souhaite repérer les valeurs manquantes.',
                'Je n’ai pas repéré les valeurs manquantes.',
                'Je souhaite faire de la Data Quality.',
            ),
            'Data Processing': ('Je souhaite traiter les données.', 'Mes collègues ont traité les données.'),
        }
        for requirement, examples in cases.items():
            for cv in examples:
                with self.subTest(requirement=requirement, cv=cv):
                    result = analyze(cv, f'Prérequis\n{requirement}.')
                    self.assertEqual([r['status'] for r in result['requirements']], ['uncertain'])
                    self.assertEqual(result['earned_weight'], 0)

    def test_coordinated_negations_stop_at_a_new_claim(self):
        cv = (
            'Je n’ai jamais utilisé Ab Initio ni construit de modèles prédictifs.\n'
            'Je n’ai jamais fait de Data Governance ni de Data Quality ou de Data Lineage, '
            'mais j’ai traité les données.'
        )
        result = analyze(cv, 'Prérequis\nAb Initio, modèles prédictifs, Data Governance, '
                             'Data Quality, Data Lineage et Data Processing.')
        self.assertEqual({r['id']: r['status'] for r in result['requirements']}, {
            'ab_initio': 'uncertain', 'modeles_predictifs': 'uncertain', 'data_governance': 'uncertain',
            'data_quality': 'uncertain', 'data_lineage': 'uncertain', 'data_processing': 'matched',
        })

    def test_personal_evidence_still_counts_after_an_indirect_mention(self):
        cv = (
            'J’ai configuré les protocoles de communication entre serveurs.\n'
            'J’ai assuré la communication des résultats auprès des équipes métiers.\n'
            'Mes collègues ont traité les données, et j’ai travaillé en équipe avec des développeurs.\n'
            'J’ai piloté la Data Governance et suivi les enjeux de Data Governance pour trois référentiels.\n'
            'J’ai documenté le Data Lineage avec les équipes métiers et IT et contrôlé la qualité des données.\n'
            'J’ai repéré les valeurs manquantes et traité les données.'
        )
        result = analyze(cv, 'Prérequis\nCommunication, travail en équipe, Data Governance, '
                             'Data Lineage, Data Quality et Data Processing.')
        self.assertEqual(len(result['requirements']), 6)
        self.assertEqual(result['score'], 100)
        evidence = {r['id']: r['cv_evidence']['excerpt'] for r in result['requirements']}
        self.assertIn('communication des résultats', evidence['communication'])
        self.assertIn('J’ai repéré', evidence['data_processing'])
