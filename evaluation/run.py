"""Mesurer le moteur et la référence lexicale sur le corpus annoté."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import platform
import re
from statistics import mean, median
from time import perf_counter
import unicodedata

from skillmatch.engine import analyze


DIRECTORY = Path(__file__).resolve().parent
CATALOG_PATH = DIRECTORY.parent / "skillmatch" / "catalog.json"
PRIORITY_WEIGHTS = {"required": 3, "standard": 2, "preferred": 1}
STATUSES = ("matched", "missing", "uncertain")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_cases(cases):
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Le corpus doit contenir des identifiants uniques.")
    for case in cases:
        cv_skills = case["cv_skills"]
        if not case["cv"].strip() or not case["offer"].strip():
            raise ValueError(f"Texte vide dans {case['id']}.")
        if len(cv_skills) != len(set(cv_skills)):
            raise ValueError(f"Compétence CV répétée dans {case['id']}.")
        for skill, (priority, status) in case["requirements"].items():
            if priority not in PRIORITY_WEIGHTS or status not in STATUSES:
                raise ValueError(f"Annotation invalide dans {case['id']} pour {skill}.")
            if (skill in cv_skills) != (status != "missing"):
                raise ValueError(f"Annotation CV incohérente dans {case['id']} pour {skill}.")


def normalized(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(unaccented.split())


def canonical_patterns():
    catalog = read_json(CATALOG_PATH)
    entries = catalog if isinstance(catalog, list) else catalog["skills"]
    return {
        item["id"]: re.compile(r"(?<!\w)" + re.escape(normalized(item["name"])) + r"(?!\w)")
        for item in entries
    }


def coverage(annotations):
    denominator = sum(PRIORITY_WEIGHTS[priority] for priority, _ in annotations.values())
    if denominator == 0:
        return None
    numerator = sum(PRIORITY_WEIGHTS[priority] for priority, status in annotations.values() if status == "matched")
    return math.floor(100 * numerator / denominator + 0.5)


def lexical_analysis(cv, offer, patterns):
    cv = normalized(cv)
    offer = normalized(offer)
    cv_skills = {key for key, pattern in patterns.items() if pattern.search(cv)}
    requirements = {
        key: ("standard", "matched" if key in cv_skills else "missing")
        for key, pattern in patterns.items()
        if pattern.search(offer)
    }
    return {"cv_skills": cv_skills, "requirements": requirements, "score": coverage(requirements)}


def project_analysis(analysis):
    return {
        "cv_skills": {item["id"] for item in analysis["cv_skills"]},
        "requirements": {item["id"]: (item["priority"], item["status"]) for item in analysis["requirements"]},
        "score": analysis["score"],
    }


def classify(expected, actual):
    return Counter(tp=len(expected & actual), fp=len(actual - expected), fn=len(expected - actual))


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def metrics(counts):
    tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
    }


def describe_cases(cases, outputs):
    return [
        {
            "id": case["id"],
            "cv_missing": sorted(set(case["cv_skills"]) - output["cv_skills"]),
            "cv_extra": sorted(output["cv_skills"] - set(case["cv_skills"])),
            "requirements_missing": sorted(case["requirements"].keys() - output["requirements"].keys()),
            "requirements_extra": sorted(output["requirements"].keys() - case["requirements"].keys()),
            "status_errors": [
                {"id": key, "expected": case["requirements"][key][1], "actual": output["requirements"][key][1]}
                for key in sorted(case["requirements"].keys() & output["requirements"].keys())
                if case["requirements"][key][1] != output["requirements"][key][1]
            ],
            "priority_errors": [
                {"id": key, "expected": case["requirements"][key][0], "actual": output["requirements"][key][0]}
                for key in sorted(case["requirements"].keys() & output["requirements"].keys())
                if case["requirements"][key][0] != output["requirements"][key][0]
            ],
            "reference_score": coverage(case["requirements"]),
            "predicted_score": output["score"],
        }
        for case, output in zip(cases, outputs, strict=True)
    ]


def aggregate(cases, outputs, durations):
    cv_counts = Counter()
    offer_counts = Counter()
    status_counts = {status: Counter() for status in STATUSES}
    confusion = {status: Counter() for status in (*STATUSES, "extra_requirement")}
    total_requirements = 0
    priorities_correct = 0
    errors = []
    missing_scores = 0
    unexpected_scores = 0
    for case, output in zip(cases, outputs, strict=True):
        expected = case["requirements"]
        actual = output["requirements"]
        cv_counts.update(classify(set(case["cv_skills"]), output["cv_skills"]))
        offer_counts.update(classify(expected.keys(), actual.keys()))
        total_requirements += len(expected)
        for status, counts in status_counts.items():
            expected_ids = {key for key, annotation in expected.items() if annotation[1] == status}
            actual_ids = {key for key, annotation in actual.items() if annotation[1] == status}
            counts.update(classify(expected_ids, actual_ids))
        for key, (priority, status) in expected.items():
            actual_priority, actual_status = actual.get(key, (None, "undetected"))
            priorities_correct += priority == actual_priority
            confusion[status][actual_status] += 1
        for key in actual.keys() - expected.keys():
            confusion["extra_requirement"][actual[key][1]] += 1

        reference_score = coverage(expected)
        system_score = output["score"]
        if system_score is not None and reference_score is not None:
            errors.append(system_score - reference_score)
        missing_scores += reference_score is not None and system_score is None
        unexpected_scores += reference_score is None and system_score is not None

    durations_ms = sorted(elapsed * 1000 for elapsed in durations)
    statuses_correct = sum(confusion[status][status] for status in STATUSES)
    return {
        "extraction": {"cv": metrics(cv_counts), "offer": metrics(offer_counts), "combined": metrics(cv_counts + offer_counts)},
        "comparison": {
            "requirements_in_reference": total_requirements,
            "status_correct": statuses_correct,
            "status_agreement": ratio(statuses_correct, total_requirements),
            "priority_correct": priorities_correct,
            "priority_agreement": ratio(priorities_correct, total_requirements),
            "per_status": {status: metrics(counts) for status, counts in status_counts.items()},
            "confusion": {status: dict(counts) for status, counts in confusion.items()},
        },
        "coverage": {
            "comparable": len(errors),
            "exact_scores": sum(error == 0 for error in errors),
            "missing_scores": missing_scores,
            "unexpected_scores": unexpected_scores,
            "mae_points": round(mean(map(abs, errors)), 2) if errors else None,
            "mean_signed_error_points": round(mean(errors), 2) if errors else None,
            "max_abs_error_points": max(map(abs, errors), default=None),
        },
        "latency_ms": {
            "runs": len(durations_ms),
            "p50": round(median(durations_ms), 3),
            "p95": round(durations_ms[math.ceil(len(durations_ms) * 0.95) - 1], 3),
        },
        "cases": describe_cases(cases, outputs),
    }


def evidence_in_document(evidence, document):
    if not evidence:
        return False
    term = normalized(evidence["term"])
    excerpt = normalized(evidence["excerpt"].strip("…"))
    return bool(term and excerpt and term in excerpt and excerpt in normalized(document))


def recommendation_checks(cases, analyses):
    totals = Counter(total=0, structurally_linked=0, grounded_in_reference=0,
                     gap_requirements=0, gap_requirements_with_advice=0)
    discrepancies = []
    for case, analysis in zip(cases, analyses, strict=True):
        requirements = {item["id"]: item for item in analysis["requirements"]}
        gaps = {key for key, (_, status) in case["requirements"].items() if status != "matched"}
        advised = set()
        for advice in analysis["recommendations"]:
            key = advice["id"]
            requirement = requirements.get(key)
            totals["total"] += 1
            linked = bool(
                requirement and advice["status"] == requirement["status"]
                and advice["priority"] == requirement["priority"]
                and advice["title"].strip() and advice["text"].strip()
                and evidence_in_document(requirement["offer_evidence"], case["offer"])
                and (requirement["cv_evidence"] is None or evidence_in_document(requirement["cv_evidence"], case["cv"]))
            )
            expected = case["requirements"].get(key)
            grounded = linked and expected is not None and expected[1] == advice["status"]
            totals["structurally_linked"] += linked
            totals["grounded_in_reference"] += grounded
            if grounded:
                advised.add(key)
            else:
                discrepancies.append({"case": case["id"], "requirement": key, "structurally_linked": linked})
        totals["gap_requirements"] += len(gaps)
        totals["gap_requirements_with_advice"] += len(gaps & advised)
    return {
        **totals,
        "structurally_linked_rate": ratio(totals["structurally_linked"], totals["total"]),
        "grounded_in_reference_rate": ratio(totals["grounded_in_reference"], totals["total"]),
        "reference_gap_advice_rate": ratio(totals["gap_requirements_with_advice"], totals["gap_requirements"]),
        "discrepancies": discrepancies,
    }


def timed_cases(cases, function, repeats):
    outputs = []
    durations = []
    for case in cases:
        function(case["cv"], case["offer"])
        for _ in range(repeats):
            started = perf_counter()
            output = function(case["cv"], case["offer"])
            durations.append(perf_counter() - started)
        outputs.append(output)
    return outputs, durations


def evaluate(corpus, repeats):
    cases = corpus["cases"]
    validate_cases(cases)
    patterns = canonical_patterns()
    analyses, timings = timed_cases(cases, analyze, repeats)
    baseline, baseline_timings = timed_cases(cases, lambda cv, offer: lexical_analysis(cv, offer, patterns), repeats)
    annotated_ids = {key for case in cases for key in (*case["cv_skills"], *case["requirements"])}
    return {
        "corpus": {
            "version": corpus["version"],
            "cases": len(cases),
            "domains": dict(sorted(Counter(case["domain"] for case in cases).items())),
            "cv_mentions": sum(len(case["cv_skills"]) for case in cases),
            "reference_requirements": sum(len(case["requirements"]) for case in cases),
            "catalog_entries": len(patterns),
            "annotated_ids_outside_catalog": sorted(annotated_ids - patterns.keys()),
        },
        "environment": {"python": platform.python_version(), "platform": platform.system(), "repeats_per_case": repeats},
        "skillmatch": {
            **aggregate(cases, [project_analysis(analysis) for analysis in analyses], timings),
            "recommendation_checks": recommendation_checks(cases, analyses),
        },
        "lexical_baseline": aggregate(cases, baseline, baseline_timings),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DIRECTORY / "corpus.json")
    parser.add_argument("--output", type=Path, help="Chemin facultatif du fichier JSON de résultats.")
    parser.add_argument("--repeats", type=int, default=10, help="Mesures chronométrées par couple.")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats doit être supérieur ou égal à 1")
    report = evaluate(read_json(args.corpus), args.repeats)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
        print(f"Résultats écrits dans {args.output}")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
