import unittest

from evaluation.compare_v3 import ALTERNATIVES_PATH, project_alternatives, read_json, validate_alternatives
from evaluation.run import PRIORITY_WEIGHTS
from skillmatch.engine import analyze


class AlternativeTests(unittest.TestCase):
    def test_independent_fixture_groups_and_weights(self):
        cases = read_json(ALTERNATIVES_PATH)['cases']
        validate_alternatives(cases)
        for case in cases:
            with self.subTest(case=case['id']):
                analysis = analyze(case['cv'], case['offer'])
                criteria, options = project_alternatives(analysis)
                self.assertEqual(set(criteria), set(case['requirements']))
                self.assertEqual(set(options), set(case['options']))
                expected_weight = sum(PRIORITY_WEIGHTS[priority] for priority, _ in case['requirements'].values())
                self.assertEqual(analysis['total_weight'], expected_weight)

    def test_one_sufficient_option_and_local_language_thresholds(self):
        result = analyze('Anglais B1.\nEspagnol C1.', 'Prérequis : anglais B2 ou espagnol C1.')
        group, = result['requirements']
        self.assertEqual((result['score'], result['earned_weight'], result['total_weight']), (100, 3, 3))
        self.assertEqual(group['status'], 'matched')
        self.assertEqual(
            {item['id']: item['status'] for item in group['alternatives']},
            {'anglais': 'uncertain', 'espagnol': 'matched'},
        )
        self.assertIn('C1', group['cv_evidence']['excerpt'])

    def test_group_exclusion_leaves_explicit_standalone_requirement(self):
        offer = 'Prérequis\nExcel ou Google Sheets.\nExcel est obligatoire pour les tableaux du siège.'
        cv = 'J’ai préparé les rapports dans Google Sheets.'
        result = analyze(cv, offer)
        group = next(item for item in result['requirements'] if item.get('alternatives'))
        excluded = analyze(cv, offer, [group['id']])
        self.assertEqual([(item['id'], item['status']) for item in excluded['requirements']], [('excel', 'missing')])
        self.assertEqual((result['score'], excluded['score']), (50, 0))
        self.assertEqual(excluded['excluded_requirements'][0]['id'], group['id'])
        second = analyze('Rapports dans Excel.', offer)
        second_group = next(item for item in second['requirements'] if item.get('alternatives'))
        self.assertEqual(second_group['id'], group['id'])
