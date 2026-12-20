"""Mesure le partage de l’analyse du CV pour cinq offres fictives."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median, quantiles
from time import perf_counter

from skillmatch.engine import analyze, analyze_many


DIRECTORY = Path(__file__).resolve().parent
CORPORA = ('alternatives_fr.json', 'challenge_fr.json', 'reserve_fr.json', 'confirmation_fr.json', 'corpus.json')
OFFERS_PER_CV = 5
WARMUP = 8


def load_cases():
    cases = {}
    hashes = {}
    for name in CORPORA:
        raw = (DIRECTORY / name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        cases[name] = json.loads(raw)['cases']
    return cases, hashes


def check_parity(corpora):
    comparisons = 0
    for name, cases in corpora.items():
        for index, case in enumerate(cases):
            cv = case['cv']
            offers = [cases[(index + offset) % len(cases)]['offer'] for offset in (0, 3, 5, 7, 8)]
            if analyze_many(cv, offers) != [analyze(cv, offer) for offer in offers]:
                raise AssertionError(f"Réponse groupée différente pour {name} / {case['id']}.")
            comparisons += len(offers)
    return comparisons


def benchmark(repeats):
    corpora, hashes = load_cases()
    cases = corpora['alternatives_fr.json'][:OFFERS_PER_CV]
    cv = '\n\n'.join(case['cv'] for case in cases)
    offers = [case['offer'] for case in cases]

    def independent():
        return [analyze(cv, offer) for offer in offers]

    def grouped():
        return analyze_many(cv, offers)

    assert independent() == grouped(), 'Le scénario chronométré doit produire le même bilan.'
    methods = [('individual', independent), ('batch', grouped)]
    elapsed = {name: [] for name, _ in methods}
    for _ in range(WARMUP):
        independent()
        grouped()
    for turn in range(repeats):
        order = methods if turn % 2 == 0 else reversed(methods)
        for name, method in order:
            start = perf_counter()
            method()
            elapsed[name].append((perf_counter() - start) * 1000)

    return {
        'environment': {'python': platform.python_version(), 'platform': platform.system(), 'machine': platform.machine()},
        'fixtures_sha256': hashes,
        'parity': {'cv_count': sum(len(cases) for cases in corpora.values()),
                   'offer_results_equal': check_parity(corpora)},
        'timing_scenario': {'corpus': 'alternatives_fr.json', 'cases': [case['id'] for case in cases],
                            'cv_chars': len(cv), 'offers': len(offers), 'warmup': WARMUP,
                            'repetitions_per_method': repeats, 'scope': 'engine_only'},
        'timings': {
            name: {'p50_ms': round(median(samples), 3),
                   'p95_ms': round(quantiles(samples, n=20, method='inclusive')[-1], 3)}
            for name, samples in elapsed.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=200, help='Nombre de mesures chronométrées par méthode.')
    parser.add_argument('--output', type=Path, help='Chemin facultatif du JSON de résultats.')
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error('Effectuez au moins deux répétitions.')
    payload = json.dumps(benchmark(args.repeats), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(payload, encoding='utf-8')
        print(f'Mesures écrites dans {args.output}')
    else:
        print(payload, end='')


if __name__ == '__main__':
    main()
