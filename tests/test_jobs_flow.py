from base64 import b64encode
import json
from threading import Thread
import unittest
from unittest.mock import patch

from skillmatch.jobs import JobSearch, JobSelectionExpired
from skillmatch.server import SkillMatchServer
from tests import test_asgi, test_server
from tests.test_documents import docx_bytes


ANNOUNCEMENT = {
    'id': 'test-job-1', 'title': 'Analyste junior', 'company': 'Entreprise fictive de test',
    'location': 'Casablanca', 'source': 'Greenhouse', 'posted': None,
    'description': 'Prérequis : Python et SQL obligatoires.',
    'apply_url': 'https://jobs.example.test/posting',
}


class UnconfiguredProvider:
    configured = False


class JobFlowTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SkillMatchServer(0, job_search=JobSearch(UnconfiguredProvider()))
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        self.transports = {'legacy': self.legacy_request}
        if test_asgi.HAS_API:
            self.app = test_asgi.create_app(job_search=JobSearch(UnconfiguredProvider()))
            self.transports['fastapi'] = self.asgi_request

    async def legacy_request(self, path, payload):
        status, headers, body = test_server.ServerTests.request(self, 'POST', path, payload)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        return status, json.loads(body)

    async def asgi_request(self, path, payload):
        status, headers, body, _ = await test_asgi.AsgiTests.request(self, 'POST', path, payload=payload)
        self.assertEqual(headers[b'cache-control'], b'no-store')
        return status, json.loads(body)

    async def test_search_then_compare_does_not_send_cv_to_the_provider(self):
        file = {'name': 'cv.docx', 'content_base64': b64encode(docx_bytes('Projets : Python et SQL.')).decode('ascii')}
        for label, request in self.transports.items():
            with self.subTest(transport=label), patch('skillmatch.jobs.search_direct', return_value=[ANNOUNCEMENT]) as search:
                search_args = {'query': 'Analyste', 'location': 'Casablanca, Maroc'}
                status, result = await request('/api/jobs/search', search_args)
                self.assertEqual(status, 200, result)
                token = result['jobs'][0]['token']
                status, match = await request('/api/jobs/match', {'file': file, 'job_tokens': [token]})
                self.assertEqual(status, 200, match)
                self.assertEqual(match['results'][0]['analysis']['score'], 100)
                self.assertEqual(match['results'][0]['job']['apply_url'], ANNOUNCEMENT['apply_url'])
                self.assertNotIn('token', match['results'][0]['job'])
                search.assert_called_once_with('Analyste', 'Casablanca, Maroc')

    async def test_rejects_modified_or_duplicate_tokens_and_manual_text(self):
        for label, request in self.transports.items():
            with self.subTest(transport=label), patch('skillmatch.jobs.search_direct', return_value=[ANNOUNCEMENT]):
                _, response = await request('/api/jobs/search', {'query': 'Analyste', 'location': 'Casablanca'})
                token = response['jobs'][0]['token']
                base = {'cv_text': 'Projets : Python et SQL.'}
                forged = token.rsplit('.', 1)[0] + '.forged'
                for payload, expected in (({'job_tokens': [forged]}, 410), ({'job_tokens': [token, token]}, 400),
                                          ({'job_tokens': [token], 'offer_text': 'Python requis'}, 400)):
                    status, result = await request('/api/jobs/match', {**base, **payload})
                    self.assertEqual(status, expected, result)

    async def test_suggestions_from_file_or_text_stay_local_and_validate_the_input(self):
        cv = 'Compétences : Python et SQL.'
        file = {'name': 'cv.docx', 'content_base64': b64encode(docx_bytes(cv)).decode('ascii')}
        for label, request in self.transports.items():
            with self.subTest(transport=label), patch('skillmatch.jobs.search_direct') as provider:
                for payload in ({'file': file}, {'cv_text': cv}):
                    status, result = await request('/api/jobs/suggestions', payload)
                    self.assertEqual(status, 200, result)
                    self.assertEqual(result, {'suggestions': ['Python', 'SQL'], 'warnings': []})
                for payload in ({}, {'cv_text': ' '}, {'cv_text': cv, 'file': file},
                                {'cv_text': cv, 'location': 'Casablanca'},
                                {'file': {'name': 'cv.docx', 'content_base64': '?'}}):
                    status, result = await request('/api/jobs/suggestions', payload)
                    self.assertEqual(status, 400, result)
                provider.assert_not_called()

    async def test_empty_search_keeps_partial_board_coverage_on_both_transports(self):
        from skillmatch import job_boards

        def fetch(board):
            if board[1] == 'nuitee':
                return []
            raise TimeoutError

        for label, request in self.transports.items():
            with self.subTest(transport=label), patch.object(job_boards, '_fetch_board', side_effect=fetch):
                status, result = await request('/api/jobs/search', {'query': 'Python', 'location': 'Rabat'})
                self.assertEqual(status, 200, result)
                self.assertEqual(result['jobs'], [])
                self.assertEqual(result['source_coverage'], {'responded': 1, 'total': len(job_boards._BOARDS)})

    async def test_secrets_and_expired_selections_do_not_cross_processes(self):
        first = JobSearch(UnconfiguredProvider())
        second = JobSearch(UnconfiguredProvider())
        token = first._encode(ANNOUNCEMENT, 1)
        with self.assertRaisesRegex(JobSelectionExpired, 'expiré'):
            first.selected_jobs([token])
        fresh = first._encode(ANNOUNCEMENT, 4_000_000_000)
        with self.assertRaisesRegex(JobSelectionExpired, 'expiré'):
            second.selected_jobs([fresh])
