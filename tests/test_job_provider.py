import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from skillmatch.job_provider import JobProvider, JobProviderError, _NoRedirect


def _http_error(code):
    return HTTPError('https://serpapi.com/search.json?api_key=secret', code, 'private details', {}, io.BytesIO(b''))


class JobProviderTests(unittest.TestCase):
    def test_unconfigured_does_not_send_requests(self):
        with patch.dict(os.environ, {'SERPAPI_API_KEY': '   '}), patch('skillmatch.job_provider.build_opener') as opener:
            provider = JobProvider()
            self.assertFalse(provider.configured)
            with self.assertRaises(JobProviderError) as caught:
                provider.search('data analyst', 'Casablanca')
        self.assertEqual(caught.exception.status, 503)
        opener.return_value.open.assert_not_called()

    def test_search_uses_real_endpoint_and_extracts_job_provenance(self):
        primary = {
            'title': 'Stage analyste données', 'company_name': 'Employeur', 'location': 'Casablanca',
            'via': 'via Portail Emploi', 'job_id': 'source-1', 'description': 'Missions\r\n\tAnalyse de données.\x00',
            'detected_extensions': {'posted_at': 'Il y a 2 jours'},
            'apply_options': [
                {'link': 'javascript:alert(1)'}, {'link': 'https://127.0.0.1/jobs/1'},
                {'title': 'Portail Emploi', 'link': 'https://carrieres.example/jobs/1?a=1&b=2'},
            ],
        }
        second = {
            'job_title': 'Développeur Python', 'job_id': 'source-2', 'source_link': 'https://carrieres.example/jobs/2',
        }
        payload = {
            'search_metadata': {'status': 'Success'},
            'jobs_results': [primary, {**primary, 'job_id': 'duplicate-link'}, second, second, {'location': 'Rabat'}],
        }
        with (
            patch.dict(os.environ, {'SERPAPI_API_KEY': 'secret'}),
            patch('skillmatch.job_provider.build_opener') as build_opener,
        ):
            build_opener.return_value.open.return_value = io.BytesIO(json.dumps(payload).encode('utf-8'))
            jobs = JobProvider().search('analyse de données & Python', 'Casablanca, Maroc')
        request = build_opener.return_value.open.call_args.args[0]
        uri = urlsplit(request.full_url)
        self.assertEqual((uri.scheme, uri.hostname, uri.path), ('https', 'serpapi.com', '/search.json'))
        self.assertEqual(parse_qs(uri.query), {
            'engine': ['google_jobs'], 'q': ['analyse de données & Python Casablanca, Maroc'],
            'hl': ['fr'], 'gl': ['ma'], 'no_cache': ['true'], 'api_key': ['secret'],
        })
        self.assertEqual(build_opener.return_value.open.call_args.kwargs['timeout'], 12)
        self.assertEqual([job['title'] for job in jobs], ['Stage analyste données', 'Développeur Python'])
        self.assertEqual(jobs[0]['source'], 'Portail Emploi')
        self.assertEqual(jobs[0]['posted'], 'Il y a 2 jours')
        self.assertEqual(jobs[0]['location'], 'Casablanca')
        self.assertEqual(jobs[0]['description'], 'Missions\nAnalyse de données.')
        self.assertEqual(jobs[0]['apply_url'], 'https://carrieres.example/jobs/1?a=1&b=2')
        self.assertEqual(jobs[1]['description'], '')
        self.assertEqual(jobs[1]['apply_url'], 'https://carrieres.example/jobs/2')
        self.assertTrue(all(len(job['id']) == 32 for job in jobs))

    def test_does_not_follow_redirects(self):
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, 'Moved', {}, 'https://other.example'))

    def test_distinguishes_documented_empty_result_from_invalid_response(self):
        responses = (
            (b'{"search_metadata":{"status":"Success"},"error":"No results"}', []),
            (b'{"search_metadata":{"status":"Error"},"error":"secret"}', 502),
            (b'{"unrelated": []}', 502),
            (b'not json', 502),
            (b'x' * (2 * 1024 * 1024 + 1), 502),
        )
        for body, expected in responses:
            with (
                self.subTest(expected=expected),
                patch.dict(os.environ, {'SERPAPI_API_KEY': 'secret'}),
                patch('skillmatch.job_provider.build_opener') as opener,
            ):
                opener.return_value.open.return_value = io.BytesIO(body)
                provider = JobProvider()
                if isinstance(expected, list):
                    self.assertEqual(provider.search('analyste', 'Rabat'), expected)
                else:
                    with self.assertRaises(JobProviderError) as caught:
                        provider.search('analyste', 'Rabat')
                    self.assertEqual(caught.exception.status, expected)
                    self.assertNotIn('secret', str(caught.exception))

    def test_maps_network_and_quota_errors_without_leaking_key(self):
        cases = (
            (_http_error(401), 503), (_http_error(403), 503), (_http_error(429), 429),
            (_http_error(503), 502), (_http_error(302), 502), (TimeoutError('secret'), 504),
            (URLError(TimeoutError('secret')), 504), (URLError('secret'), 502),
        )
        for failure, status in cases:
            with (
                self.subTest(expected_status=status),
                patch.dict(os.environ, {'SERPAPI_API_KEY': 'secret'}),
                patch('skillmatch.job_provider.build_opener') as opener,
            ):
                opener.return_value.open.side_effect = failure
                with self.assertRaises(JobProviderError) as caught:
                    JobProvider().search('analyste', 'Rabat')
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn('secret', str(caught.exception))
