"""Comparer les deux versions sur le corpus de difficulté et le corpus d’origine."""

import argparse
from hashlib import sha256
from importlib import import_module, util
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .run import (
    DIRECTORY, aggregate, analyze, project_analysis, read_json, recommendation_checks, timed_cases,
    validate_cases,
)


REFERENCE_FILES = ('__init__.py', 'catalog.json', 'documents.py', 'engine.py')
REFERENCE_PACKAGE = 'skillmatch_v1_reference'
CORPORA = {
    'challenge': 'challenge_fr.json',
    'reserve': 'reserve_fr.json',
    'confirmation': 'confirmation_fr.json',
    'original': 'corpus.json',
}
CURRENT_PACKAGE = DIRECTORY.parent / 'skillmatch'


def reference_engine(folder):
    """Charge les modules de la première version avec leur propre catalogue."""
    with ZipFile(DIRECTORY / 'skillmatch_v1_reference.zip') as archive:
        for name in REFERENCE_FILES:
            (folder / name).write_bytes(archive.read(f'skillmatch/{name}'))

    spec = util.spec_from_file_location(
        REFERENCE_PACKAGE, folder / '__init__.py', submodule_search_locations=[str(folder)]
    )
    package = util.module_from_spec(spec)
    sys.modules[REFERENCE_PACKAGE] = package
    spec.loader.exec_module(package)
    return import_module(f'{REFERENCE_PACKAGE}.engine').analyze


def assess(cases, engine, repeats):
    outputs, latencies = timed_cases(cases, engine, repeats)
    return {
        **aggregate(cases, [project_analysis(output) for output in outputs], latencies),
        'recommendation_checks': recommendation_checks(cases, outputs),
    }


def compare(repeats):
    with TemporaryDirectory(prefix='skillmatch-reference-') as reference_folder:
        folder = Path(reference_folder)
        baseline = reference_engine(folder)
        evaluations = {}
        for label, filename in CORPORA.items():
            path = DIRECTORY / filename
            corpus = read_json(path)
            cases = corpus['cases']
            validate_cases(cases)
            evaluations[label] = {
                'version': corpus['version'],
                'sha256': sha256(path.read_bytes()).hexdigest(),
                'pairs': len(cases),
                'domains': len({case['domain'] for case in cases}),
                'baseline_v1': assess(cases, baseline, repeats),
                'current': assess(cases, analyze, repeats),
            }
        return {
            'environment': {
                'python': platform.python_version(),
                'platform': platform.system(),
                'architecture': platform.machine(),
                'repeats_per_pair': repeats,
            },
            'baseline_sha256': {name: sha256((folder / name).read_bytes()).hexdigest() for name in REFERENCE_FILES},
            'current_sha256': {
                path.name: sha256(path.read_bytes()).hexdigest()
                for path in sorted(CURRENT_PACKAGE.iterdir())
                if path.is_file() and path.suffix in {'.py', '.json'}
            },
            'evaluations': evaluations,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=10, help='Mesures chronométrées par paire.')
    parser.add_argument('--output', type=Path, help='Chemin facultatif du JSON de résultats.')
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error('--repeats doit être supérieur ou égal à 1')
    payload = json.dumps(compare(args.repeats), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(payload, encoding='utf-8')
        print(f'Comparaison écrite dans {args.output}')
    else:
        print(payload, end='')


if __name__ == '__main__':
    main()
