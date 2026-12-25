"""Reproducible offline comparisons. Run from the distribution root."""

from __future__ import annotations

import argparse
import csv
import io
import json
import statistics
import time
import tracemalloc
from pathlib import Path

from .contracts import (
    Annotation,
    Contract,
    Job,
    NonBlank,
    PredictionRow,
    Skill,
    Snapshot,
    atomic_write,
    file_digest,
    fingerprint,
    key,
    write_jsonl,
)
from .data import (
    Taxonomy,
    binding,
    load_policy,
    load_predictions,
    load_snapshot,
    read_jsonl,
    unique_ids,
)
from .evaluate import evaluate, write_evaluation
from .extraction import Extractor

ARMS = ("baseline", "taxonomy", "synonyms", "taxonomy_synonyms", "evidence", "recall", "combined")
CHALLENGE_HASH = "13343f21311f3df907fe281ad4b057be7a0351a7f38da73ea5625899ed97a797"
TRANSFER_HASH = "9ffb8c2f2efe653a81d33aab8322185c1f1502b1e320332a7ebf20ed6f2bb59a"
HOLDOUT_HASH = "6690c9896bd433535f8b0fff390c551a672b64300c2354b9ea70eec30e3877f4"


class Case(Contract):
    jd_id: NonBlank
    description: NonBlank
    required: list[NonBlank]
    optional: list[NonBlank]
    seed: NonBlank


def challenge(path, taxonomy, policy, expected_hash):
    if file_digest(path) != expected_hash:
        raise ValueError("Synthetic challenge changed since it was frozen")
    rows, references = [], []
    for item in read_jsonl(path, Case):
        job = Job(
            jd_id=item.jd_id, title="Synthetic", company="Synthetic", description=item.description
        )
        rows.append(PredictionRow(job=job, model_tags=item.seed))
        names = item.required + item.optional
        if len(names) != len(set(names)) or any(taxonomy.resolve(n) != n for n in names):
            raise ValueError(f"{item.jd_id}: invalid synthetic reference")
        references.append(
            Annotation(
                jd_id=item.jd_id,
                source="ai_assisted",
                status="candidate",
                issues=[],
                notes=["Separately authored synthetic case. Unverified AI reference."],
                skills=[
                    Skill(
                        skill=n,
                        modality="required" if n in item.required else "optional",
                        evidence=item.description,
                    )
                    for n in names
                ],
            )
        )
    unique_ids([row.job.jd_id for row in rows], "challenge")
    payload = dict(
        schema_version=1,
        annotations=[r.model_dump() for r in references],
        **binding([row.job for row in rows], taxonomy, policy),
    )
    return rows, Snapshot.model_validate({**payload, "content_digest": fingerprint(payload)})


def transform(rows: list[PredictionRow], extractor: Extractor, arm: str):
    if arm not in ARMS:
        raise ValueError(f"Unknown experiment {arm}")
    if arm == "baseline":
        return rows, []
    processed, audit = [], []
    for row in rows:
        terms = [token.strip() for token in row.model_tags.split(";") if token.strip()]
        if arm == "taxonomy":
            output = [
                extractor.taxonomy.names[key(token)]
                for token in terms
                if key(token) in extractor.taxonomy.names
            ]
        elif arm == "synonyms":
            output = [extractor.resolve(token) or token for token in terms]
        elif arm == "taxonomy_synonyms":
            output = [name for token in terms if (name := extractor.resolve(token))]
        else:
            found = extractor.extract(row.job)
            supported = {item.skill for item in found.accepted}
            if arm == "evidence":
                output = [
                    name for token in terms if (name := extractor.resolve(token)) in supported
                ]
            elif arm == "recall":
                output = [*terms, *sorted(supported)]
            else:
                output = sorted(supported)
                audit.append(
                    found.model_copy(
                        update={
                            "rejected": [
                                *found.rejected,
                                *extractor.audit_predictions(found, row.model_tags),
                            ]
                        }
                    )
                )
        processed.append(PredictionRow(job=row.job, model_tags="; ".join(dict.fromkeys(output))))
    return processed, audit


