"""Compare les alternatives et les corpus de régression de SkillMatch IA v2 et v3."""

import argparse
from hashlib import sha256
from importlib import import_module, util
import json
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from skillmatch.engine import analyze

from .compare_releases import CORPORA, CURRENT_PACKAGE, assess
from .run import DIRECTORY, PRIORITY_WEIGHTS, coverage, read_json, validate_cases


REFERENCE_FILES = ('__init__.py', 'catalog.json', 'documents.py', 'engine.py', 'open_requirements.py', 'semantics.py')
REFERENCE_PACKAGE = 'skillmatch_v2_reference'
ALTERNATIVES_PATH = DIRECTORY / 'alternatives_fr.json'


def reference_engine(folder):
    with ZipFile(DIRECTORY / 'skillmatch_v2_reference.zip') as archive:
        for name in REFERENCE_FILES:
            (folder / name).write_bytes(archive.read(f'skillmatch/{name}'))

    spec = util.spec_from_file_location(
        REFERENCE_PACKAGE, folder / '__init__.py', submodule_search_locations=[str(folder)]
    )
    package = util.module_from_spec(spec)
    sys.modules[REFERENCE_PACKAGE] = package
    spec.loader.exec_module(package)
    return import_module(f'{REFERENCE_PACKAGE}.engine').analyze


def alternatives_key(identifiers):
    return 'one_of:' + '|'.join(sorted(identifiers))


def validate_alternatives(cases):
    if not cases or len({case['id'] for case in cases}) != len(cases):
        raise ValueError('Le corpus d’alternatives doit contenir des identifiants de cas uniques.')
    for case in cases:
        expected_options = case['options']
        expected_criteria = case['requirements']
        group_keys = {key for key in expected_criteria if key.startswith('one_of:')}
        if group_keys != set(expected_options):
            raise ValueError(f"Groupes incohérents dans {case['id']}.")
        for key, options in expected_options.items():
            states = set(options.values())
            group_status = next(state for state in ('matched', 'uncertain', 'missing') if state in states)
            if key != alternatives_key(options) or len(options) < 2 or group_status != expected_criteria[key][1]:
                raise ValueError(f"Options incohérentes dans {case['id']}.")
        if case['score'] != coverage(expected_criteria):
            raise ValueError(f"Score annoté incohérent dans {case['id']}.")


def project_alternatives(result):
    criteria = {}
    options = {}
    for row in result['requirements']:
        identifier = row['id']
        if alternatives := row.get('alternatives'):
            status_by_id = {option['id']: option['status'] for option in alternatives}
            identifier = alternatives_key(status_by_id)
            options[identifier] = status_by_id
        criteria[identifier] = [row['priority'], row['status']]
    return criteria, options


def assess_alternatives(cases, engine):
    reports = []
    errors = []
    for case in cases:
        result = engine(case['cv'], case['offer'])
        criteria, options = project_alternatives(result)
        expected_options = case['options']
        predicted_score = result['score']
        expected_weight = sum(PRIORITY_WEIGHTS[priority] for priority, _ in case['requirements'].values())
        if predicted_score is not None:
            errors.append(abs(predicted_score - case['score']))
        reports.append({
            'id': case['id'],
            'score': predicted_score,
            'score_correct': predicted_score == case['score'],
            'total_weight': result['total_weight'],
            'weight_correct': result['total_weight'] == expected_weight,
            'criteria_correct': criteria == case['requirements'] and len(criteria) == len(result['requirements']),
            'detected_expected_groups': len(options.keys() & expected_options.keys()),
            'unexpected_groups': len(options.keys() - expected_options.keys()),
            'correct_option_statuses': sum(
                options.get(group_id, {}).get(option_id) == state
                for group_id, group_options in expected_options.items()
                for option_id, state in group_options.items()
            ),
            'requirements': criteria,
            'options': options,
        })
    return {
        'exact_scores': sum(report['score_correct'] for report in reports),
        'exact_weights': sum(report['weight_correct'] for report in reports),
        'exact_criteria_sets': sum(report['criteria_correct'] for report in reports),
        'detected_expected_groups': sum(report['detected_expected_groups'] for report in reports),
        'unexpected_groups': sum(report['unexpected_groups'] for report in reports),
        'correct_option_statuses': sum(report['correct_option_statuses'] for report in reports),
        'score_mae_points': round(mean(errors), 2) if errors else None,
        'comparable_scores': len(errors),
        'cases': reports,
    }


def compare(repeats):
    with TemporaryDirectory(prefix='skillmatch-v2-reference-') as temporary:
        reference_folder = Path(temporary)
        baseline = reference_engine(reference_folder)
        cases = read_json(ALTERNATIVES_PATH)['cases']
        validate_alternatives(cases)
        regression = {}
        for label, filename in CORPORA.items():
            path = DIRECTORY / filename
            original = read_json(path)['cases']
            validate_cases(original)
            regression[label] = {
                'pairs': len(original),
                'sha256': sha256(path.read_bytes()).hexdigest(),
                'baseline_v2': assess(original, baseline, repeats),
                'current': assess(original, analyze, repeats),
            }
        return {
            'baseline_sha256': {name: sha256((reference_folder / name).read_bytes()).hexdigest() for name in REFERENCE_FILES},
            'current_sha256': {
                path.name: sha256(path.read_bytes()).hexdigest()
                for path in sorted(CURRENT_PACKAGE.iterdir())
                if path.is_file() and path.suffix in {'.py', '.json'}
            },
            'repeats_per_regression_pair': repeats,
            'alternatives': {
                'pairs': len(cases),
                'expected_groups': sum(len(case['options']) for case in cases),
                'expected_options': sum(len(options) for case in cases for options in case['options'].values()),
                'sha256': sha256(ALTERNATIVES_PATH.read_bytes()).hexdigest(),
                'baseline_v2': assess_alternatives(cases, baseline),
                'current': assess_alternatives(cases, analyze),
            },
            'regression': regression,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=5, help='Mesures de latence par paire de régression.')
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
