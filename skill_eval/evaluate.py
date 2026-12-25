"""Deterministic prediction scoring. No model, network, or annotation dependency."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from pathlib import Path

from .contracts import (
    Annotation,
    PredictionRow,
    Snapshot,
    atomic_write,
    file_digest,
    key,
    write_json,
)
from .data import Taxonomy


def score_job(row: PredictionRow, annotation: Annotation, taxonomy: Taxonomy) -> dict:
    tokens = row.model_tags.split(";") if row.model_tags.strip() else []
    normalized: dict[tuple[bool, str], list[str]] = {}
    for token in tokens:
        canonical = taxonomy.resolve(token)
        identity = (True, canonical) if canonical else (False, key(token))
        normalized.setdefault(identity, []).append(token)

    predicted = {value for canonical, value in normalized if canonical}
    required = {item.skill for item in annotation.skills if item.modality == "required"}
    optional = {item.skill for item in annotation.skills if item.modality == "optional"}
    unknown = [items[0].strip() for (canonical, _), items in normalized.items() if not canonical]
    correct = predicted & required
    incorrect = sorted(predicted - required - optional) + sorted(unknown, key=key)
    missing = required - predicted
    supported_optional = predicted & optional

    if (
        len(correct) + len(incorrect) + len(supported_optional) != len(normalized)
        or len(correct) + len(missing) != len(required)
        or correct & (set(incorrect) | missing)
    ):
        raise ValueError(f"{row.job.jd_id}: scoring invariants failed")

    return {
        "jd_id": row.job.jd_id,
        "title": row.job.title,
        "company": row.job.company,
        "model_tags_raw": row.model_tags,
        "prediction_tokens": tokens,
        "prediction_count_unique": len(normalized),
        "normalized_taxonomy_predictions": sorted(predicted),
        "out_of_taxonomy_predictions": [
            token for (ok, _), items in normalized.items() if not ok for token in items
        ],
        "duplicate_predictions": [token for items in normalized.values() for token in items[1:]],
        "ground_truth_required": sorted(required),
        "ground_truth_optional": sorted(optional),
        "true_positives": sorted(correct),
        "false_positives": incorrect,
        "false_negatives": sorted(missing),
        "predicted_optional": sorted(supported_optional),
        "unpredicted_optional": sorted(optional - predicted),
        "exact_required_match": not incorrect and not missing,
        "exact_inclusive_match": not incorrect and not missing and optional <= predicted,
        "annotation_source": annotation.source,
        "annotation_notes": annotation.notes,
        "evidence": [item.model_dump(exclude_none=True) for item in annotation.skills],
    }


def ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def aggregate(labels: list[dict], *, include_optional: bool) -> dict:
    counts: Counter[str] = Counter()
    for row in labels:
        counts["tp"] += len(row["true_positives"])
        counts["fp"] += len(row["false_positives"])
        counts["fn"] += len(row["false_negatives"])
        counts["evaluated_predictions"] += row["prediction_count_unique"]
        counts["ground_truth_skills"] += len(row["ground_truth_required"])
        if include_optional:
            counts["tp"] += len(row["predicted_optional"])
            counts["fn"] += len(row["unpredicted_optional"])
            counts["ground_truth_skills"] += len(row["ground_truth_optional"])
            counts["exact_matches"] += row["exact_inclusive_match"]
        else:
            counts["evaluated_predictions"] -= len(row["predicted_optional"])
            counts["exact_matches"] += row["exact_required_match"]

    tp, fp, fn = (counts[name] for name in ("tp", "fp", "fn"))
    if tp + fp != counts["evaluated_predictions"] or tp + fn != counts["ground_truth_skills"]:
        raise ValueError(
            "Aggregate counts do not reconcile with evaluated prediction or skill totals"
        )
    return {
        **counts,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "missed_skill_rate": ratio(fn, tp + fn),
        "exact_match_rate": ratio(counts["exact_matches"], len(labels)),
    }


def evaluate(
    predictions: list[PredictionRow], snapshot: Snapshot, taxonomy: Taxonomy
) -> tuple[list[dict], dict]:
    by_id = {row.jd_id: row for row in snapshot.annotations}
    expected = {row.job.jd_id for row in predictions}
    if (
        expected != by_id.keys()
        or len(expected) != len(predictions)
        or len(by_id) != len(snapshot.annotations)
    ):
        raise ValueError("Evaluation requires one annotation for each unique job")
    labels = [
        score_job(row, by_id[row.job.jd_id], taxonomy)
        for row in sorted(predictions, key=lambda item: item.job.jd_id)
    ]
    raw_count = sum(len(row["prediction_tokens"]) for row in labels)
    duplicates = sum(len(row["duplicate_predictions"]) for row in labels)
    optional = sum(len(row["predicted_optional"]) for row in labels)
    primary = aggregate(labels, include_optional=False)
    metrics = {
        "descriptions": len(labels),
        "required_only": primary,
        "required_and_optional": aggregate(labels, include_optional=True),
        "human_reviewed_descriptions": sum(
            row["annotation_source"] == "human_reviewed" for row in labels
        ),
        "raw_predictions": raw_count,
        "duplicate_predictions": duplicates,
        "optional_predictions_excluded_from_primary": optional,
        "snapshot_sha256": snapshot.content_digest,
    }
    if raw_count - duplicates != primary["evaluated_predictions"] + optional:
        raise ValueError("Raw prediction count does not reconcile with scoring and exclusions")
    return labels, metrics


def write_evaluation(output: Path, labels: list[dict], metrics: dict) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(labels[0]), lineterminator="\n")
    writer.writeheader()
    for row in labels:
        writer.writerow(
            {
                name: json.dumps(value, ensure_ascii=False, sort_keys=True)
                if isinstance(value, (list, bool))
                else value
                for name, value in row.items()
            }
        )
    labels_path = output / "labels.csv"
    atomic_write(labels_path, buffer.getvalue())
    write_json(output / "metrics.json", {**metrics, "labels_file_sha256": file_digest(labels_path)})
