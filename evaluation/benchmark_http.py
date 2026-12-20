"""Mesure de charge HTTP locale sur des paires CV–offre fictives."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from ipaddress import ip_address
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit


DIRECTORY = Path(__file__).resolve().parent
CORPORA = ('alternatives_fr.json', 'challenge_fr.json', 'confirmation_fr.json')
HEADERS = {'Content-Type': 'application/json; charset=utf-8', 'Accept': 'application/json'}


@dataclass(frozen=True)
class Endpoint:
    url: str
    host: str
    port: int
    path: str

    def connection(self, timeout):
        return HTTPConnection(self.host, self.port, timeout=timeout)


def endpoint(value):
    try:
        url = urlsplit(value)
        host = url.hostname or ''
        port = url.port or 80
        is_loopback = host == 'localhost' or ip_address(host).is_loopback
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Adresse locale HTTP invalide.') from exc
    if url.scheme != 'http' or not is_loopback or url.username is not None or url.password is not None or url.fragment:
        raise argparse.ArgumentTypeError('Utilisez une URL HTTP de boucle locale, sans identifiants ni fragment.')
    path = url.path if url.path not in ('', '/') else '/api/analyze'
    if url.query:
        path += '?' + url.query
    return Endpoint(value, '127.0.0.1' if host == 'localhost' else host, port, path)


@dataclass(frozen=True)
class Sample:
    elapsed_ms: float
    error: str | None
    analysis: dict | None


def encode(case, marker=None):
    cv = case['cv']
    if marker is not None:
        cv += f'\n\nRéférence synthétique du test {marker}.'
    return json.dumps({'cv_text': cv, 'offer_text': case['offer']}, ensure_ascii=False).encode('utf-8')


def project(payload):
    analysis = payload['analysis']
    score = analysis['score']
    if score is not None and (type(score) is not int or not 0 <= score <= 100):
        raise ValueError('score')
    statuses = None
    if 'requirements' in analysis:
        statuses = sorted(
            (row['id'], row['status'], sorted((item['id'], item['status']) for item in row.get('alternatives', [])))
            for row in analysis['requirements']
        )
    return {
        'score': score,
        'earned_weight': analysis.get('earned_weight'),
        'total_weight': analysis.get('total_weight'),
        'statuses': statuses,
    }


def exchange(target, connection, body):
    start = perf_counter()
    analysis = None
    error = None
    try:
        connection.request('POST', target.path, body, HEADERS)
        response = connection.getresponse()
        response_body = response.read()
        if response.status != 200:
            error = f'http_{response.status}'
        else:
            analysis = project(json.loads(response_body))
    except TimeoutError:
        error = 'timeout'
        connection.close()
    except (OSError, HTTPException):
        error = 'connection'
        connection.close()
    except (ValueError, TypeError, KeyError):
        error = 'invalid_response'
    return Sample((perf_counter() - start) * 1000, error, analysis)


def sequential(target, payloads, timeout):
    connection = target.connection(timeout)
    try:
        return [exchange(target, connection, body) for body in payloads]
    finally:
        connection.close()


def quality(endpoints, cases, timeout):
    bodies = [encode(case) for case in cases]
    results = {label: sequential(target, bodies, timeout) for label, target in endpoints.items()}
    differences = []
    score_pairs = status_pairs = equal_scores = equal_statuses = 0
    for case, reference, candidate in zip(cases, results['baseline'], results['candidate'], strict=True):
        if reference.error or candidate.error:
            differences.append({'case': case['id'], 'errors': {'baseline': reference.error, 'candidate': candidate.error}})
            continue
        score_pairs += 1
        baseline_analysis, candidate_analysis = reference.analysis, candidate.analysis
        equal_scores += baseline_analysis['score'] == candidate_analysis['score']
        if baseline_analysis['statuses'] is not None and candidate_analysis['statuses'] is not None:
            status_pairs += 1
            equal_statuses += baseline_analysis['statuses'] == candidate_analysis['statuses']
        if baseline_analysis != candidate_analysis:
            differences.append({'case': case['id'], 'baseline': baseline_analysis, 'candidate': candidate_analysis})
    return {
        'cases': len(cases),
        'comparable_scores': score_pairs,
        'equal_scores': equal_scores,
        'comparable_status_lists': status_pairs,
        'equal_status_lists': equal_statuses,
        'differences': differences,
    }


def timed_round(target, payloads, concurrency, timeout):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        start = perf_counter()
        futures = [pool.submit(sequential, target, payloads[index::concurrency], timeout) for index in range(concurrency)]
        samples = [sample for future in futures for sample in future.result()]
        wall_seconds = perf_counter() - start
    return samples, wall_seconds


def summarize(rounds):
    latencies = sorted(sample.elapsed_ms for samples, _ in rounds for sample in samples if sample.error is None)
    errors = Counter(sample.error for samples, _ in rounds for sample in samples if sample.error)
    attempts = len(latencies) + sum(errors.values())
    wall_seconds = sum(duration for _, duration in rounds)
    return {
        'requests': attempts,
        'successes': len(latencies),
        'errors': dict(sorted(errors.items())),
        'error_rate_percent': round(100 * sum(errors.values()) / attempts, 3),
        'p50_ms': round(median(latencies), 3) if latencies else None,
        'p95_ms': round(latencies[ceil(.95 * len(latencies)) - 1], 3) if latencies else None,
        'successful_requests_per_second': round(len(latencies) / wall_seconds, 2),
        'round_seconds': [round(duration, 4) for _, duration in rounds],
    }


def measure(endpoints, cases, args):
    scenarios = []
    for mode in args.mode:
        for concurrency in args.concurrency:
            measurements = {label: [] for label in endpoints}
            warmup = [encode(cases[index % len(cases)], f'echauffement-{mode}-{concurrency}-{index}')
                      for index in range(args.warmup)]
            for target in endpoints.values():
                sequential(target, warmup, args.timeout)
            for round_index in range(args.rounds):
                workload = [encode(cases[index % len(cases)], f'{concurrency}-{round_index}-{index}' if mode == 'unique' else None)
                            for index in range(args.requests)]
                ordered = tuple(endpoints) if round_index % 2 == 0 else tuple(reversed(endpoints))
                for label in ordered:
                    measurements[label].append(timed_round(endpoints[label], workload, concurrency, args.timeout))
            scenarios.append({'mode': mode, 'concurrency': concurrency,
                              'baseline': summarize(measurements['baseline']), 'candidate': summarize(measurements['candidate'])})
    return scenarios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=endpoint, required=True, help='URL de l’analyse HTTP de référence.')
    parser.add_argument('--candidate', type=endpoint, required=True, help='URL de l’analyse HTTP à mesurer.')
    parser.add_argument('--requests', type=int, default=120, help='Requêtes mesurées par scénario et par tour.')
    parser.add_argument('--concurrency', type=int, nargs='+', default=[1, 4, 8], help='Nombres de clients simultanés.')
    parser.add_argument('--mode', choices=('unique', 'repeat'), nargs='+', default=['unique', 'repeat'])
    parser.add_argument('--rounds', type=int, default=3, help='Nombre de tours par scénario et par version.')
    parser.add_argument('--warmup', type=int, default=8, help='Requêtes d’échauffement non mesurées par scénario et par version.')
    parser.add_argument('--timeout', type=float, default=4.0, help='Délai réseau maximal en secondes.')
    parser.add_argument('--output', type=Path, help='Chemin facultatif du JSON de résultats.')
    args = parser.parse_args()
    if (args.requests < 1 or args.rounds < 1 or args.warmup < 0 or not 0 < args.timeout <= 60
            or any(not 1 <= value <= min(64, args.requests) for value in args.concurrency)
            or len(set(args.concurrency)) != len(args.concurrency) or len(set(args.mode)) != len(args.mode)):
        parser.error('Vérifiez le volume, les délais, les tours et les scénarios de concurrence.')
    endpoints = {'baseline': args.baseline, 'candidate': args.candidate}
    cases = []
    sources = {}
    for name in CORPORA:
        raw = (DIRECTORY / name).read_bytes()
        fixture = json.loads(raw)['cases']
        cases.extend(fixture)
        sources[name] = {'pairs': len(fixture), 'sha256': sha256(raw).hexdigest()}
    report = {
        'endpoints': {label: target.url for label, target in endpoints.items()},
        'environment': {'python': platform.python_version(), 'platform': platform.system(), 'machine': platform.machine()},
        'fixtures': sources,
        'configuration': {'requests_per_round': args.requests, 'rounds': args.rounds, 'warmup_per_scenario': args.warmup,
                          'timeout_seconds': args.timeout, 'connections': 'one_reusable_per_worker'},
        'quality': quality(endpoints, cases, args.timeout),
        'performance': measure(endpoints, cases, args),
    }
    result = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(result, encoding='utf-8')
        print(f'Mesures écrites dans {args.output}')
    else:
        print(result, end='')


if __name__ == '__main__':
    main()
