from base64 import b64encode
from http.client import HTTPConnection
import json
from threading import Thread
import unittest

from skillmatch.server import SkillMatchServer
from tests.test_documents import docx_bytes


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SkillMatchServer(0)
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, method, path='/api/analyze', payload=None):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
            connection.request(method, path, body, {'Content-Type': 'application/json; charset=utf-8'})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def analyze(self, payload):
        status, body = self.request('POST', payload=payload)
        self.assertEqual(status, 200, body)
        return body['analysis']

    def test_demo_confirmation_and_undo_keep_automatic_evidence(self):
        status, payload = self.request('GET', '/api/demo?scenario=verification')
        self.assertEqual(status, 200)
        automatic = self.analyze(payload)
        self.assertEqual(automatic['score'], 43)
        budget = next(item for item in automatic['requirements'] if item['id'] == 'gestion_budget')
        excerpt = 'Je suivais les dépenses et préparais les prévisions de coûts'
        review = [{'id': budget['id'], 'status': 'matched', 'excerpt': excerpt.replace(' et ', '\n  et ')}]
        reviewed = self.analyze({**payload, 'review': review})
        self.assertEqual(reviewed['score'], 86)
        self.assertEqual(reviewed['review'], {'applied_count': 1, 'automatic_score': 43})
        item = next(item for item in reviewed['requirements'] if item['id'] == budget['id'])
        self.assertEqual(item['review'], {'status': 'matched', 'excerpt': excerpt, 'automatic_status': budget['status']})
        self.assertEqual(item['status'], 'matched')
        self.assertEqual(item['cv_evidence'], budget['cv_evidence'])
        self.assertEqual(item['reason'], budget['reason'])
        self.assertEqual(next(advice['status'] for advice in reviewed['recommendations'] if advice['id'] == budget['id']), 'matched')
        self.assertEqual(self.analyze({**payload, 'review': []}), automatic)

    def test_excluding_and_restoring_a_manually_reviewed_group(self):
        payload = {'cv_text': 'J’ai programmé les contrôles en Python et utilisé Git.', 'offer_text': 'Prérequis : Python ou R.\nAtout : Git.'}
        initial = self.analyze(payload)
        group = next(item for item in initial['requirements'] if item.get('alternatives'))
        review = [{'id': group['id'], 'status': 'uncertain'}]
        reviewed = self.analyze({**payload, 'review': review})
        self.assertEqual((initial['score'], reviewed['score']), (100, 25))
        self.assertEqual(next(advice['status'] for advice in reviewed['recommendations'] if advice['id'] == group['id']), 'uncertain')
        excluded = self.analyze({**payload, 'review': review, 'excluded': [group['id']]})
        self.assertEqual(excluded['score'], 100)
        self.assertNotIn('review', excluded)
        self.assertEqual(excluded['excluded_requirements'][0]['review'], {'status': 'uncertain', 'excerpt': None, 'automatic_status': 'matched'})
        self.assertNotIn(group['id'], [advice['id'] for advice in excluded['recommendations']])
        self.assertEqual(self.analyze({**payload, 'review': review, 'excluded': []}), reviewed)

    def test_confirmation_supports_uploaded_document(self):
        excerpt = 'PBI Desktop pour publier le tableau des ventes'
        document = docx_bytes(f'J’ai utilisé {excerpt}.', 'Analyse de données et automatisation de rapports.')
        payload = {
            'file': {'name': 'cv.docx', 'content_base64': b64encode(document).decode('ascii')},
            'offer_text': 'Prérequis : Power BI.',
            'review': [{'id': 'power_bi', 'status': 'matched', 'excerpt': excerpt}],
        }
        analysis = self.analyze(payload)
        self.assertEqual(analysis['score'], 100)
        self.assertEqual(analysis['requirements'][0]['review']['excerpt'], excerpt)

    def test_confirmation_requires_whole_words_and_accepts_standalone_r(self):
        status, body = self.request('POST', payload={
            'cv_text': 'J’ai étudié une base NoSQL sur un projet universitaire.',
            'offer_text': 'Prérequis : SQL.',
            'review': [{'id': 'sql', 'status': 'matched', 'excerpt': 'SQL'}],
        })
        self.assertEqual(status, 400)
        self.assertTrue(body['error'])

        analysis = self.analyze({
            'cv_text': 'J’ai utilisé R pour analyser les mesures du laboratoire.',
            'offer_text': 'Prérequis : R.',
            'review': [{'id': 'r', 'status': 'matched', 'excerpt': 'R'}],
        })
        self.assertEqual(analysis['score'], 100)
        self.assertEqual(analysis['requirements'][0]['review']['excerpt'], 'R')

    def test_invalid_review_cannot_change_the_score(self):
        payload = {'cv_text': 'Contact : personne@example.test\nProjet universitaire en Python.', 'offer_text': 'Prérequis : Python.'}
        decision = {'id': 'python', 'status': 'matched'}
        cases = (
            None,
            [decision],
            [{**decision, 'excerpt': '   '}],
            [{**decision, 'excerpt': 'P'}],
            [{**decision, 'excerpt': 'Python' * 61}],
            [{**decision, 'excerpt': 'citation inventée'}],
            [{**decision, 'excerpt': 'personne@example.test'}],
            [{'id': 'absent', 'status': 'missing'}],
            [{'id': 'python', 'status': 'invalid'}],
            [{'id': 'python', 'status': 'missing'}, {'id': 'python', 'status': 'uncertain'}],
        )
        for review in cases:
            with self.subTest(review=review):
                status, body = self.request('POST', payload={**payload, 'review': review})
                self.assertEqual(status, 400)
                self.assertTrue(body['error'])
