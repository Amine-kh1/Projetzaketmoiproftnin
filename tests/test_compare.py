from base64 import b64decode, b64encode
import json
from threading import Thread
import unittest
from unittest.mock import patch

from skillmatch import engine
from skillmatch.server import SkillMatchServer, extract_cv_file
from tests import test_asgi, test_server
from tests.test_documents import docx_bytes


CV = 'J’ai livré des scripts Python et versionné leur code dans Git. Anglais B1.'
OFFERS = [
    {'title': 'Analyse junior', 'text': 'Prérequis : Python ou R.\nAtout : Git.'},
    {'title': 'Support international', 'text': 'Prérequis : anglais B2 et Excel.'},
    {'title': 'Développement web', 'text': 'Prérequis : HTML/CSS.'},
    {'title': 'Suivi financier', 'text': 'Prérequis : gestion budgétaire.\nAtout : Excel.'},
    {'title': 'Versionnement', 'text': 'Prérequis : Git.'},
]


class CompareTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SkillMatchServer(0)
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        self.transports = {'legacy': self.legacy_request}
        if test_asgi.HAS_API:
            self.app = test_asgi.create_app()
            self.transports['fastapi'] = self.asgi_request

    async def legacy_request(self, path, payload):
        status, headers, body = test_server.ServerTests.request(self, 'POST', path, payload)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        return status, json.loads(body)

    async def asgi_request(self, path, payload):
        status, headers, body, _ = await test_asgi.AsgiTests.request(self, 'POST', path, payload=payload)
        self.assertEqual(headers[b'cache-control'], b'no-store')
        return status, json.loads(body)

    async def test_compare_matches_single_offer_and_keeps_input_order(self):
        entered_offers = [{**OFFERS[0], 'title': '  Analyse  junior\n'}, *OFFERS[1:]]
        for label, request in self.transports.items():
            with self.subTest(transport=label):
                status, batch = await request('/api/compare', {'cv_text': CV, 'offers': entered_offers})
                self.assertEqual(status, 200, batch)
                self.assertEqual(batch['warnings'], [])
                self.assertEqual([row['title'] for row in batch['results']], [offer['title'] for offer in OFFERS])
                for offer, row in zip(OFFERS, batch['results'], strict=True):
                    status, single = await request('/api/analyze', {'cv_text': CV, 'offer_text': offer['text']})
                    self.assertEqual(status, 200, single)
                    self.assertEqual(row['analysis'], single['analysis'])

    async def test_file_is_decoded_and_extracted_once_per_batch(self):
        raw_document = docx_bytes(CV)
        file = {'name': 'candidature.docx', 'content_base64': b64encode(raw_document).decode('ascii')}
        body = {'file': file, 'offers': OFFERS}
        for label, request in self.transports.items():
            with self.subTest(transport=label):
                with (
                    patch('skillmatch.server.extract_cv_file', wraps=extract_cv_file) as extract,
                    patch('skillmatch.server.base64.b64decode', wraps=b64decode) as decode,
                    patch('skillmatch.engine._extract_cv', wraps=engine._extract_cv) as skills,
                ):
                    status, batch = await request('/api/compare', body)
                self.assertEqual(status, 200, batch)
                extract.assert_called_once_with('candidature.docx', raw_document)
                decode.assert_called_once_with(file['content_base64'], validate=True)
                skills.assert_called_once_with(CV)
                self.assertEqual(len(batch['results']), len(OFFERS))
                self.assertEqual(batch['warnings'], [])

    async def test_invalid_input_is_rejected_for_entire_batch(self):
        base = {'cv_text': CV, 'offers': OFFERS}
        cases = {
            'missing offers': {'cv_text': CV},
            'one offer': {**base, 'offers': OFFERS[:1]},
            'too many offers': {**base, 'offers': OFFERS * 2},
            'invalid item': {**base, 'offers': [OFFERS[0], 'Python']},
            'invalid title': {**base, 'offers': [OFFERS[0], {'title': 42, 'text': 'Python.'}]},
            'empty title': {**base, 'offers': [OFFERS[0], {'title': ' \n ', 'text': 'Python.'}]},
            'oversized title': {**base, 'offers': [OFFERS[0], {'title': 'A' * 101, 'text': 'Python.'}]},
            'empty offer': {**base, 'offers': [OFFERS[0], {'title': 'Offre vide', 'text': '   '}]},
            'oversized offer': {**base, 'offers': [OFFERS[0], {'title': 'Offre longue', 'text': 'A' * 30_001}]},
            'empty CV': {**base, 'cv_text': '   '},
            'invalid CV file': {'file': {'name': 'cv.docx', 'content_base64': '???'}, 'offers': OFFERS},
            'conflicting CV sources': {**base, 'file': {'name': 'cv.docx', 'content_base64': '???'}},
            'single-offer review flag': {**base, 'review': []},
        }
        for label, request in self.transports.items():
            for name, payload in cases.items():
                with self.subTest(transport=label, case=name):
                    status, error = await request('/api/compare', payload)
                    self.assertEqual(status, 400, error)
                    self.assertTrue(error['error'])
                    self.assertNotIn('results', error)
