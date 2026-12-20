import unittest

from skillmatch.embeddings import SemanticSearch, _passages
from skillmatch.engine import analyze


class OpenRequirementTests(unittest.TestCase):
    def test_job_experience_and_deliverables_need_personal_evidence(self):
        offer = (
            'Prérequis\nExpérience confirmée en tant que Data Analyst.\n'
            'Construction de modèles descriptifs exigée.\n'
            'Merci de préciser votre TJM.'
        )
        rows = analyze('Profil : Data Analyst junior.', offer)['requirements']
        role = next(row for row in rows if row['id'] == 'data_analyst')
        self.assertEqual((role['name'], role['status']), ('Data Analyst', 'uncertain'))
        result = analyze('J’ai exercé pendant cinq ans en tant que Data Analyst.\n'
                         'J’ai construit des modèles descriptifs.', offer)
        self.assertEqual([row['status'] for row in result['requirements']], ['matched', 'matched'])
        self.assertEqual(result['total_weight'], 6)

    def test_open_terms_in_deliverables_and_incidental_mentions(self):
        offer = 'Prérequis\nModèles descriptifs exigés.\nSynthèse obligatoire.'
        cv = 'Mes missions incluaient la construction de modèles descriptifs.\nJ’ai produit une synthèse.'
        self.assertEqual(analyze(cv, offer)['score'], 100)
        incidental = 'J’ai observé la construction de modèles descriptifs.\nJ’ai consulté une synthèse.'
        self.assertEqual(analyze(incidental, offer)['score'], 0)

    def test_rate_requests_do_not_add_to_the_score(self):
        for request in (
            'Merci de préciser votre TJM.',
            'TJM souhaité.',
            'Veuillez indiquer votre tarif journalier moyen.',
            'Merci de nous communiquer votre TJM.',
            'Merci d’indiquer votre taux journalier moyen.',
        ):
            with self.subTest(request=request):
                result = analyze(
                    'Migration de flux avec Apache Airflow.',
                    f'Prérequis\nApache Airflow obligatoire et {request}',
                )
                self.assertEqual([item['id'] for item in result['requirements']], ['apache_airflow'])
                self.assertEqual((result['earned_weight'], result['total_weight'], result['score']), (3, 3, 100))

    def test_unknown_technologies_have_literal_evidence_and_weight(self):
        result = analyze(
            'Projets\nMigration de flux avec Apache Airflow et Python.',
            'Prérequis\nPython, Apache Airflow et Delta Lake obligatoires.',
        )
        requirements = {item['id']: item for item in result['requirements']}
        self.assertEqual(requirements['apache_airflow']['cv_evidence']['term'], 'Apache Airflow')
        self.assertEqual(requirements['apache_airflow']['status'], 'matched')
        self.assertEqual(requirements['delta_lake']['status'], 'missing')
        self.assertEqual(result['total_weight'], 9)
        self.assertEqual(result['score'], 67)

    def test_unknown_qualification_requires_documentary_support(self):
        result = analyze(
            'Participation à un audit interne dans le cadre de la norme ISO 27001.',
            'Prérequis\nCertification ISO 27001 exigée.',
        )
        self.assertEqual(result['requirements'][0]['id'], 'iso_27001')
        self.assertEqual(result['requirements'][0]['status'], 'uncertain')
        self.assertEqual(result['score'], 0)

    def test_colleagues_tool_use_does_not_prove_personal_practice(self):
        result = analyze(
            'Les collègues administraient Apache Airflow. Je rédigeais le compte rendu.',
            'Prérequis\nApache Airflow exigé.',
        )
        self.assertEqual(result['requirements'][0]['status'], 'uncertain')
        self.assertEqual(result['score'], 0)

    def test_external_provider_does_not_prove_personal_practice(self):
        result = analyze(
            'Notre prestataire assurait la migration vers Delta Lake. Je recevais ses rapports.',
            'Prérequis\nDelta Lake exigé.',
        )
        self.assertEqual(result['requirements'][0]['status'], 'uncertain')

    def test_incidental_mention_of_unknown_tool_remains_uncertain(self):
        result = analyze(
            'Le tableau transmis le lundi portait la mention Delta Lake.',
            'Prérequis\nDelta Lake exigé.',
        )
        self.assertEqual(result['requirements'][0]['status'], 'uncertain')


class SemanticSearchTests(unittest.TestCase):
    def test_unavailable_model_preserves_evidence_and_score(self):
        result = analyze('Scripts SQL et Python.', 'Python et Docker obligatoires.')
        search = SemanticSearch()
        search.state = 'unavailable'
        expected = result.copy()
        search.enrich('Scripts SQL et Python.', result)
        self.assertEqual(result.pop('semantic'), {'state': 'unavailable', 'hints': 0})
        self.assertEqual(result, expected)

    def test_passages_preserve_source_text(self):
        text = 'Projets\n• J’ai planifié le travail en étapes.\n• J’ai réparti les tâches entre les équipes.'
        self.assertEqual(_passages(text), [
            'J’ai planifié le travail en étapes.',
            'J’ai réparti les tâches entre les équipes.',
        ])