def benchmark(operation, repetitions):
    operation()
    samples = []
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        operation()
        samples.append((time.perf_counter_ns() - start) / 1e6)
    tracemalloc.start()
    try:
        operation()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {
        "median_batch_ms": round(statistics.median(samples), 4),
        "p95_batch_ms": round(sorted(samples)[(95 * repetitions - 1) // 100], 4),
        "peak_python_bytes": peak,
        "repetitions": repetitions,
    }


def csv_output(path: Path, rows: list[dict]):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(path, buf.getvalue())


def errors(labels):
    return {
        (row["jd_id"], category, name)
        for row in labels
        for category in ("false_positives", "false_negatives")
        for name in row[category]
    }


def compare(rows, reference, taxonomy: Taxonomy, destination: Path, repetitions: int):
    extractor = Extractor(taxonomy)
    baseline = set()
    summary = []
    for arm in ARMS:

        def operation(arm=arm):
            processed, audit = transform(rows, extractor, arm)
            labels, metrics = evaluate(processed, reference, taxonomy)
            return labels, metrics, audit

        labels, metrics, audit = operation()
        if arm == "baseline":
            baseline = errors(labels)
        current = errors(labels)
        timing = benchmark(operation, repetitions)
        summary.append(
            {
                "experiment": arm,
                "descriptions": len(labels),
                **metrics["required_only"],
                "optional_matches": metrics["optional_predictions_excluded_from_primary"],
                "unmapped": sum(len(r["out_of_taxonomy_predictions"]) for r in labels),
                "resolved": len(baseline - current),
                "regressions": len(current - baseline),
                "new_errors": json.dumps(sorted(current - baseline)),
                "incremental_model_calls": 0,
                "incremental_tokens": 0,
                "incremental_usd": 0,
                **timing,
            }
        )
        if arm == "combined":
            support = {r.jd_id: r for r in audit}
            mismatches = [
                [row["jd_id"], skill.skill, skill.modality]
                for row in labels
                for skill in support[row["jd_id"]].accepted
                if skill.skill not in row["ground_truth_" + skill.modality]
            ]
            metrics.update(
                {
                    "sample": destination.name,
                    "review_jobs": sum(bool(a.review) for a in audit),
                    "modality_or_support_errors": mismatches,
                    "reference_error_changes": {
                        "resolved": sorted(baseline - current),
                        "introduced": sorted(current - baseline),
                    },
                }
            )
            write_evaluation(destination, labels, metrics)
            write_jsonl(destination / "decisions.jsonl", audit)
    csv_output(destination / "experiments.csv", summary)
    return current


# These hypotheses describe observable mismatches, not hidden model internals.
DIAGNOSES = {
    "broad": (
        "Prediction loses the required qualifier",
        "Reject generic tag and extract the explicit compound",
        "High for named compounds",
        "Overmapping a broad phrase",
    ),
    "soft": (
        "Free-form trait outside the catalog",
        "Reject and log unknown label",
        "All closed catalogs",
        "A useful emerging skill may be hidden",
    ),
    "unsupported": (
        "Catalog match lacks role evidence",
        "Require positive role evidence",
        "Explicit clauses",
        "Implicit skills may be lost",
    ),
    "implicit": (
        "Duty implies a skill absent from the named list",
        "Ask a reviewer to adjudicate the duty",
        "Requires semantic judgment",
        "Reviewers may disagree on scope",
    ),
    "omitted": (
        "Explicit list member absent from predictions",
        "Scan all items in the requirement clause",
        "Delimited positive lists",
        "Negation or alternatives may cross list boundaries",
    ),
}


def error_ledger(original: Path, remaining, destination: Path):
    with (original / "labels.csv").open(encoding="utf-8", newline="") as stream:
        labels = {row["jd_id"]: row for row in csv.DictReader(stream)}
    with (original / "failure_analysis.csv").open(encoding="utf-8", newline="") as stream:
        events = list(csv.DictReader(stream))
    ledger = []
    for event in events:
        jd_id, skill = event["jd_id"], event["skill"]
        row = labels[jd_id]
        missing = event["pattern"] == "missed_requirement"
        category = "false_negatives" if missing else "false_positives"
        other = json.loads(row["false_positives" if missing else "false_negatives"])
        pair = next(
            (
                name
                for name in other
                if (
                    set(key(skill).rstrip("s").split()) < set(key(name).rstrip("s").split())
                    or set(key(name).rstrip("s").split()) < set(key(skill).rstrip("s").split())
                )
            ),
            None,
        )
        if pair:
            cause = "broad"
        elif missing:
            cause = "omitted" if key(skill) in key(event["source_excerpt"]) else "implicit"
        else:
            cause = "soft" if event["pattern"] == "outside_taxonomy" else "unsupported"
        reason, fix, generality, risk = DIAGNOSES[cause]
        ledger.append(
            {
                "jd_id": jd_id,
                "pattern": event["pattern"],
                "skill": skill,
                "original_predictions": row["model_tags_raw"],
                "observed": "absent" if missing else skill,
                "expected": skill if missing else pair or "exclude",
                "related_mismatch": pair or "",
                "evidence": event["source_excerpt"],
                "diagnosis": reason,
                "proposed_action": fix,
                "applicability": generality,
                "regression_risk": risk,
                "review_notes": row["annotation_notes"],
                "combined_outcome": "remaining"
                if (jd_id, category, skill) in remaining
                else "resolved",
            }
        )
    if len(ledger) != 58:
        raise ValueError("Official error ledger must cover 58 events")
    csv_output(destination / "errors.csv", ledger)


def review_package(jobs, reference, destination):
    records = []
    by_id = {r.jd_id: r for r in reference.annotations}
    for job in jobs:
        row = by_id[job.jd_id]
        records.append(
            {
                "jd_id": job.jd_id,
                "title": job.title,
                "description": job.description,
                "required": " | ".join(s.skill for s in row.skills if s.modality == "required"),
                "optional": " | ".join(s.skill for s in row.skills if s.modality == "optional"),
                "evidence": "\n".join(dict.fromkeys(s.evidence for s in row.skills)),
                "ambiguity_flag": "check rationale" if row.notes else "",
                "rationale": " ".join(row.notes),
                "decision": "",
                "corrected_required": "",
                "corrected_optional": "",
                "correction_evidence": "",
                "reviewer_id": "",
                "sign_off_date": "",
            }
        )
    csv_output(destination / "review.csv", records)
    write_jsonl(destination / "blind.jsonl", jobs)


def run(destination: Path, repetitions: int):
    if not 1 <= repetitions <= 500:
        raise ValueError("Choose 1 to 500 repetitions")
    original = Path("results")
    taxonomy, policy = load_policy(
        Path("data/skill-list.csv"), Path("config/evaluation_policy.json")
    )
    rows = load_predictions(Path("data/job-descriptions-tagged.csv"))
    jobs = [row.job for row in rows]
    reference = load_snapshot(Path("annotations/frozen.json"), jobs, taxonomy, policy)
    labels, metrics = evaluate(rows, reference, taxonomy)
    manifest = json.loads((original / "metrics.json").read_bytes())
    if (
        any(manifest[k] != v for k, v in metrics.items())
        or file_digest(original / "labels.csv") != manifest["labels_file_sha256"]
    ):
        raise ValueError("Official release mismatch")
    remaining = compare(rows, reference, taxonomy, destination / "development", repetitions)
    for filename, expected_hash in (
        ("challenge", CHALLENGE_HASH),
        ("transfer", TRANSFER_HASH),
        ("holdout", HOLDOUT_HASH),
    ):
        cases, separate_reference = challenge(
            Path(f"engineering/{filename}.jsonl"), taxonomy, policy, expected_hash
        )
        compare(cases, separate_reference, taxonomy, destination / filename, repetitions)
    error_ledger(original, remaining, destination)
    review_package(jobs, reference, destination / "review")
    print(f"Experiments saved in {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("engineering/results"))
    parser.add_argument("--repetitions", type=int, default=31)
    args = parser.parse_args()
    run(args.out, args.repetitions)
