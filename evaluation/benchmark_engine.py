"""Compare le moteur v4 au moteur de l’archive v3, sur les mêmes paires."""

import argparse
import json
import random
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from importlib import import_module
import sys

from skillmatch.engine import analyze

from .benchmark_review import _summary
from .compare_v3 import ALTERNATIVES_PATH, CORPORA, DIRECTORY, read_json


def benchmark(repeats):
    cases = [case for name in CORPORA.values() for case in read_json(DIRECTORY / name)['cases']]
    cases.extend(read_json(ALTERNATIVES_PATH)['cases'])
    package = 'skillmatch_v3_reference'
    with TemporaryDirectory(prefix='skillmatch-engine-v3-') as temporary:
        folder = Path(temporary)
        target = folder / package
        target.mkdir()
        with ZipFile(DIRECTORY / 'skillmatch_v3_reference.zip') as archive:
            for name in archive.namelist():
                path = Path(name)
                if len(path.parts) == 2 and path.parts[0] == 'skillmatch' and path.suffix in {'.py', '.json'}:
                    (target / path.name).write_bytes(archive.read(name))
        sys.path.insert(0, str(folder))
        try:
            baseline = import_module(f'{package}.engine').analyze
        finally:
            sys.path.pop(0)
        engines = {'baseline_v3': baseline, 'current': analyze}
        changed = []
        for case in cases:
            left, right = (engine(case['cv'], case['offer']) for engine in engines.values())
            if left != right:
                changed.append({'case': case['id'], 'score_v3': left['score'], 'score_current': right['score']})
        samples = {name: [] for name in engines}
        rng = random.Random(141)
        for round_number in range(repeats):
            rng.shuffle(cases)
            for case_index, case in enumerate(cases):
                order = list(engines) if (round_number + case_index) % 2 == 0 else list(reversed(engines))
                for name in order:
                    start = time.perf_counter()
                    engines[name](case['cv'], case['offer'])
                    samples[name].append((time.perf_counter() - start) * 1000)
        return {'pairs': len(cases), 'changed_results': changed,
                **{name: _summary(timings) for name, timings in samples.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=20)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error('--repeats doit être positif')
    output = json.dumps(benchmark(args.repeats), indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.write_text(output, encoding='utf-8')
    else:
        print(output, end='')


if __name__ == '__main__':
    main()
