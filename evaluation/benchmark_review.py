"""Mesure le recalcul avec et sans réutilisation sur une même API locale."""

import argparse
import http.client
import json
import math
import statistics
import time
from pathlib import Path
from urllib.parse import urlsplit


def _request(connection, method, path, payload=None):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    headers = {'Content-Type': 'application/json'} if body is not None else {}
    started = time.perf_counter()
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    data = json.loads(response.read())
    elapsed_ms = (time.perf_counter() - started) * 1000
    if response.status != 200:
        raise RuntimeError(f'HTTP {response.status}: {data.get("error", "échec du test")}')
    return data, elapsed_ms


def _summary(samples):
    ordered = sorted(samples)
    return {
        'requests': len(ordered),
        'p50_ms': round(statistics.median(ordered), 3),
        'p95_ms': round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
    }


def benchmark(url, repetitions):
    parsed = urlsplit(url)
    if parsed.scheme != 'http' or parsed.hostname not in {'127.0.0.1', 'localhost'} or parsed.path not in ('', '/'):
        raise ValueError('Indiquez une adresse HTTP de boucle locale, sans chemin.')
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=30)
    try:
        demo, _ = _request(connection, 'GET', '/api/demo?scenario=verification')
        initial, _ = _request(connection, 'POST', '/api/analyze', {**demo, 'reuse_analysis': True})
        token = initial.get('context_token')
        state = initial['analysis'].get('semantic', {}).get('state', 'disabled')
        if not token or state != 'ready':
            raise RuntimeError('Démarrez FastAPI avec MiniLM actif, attendez son chargement et relancez la mesure.')
        budget = next(item for item in initial['analysis']['requirements'] if item['id'] == 'gestion_budget')
        correction = {'id': budget['id'], 'status': 'matched', 'excerpt': budget['semantic_hint']['excerpt']}
        scenarios = {
            'exclusion_avec_recherche_semantique': {'excluded': ['power_bi']},
            'confirmation_avec_extrait': {'review': [correction]},
        }
        result = {'model': 'paraphrase-multilingual-MiniLM-L12-v2', 'scenarios': {}}
        for name, adjustments in scenarios.items():
            payloads = {'documents': {**demo, **adjustments}, 'contexte': {'context_token': token, **adjustments}}
            timings = {key: [] for key in payloads}
            for repeat in range(repetitions + 4):
                sequence = list(payloads) if repeat % 2 == 0 else list(reversed(payloads))
                responses = {}
                for mode in sequence:
                    responses[mode], duration = _request(connection, 'POST', '/api/analyze', payloads[mode])
                    if repeat >= 4:
                        timings[mode].append(duration)
                if responses['documents'] != responses['contexte']:
                    raise RuntimeError(f'Le recalcul a divergé pour le scénario {name}.')
            result['scenarios'][name] = {
                **{key: _summary(samples) for key, samples in timings.items()},
                'identical_responses': True,
                'score': responses['documents']['analysis']['score'],
            }
        return result
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8768/')
    parser.add_argument('--repeats', type=int, default=30)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.repeats < 5:
        parser.error('--repeats doit être au moins égal à 5')
    result = json.dumps(benchmark(args.url, args.repeats), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(result, encoding='utf-8')
    else:
        print(result, end='')


if __name__ == '__main__':
    main()
