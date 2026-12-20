from gzip import compress
from io import BytesIO
from http.client import IncompleteRead
import json
from threading import Event
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from skillmatch import job_boards
from skillmatch.jobs import JobSearch
from skillmatch.job_provider import JobProviderError


def greenhouse(id, title, city, *, content='', published=None):
    row = {
        'id': id, 'title': title, 'location': {'name': city}, 'content': content,
        'absolute_url': f'https://job-boards.greenhouse.io/nuitee/jobs/{id}',
        'updated_at': '2026-11-14T11:00:00Z',
    }
    if published:
        row['first_published'] = published
    return row


def lever(id, title, locations, **fields):
    return {
        'id': id, 'text': title, 'descriptionPlain': 'Développement de services Python.',
        'categories': {'location': locations[0], 'allLocations': locations},
        'applyUrl': f'https://jobs.lever.co/theodo/{id}/apply', **fields,
    }


class DirectJobBoardTests(unittest.TestCase):
    def test_invalid_application_link_uses_public_posting(self):
        source = 'https://jobs.lever.co/theodo/one'
        posting = lever('one', 'Analyste', ['Rabat'], applyUrl='https://127.0.0.1/link', hostedUrl=source)
        result = self.search('Analyste', 'Rabat', {'https://api.lever.co/v0/postings/theodo?mode=json': [posting]})
        self.assertEqual(result[0]['apply_url'], source)

    def test_slow_feed_does_not_hide_ready_results(self):
        release = Event()
        slow_finished = Event()
        boards = job_boards._BOARDS[:2]
        job = job_boards._posting('Greenhouse', 'Artefact', 'Artefact',
                                  greenhouse(1, 'Développeur Java', 'Casablanca'))

        def fetch(board):
            if board == boards[0]:
                release.wait(3)
                slow_finished.set()
                return []
            return [job]

        try:
            with (patch.object(job_boards, '_SEARCH_TIMEOUT', 0.3), patch.object(job_boards, '_BOARDS', boards),
                  patch.object(job_boards, '_fetch_board', side_effect=fetch)):
                result = job_boards.search_direct('Java', 'Casablanca')
                self.assertEqual(result[0]['company'], 'Artefact')
                self.assertEqual((result.responded, result.total), (1, 2))
                self.assertFalse(slow_finished.is_set())
        finally:
            release.set()

    def search(self, query, city, responses):
        requests = []

        def open_feed(request, timeout):
            requests.append((request, timeout))
            if request.full_url not in responses:
                raise URLError('source temporary failure')
            stream = BytesIO(json.dumps(responses[request.full_url]).encode())
            stream.headers = {}
            return stream

        with patch('skillmatch.job_boards.build_opener') as opener:
            opener.return_value.open.side_effect = open_feed
            jobs = job_boards.search_direct(query, city)
        self.assertEqual(len(requests), len(job_boards._BOARDS))
        for request, timeout in requests:
            self.assertIn(request.host, {'boards-api.greenhouse.io', 'api.lever.co'})
            self.assertEqual(request.get_method(), 'GET')
            self.assertIsNone(request.data)
            self.assertEqual(timeout, 5)
        return jobs

    def test_compressed_public_feeds_keep_the_same_size_limit_after_decompression(self):
        board = job_boards._BOARDS[0]
        small = compress(b'{"jobs":[]}')
        for payload, accepted in ((small, True), (small[:-6], False), (compress(b' ' * 200), False)):
            with self.subTest(accepted=accepted), patch.object(job_boards, '_MAX_FEED_BYTES', 100), \
                    patch.object(job_boards, 'build_opener') as opener:
                stream = BytesIO(payload)
                stream.headers = {'Content-Encoding': 'gzip'}
                opener.return_value.open.return_value = stream
                if accepted:
                    self.assertEqual(job_boards._fetch_board(board), [])
                else:
                    with self.assertRaises(ValueError):
                        job_boards._fetch_board(board)
                sent = opener.return_value.open.call_args.args[0]
                self.assertEqual(sent.get_header('Accept-encoding'), 'gzip')

    def test_exact_city_and_real_source_details(self):
        url = 'https://boards-api.greenhouse.io/v1/boards/nuitee/jobs?content=true'
        releases = [
            greenhouse(1, 'Data Analyst Intern', 'Casablanca',
                       content='&lt;h2&gt;Prérequis&lt;/h2&gt;&lt;ul&gt;&lt;li&gt;SQL et Python&lt;/li&gt;&lt;/ul&gt;'
                               '&lt;script&gt;skip&lt;/script&gt;', published='2026-11-10T10:30:00-05:00'),
            greenhouse(2, 'Data Analyst Intern', 'Rabat, Morocco'),
            greenhouse(3, 'Data Analyst Intern', 'Remote (Europe)'),
            greenhouse(4, 'Chargé de compte', 'Casablanca', content='Support des projets data'),
            greenhouse(5, 'Data Analyst Intern', 'Casablanca', content='Autre poste'),
        ]
        jobs = self.search('Stage data analyst', 'Casablanca, Maroc', {url: {'jobs': releases}})
        self.assertEqual([job['id'] for job in jobs], ['greenhouse:nuitee:1', 'greenhouse:nuitee:5'])
        self.assertEqual(jobs[0], {
            'id': 'greenhouse:nuitee:1', 'title': 'Data Analyst Intern', 'company': 'Nuitée',
            'location': 'Casablanca', 'source': 'Greenhouse', 'posted': '2026-11-10',
            'description': 'Prérequis\n• SQL et Python',
            'apply_url': 'https://job-boards.greenhouse.io/nuitee/jobs/1',
        })
        self.assertIsNone(jobs[1]['posted'])

    def test_duplicate_publication_with_distinct_ids_keeps_one_link_and_other_descriptions(self):
        url = 'https://boards-api.greenhouse.io/v1/boards/Artefact/jobs?content=true'
        postings = [
            greenhouse(1, 'AI Architect', 'Casablanca', content='Python et SQL', published='2026-12-01'),
            greenhouse(2, 'AI Architect', 'Casablanca', content='Python et SQL', published='2026-12-02'),
            greenhouse(3, 'AI Architect', 'Casablanca', content='Git et Java'),
            greenhouse(4, 'AI Architect', 'Rabat', content='Python et SQL'),
        ]
        jobs = self.search('AI Architect', 'Maroc', {url: {'jobs': postings}})
        self.assertEqual([item['id'] for item in jobs], [
            'greenhouse:artefact:2', 'greenhouse:artefact:3', 'greenhouse:artefact:4',
        ])

    def test_country_includes_cities_and_lever_secondary_locations(self):
        url = 'https://api.lever.co/v0/postings/theodo?mode=json'
        job = lever('one', 'Software Engineer Python', ['Paris', 'Rabat'], createdAt=1700000000000,
                    lists=[{'text': 'Prérequis', 'content': '<li>Anglais B2</li>'}])
        unrelated = lever('two', 'Software Engineer Python', ['Remote (Europe)'])
        jobs = self.search('Ingénieur Python', 'Maroc', {url: [job, unrelated]})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]['id'], 'lever:theodo:one')
        self.assertEqual(jobs[0]['location'], 'Rabat')
        self.assertIsNone(jobs[0]['posted'])
        self.assertIn('Prérequis\n• Anglais B2', jobs[0]['description'])

    def test_new_boards_support_bilingual_language_and_sales_queries(self):
        feeds = {
            'https://api.lever.co/v0/postings/rws?mode=json': [
                lever('a', 'Arabic and French language specialist', ['Casablanca']),
            ],
            'https://api.lever.co/v0/postings/aleph?mode=json': [
                lever('b', 'Sales and marketing lead', ['Casablanca']),
            ],
        }
        for query, company in [('Arabe français', 'RWS TrainAI'), ('commercial marketing', 'Aleph')]:
            with self.subTest(query=query):
                self.assertEqual([job['company'] for job in self.search(query, 'Casablanca', feeds)], [company])

    def test_suggested_roles_recognize_translated_titles_and_respect_location(self):
        url = 'https://api.lever.co/v0/postings/theodo?mode=json'
        jobs = [
            lever('one', 'Senior Software Engineer', ['Casablanca']),
            lever('two', 'Ingénieure logiciel', ['Casablanca']),
            lever('three', 'Software Engineer', ['Rabat']),
            lever('four', 'Marketing Manager', ['Casablanca']),
        ]
        for query, expected in [('Ingénieur logiciel', ['one', 'two']), ('Responsable marketing', ['four']),
                                ('stage ingénieur logiciel', [])]:
            with self.subTest(query=query):
                results = self.search(query, 'Casablanca', {url: jobs})
                self.assertEqual([job['id'].split(':')[-1] for job in results], expected)

    def test_missing_or_unsafe_link_does_not_hide_source_record(self):
        url = 'https://api.lever.co/v0/postings/theodo?mode=json'
        job = lever('one', 'Développeur Python', ['Casablanca'], applyUrl='javascript:alert(0)')
        jobs = self.search('développeur', 'Casablanca', {url: [job]})
        self.assertEqual(len(jobs), 1)
        self.assertIsNone(jobs[0]['apply_url'])

    def test_all_sources_unavailable_is_distinct_from_empty_results(self):
        with self.assertRaises(job_boards.DirectSearchError):
            self.search('data analyst', 'Casablanca', {})
        url = 'https://boards-api.greenhouse.io/v1/boards/nuitee/jobs?content=true'
        self.assertEqual(self.search('data analyst', 'Casablanca', {url: {'jobs': []}}), [])

    def test_empty_search_reports_only_readable_feeds(self):
        criteria = {'query': 'Java', 'location': 'Casablanca'}
        service = JobSearch(Mock(configured=False))
        boards = job_boards._BOARDS[:3]

        for responses, expected in [([[], [], []], 3), ([[], IncompleteRead(b''), ValueError()], 1)]:
            outcomes = dict(zip(boards, responses))

            def fetch(board):
                result = outcomes[board]
                if isinstance(result, Exception):
                    raise result
                return result

            with (self.subTest(responded=expected), patch.object(job_boards, '_BOARDS', boards),
                  patch.object(job_boards, '_fetch_board', side_effect=fetch) as requests):
                result = service.search(criteria)
                self.assertEqual(result['jobs'], [])
                self.assertEqual(result['source_coverage'], {'responded': expected, 'total': 3})
                self.assertEqual(requests.call_count, 3)

        with patch.object(job_boards, '_fetch_board', side_effect=TimeoutError):
            with self.assertRaises(JobProviderError) as unavailable:
                service.search(criteria)
            self.assertEqual(unavailable.exception.status, 503)

    def test_aggregate_provider_omits_unobservable_source_coverage(self):
        provider = Mock(configured=True)
        provider.search.return_value = []
        result = JobSearch(provider).search({'query': 'Java', 'location': 'Casablanca'})
        self.assertNotIn('source_coverage', result)
        provider.search.assert_called_once_with('Java', 'Casablanca')

    def test_remote_search_with_morocco_does_not_include_remote_europe(self):
        url = 'https://boards-api.greenhouse.io/v1/boards/nuitee/jobs?content=true'
        releases = [
            greenhouse(1, 'Développeur', 'Remote, Morocco', content='Développement Python.'),
            greenhouse(2, 'Développeur', 'Remote (Europe)', content='Développement Python.'),
        ]
        jobs = self.search('Python', 'Remote, Maroc', {url: {'jobs': releases}})
        self.assertEqual([job['id'] for job in jobs], ['greenhouse:nuitee:1'])
