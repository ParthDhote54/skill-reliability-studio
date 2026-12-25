"""Parse source files, bind annotations to inputs, and enforce evidence invariants."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from .contracts import (
    Annotation,
    Contract,
    Job,
    Policy,
    PredictionRow,
    Skill,
    Snapshot,
    fingerprint,
    key,
    write_json,
    write_jsonl,
)

JOB_COLUMNS = {"jd_id", "title", "company", "description"}
T = TypeVar("T", bound=Contract)


def csv_rows(path: Path, columns: set[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, [])
            if set(header) != columns or len(header) != len(columns):
                raise ValueError(f"{path}: expected columns {sorted(columns)}, got {header}")
            rows = []
            for row in reader:
                if len(row) != len(header):
                    raise ValueError(f"{path}:{reader.line_num}: wrong number of fields")
                rows.append(dict(zip(header, row, strict=True)))
        except csv.Error as exc:
            raise ValueError(f"{path}:{reader.line_num}: invalid CSV: {exc}") from exc
    return rows


def unique_ids(ids: list[str], label: str) -> None:
    duplicates = sorted(item for item, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise ValueError(f"{label}: duplicate jd_id: {', '.join(duplicates)}")


def load_predictions(path: Path) -> list[PredictionRow]:
    predictions = []
    for row in csv_rows(path, JOB_COLUMNS | {"model_tags"}):
        tags = row.pop("model_tags")
        job = Job.model_validate(row)
        if tags.strip() and any(not token.strip() for token in tags.split(";")):
            raise ValueError(f"{path}: {job.jd_id}: empty token in populated model_tags")
        predictions.append(PredictionRow(job=job, model_tags=tags))
    if not predictions:
        raise ValueError(f"{path}: no job descriptions")
    unique_ids([row.job.jd_id for row in predictions], str(path))
    return predictions


def read_jsonl(path: Path, model: type[T]) -> list[T]:
    rows = []
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            try:
                rows.append(model.model_validate(json.loads(line, object_pairs_hook=unique_keys)))
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
    return rows


def export_blind(source: Path, target: Path) -> None:
    jobs = [
        Job.model_validate({column: row[column] for column in JOB_COLUMNS})
        for row in csv_rows(source, JOB_COLUMNS | {"model_tags"})
    ]
    if not jobs:
        raise ValueError(f"{source}: expected nonempty jobs with nonblank descriptions")
    unique_ids([job.jd_id for job in jobs], str(source))
    if source.resolve() == target.resolve():
        raise ValueError("Blind output must use a different path from the original file")
    write_jsonl(target, jobs)


def load_blind(path: Path) -> list[Job]:
    jobs = read_jsonl(path, Job)
    if not jobs:
        raise ValueError(f"{path}: expected nonempty jobs with nonblank descriptions")
    unique_ids([job.jd_id for job in jobs], str(path))
    return jobs


@dataclass(frozen=True)
class Taxonomy:
    names: dict[str, str]
    aliases: dict[str, str]

    def resolve(self, value: str) -> str | None:
        normalized = key(value)
        return self.names.get(normalized) or self.aliases.get(normalized)

    @property
    def digest(self) -> str:
        return fingerprint(sorted(self.names.values()))


def unique_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"Duplicate JSON key: {name}")
        result[name] = value
    return result


def load_policy(taxonomy_path: Path, policy_path: Path) -> tuple[Taxonomy, Policy]:
    policy = Policy.model_validate(
        json.loads(policy_path.read_bytes(), object_pairs_hook=unique_keys)
    )
    names: dict[str, str] = {}
    for row in csv_rows(taxonomy_path, {"skill"}):
        name = row["skill"]
        normalized = key(name)
        if (
            not normalized
            or name.strip() != name
            or any(char in name for char in ";\r\n")
            or normalized in names
        ):
            raise ValueError(f"{taxonomy_path}: invalid or duplicate skill {name!r}")
        names[normalized] = name
    if not names:
        raise ValueError(f"{taxonomy_path}: taxonomy is empty")
    aliases: dict[str, str] = {}
    for synonym, target in policy.synonyms.items():
        normalized = key(synonym)
        if not normalized or ";" in synonym or "\n" in synonym or "\r" in synonym:
            raise ValueError(f"{policy_path}: invalid synonym {synonym!r}")
        if names.get(key(target)) != target:
            raise ValueError(f"{policy_path}: synonym target {target!r} must be canonical")
        if normalized in names or normalized in aliases:
            raise ValueError(f"{policy_path}: normalized synonym {synonym!r} collides")
        aliases[normalized] = target
    return Taxonomy(names, aliases), policy


def verify_skills(
    job: Job, skills: list[Skill], taxonomy: Taxonomy
) -> tuple[list[Skill], list[str]]:
    valid = []
    issues = []
    used = set()
    for item in skills:
        canonical = taxonomy.resolve(item.skill)
        if canonical is None:
            issues.append(f"Out of taxonomy: {item.skill}")
        elif canonical in used:
            issues.append(f"Duplicate skill: {canonical}")
        elif not item.evidence.strip() or item.evidence not in job.description:
            issues.append(f"Evidence is not a contiguous source excerpt: {canonical}")
        elif (
            key(item.evidence) == key(item.skill)
            or key(item.evidence) == key(canonical)
            or taxonomy.resolve(item.evidence) == canonical
        ):
            issues.append(f"Evidence needs modality context: {canonical}")
        else:
            used.add(canonical)
            valid.append(item.model_copy(update={"skill": canonical}))

    groups = Counter(item.alternative_group for item in valid if item.alternative_group)
    for group, count in sorted(groups.items()):
        if count < 2:
            issues.append(f"Alternative group needs two or more members: {group}")
    return sorted(valid, key=lambda item: item.skill), issues


def validate_annotations(
    jobs: list[Job], annotations: list[Annotation], taxonomy: Taxonomy, *, allow_provisional: bool
) -> list[Annotation]:
    if not jobs:
        raise ValueError("Cannot freeze an empty job batch")
    unique_ids([job.jd_id for job in jobs], "jobs")
    unique_ids([item.jd_id for item in annotations], "annotations")
    by_id = {item.jd_id: item for item in annotations}
    expected = {job.jd_id for job in jobs}
    missing, unexpected = sorted(expected - by_id.keys()), sorted(by_id.keys() - expected)
    if missing or unexpected:
        raise ValueError(
            f"Annotation coverage mismatch. Missing {missing}; unexpected {unexpected}"
        )
    validated = []
    for job in sorted(jobs, key=lambda item: item.jd_id):
        row = by_id[job.jd_id]
        if row.status != "candidate":
            raise ValueError(f"{job.jd_id}: resolve {row.status} annotation before freeze")
        if row.source != "human_reviewed" and not allow_provisional:
            raise ValueError(f"{job.jd_id}: human review required or explicitly allow provisional")
        skills, issues = verify_skills(job, row.skills, taxonomy)
        if issues or any(taxonomy.resolve(item.skill) != item.skill for item in row.skills):
            raise ValueError(
                f"{job.jd_id}: invalid or noncanonical annotations: {issues or row.skills}"
            )
        validated.append(row.model_copy(update={"skills": skills}))
    return validated


def binding(jobs: list[Job], taxonomy: Taxonomy, policy: Policy) -> dict[str, str]:
    return {
        "jobs_digest": fingerprint(
            [job.model_dump() for job in sorted(jobs, key=lambda item: item.jd_id)]
        ),
        "taxonomy_digest": taxonomy.digest,
        "policy_digest": fingerprint(policy.model_dump()),
    }


def freeze(
    jobs: list[Job],
    annotations: list[Annotation],
    taxonomy: Taxonomy,
    policy: Policy,
    target: Path,
    *,
    allow_provisional: bool = False,
) -> None:
    validated = validate_annotations(
        jobs, annotations, taxonomy, allow_provisional=allow_provisional
    )
    payload = {
        "schema_version": 1,
        **binding(jobs, taxonomy, policy),
        "annotations": [row.model_dump(mode="json") for row in validated],
    }
    write_json(target, {**payload, "content_digest": fingerprint(payload)})


def load_snapshot(
    path: Path,
    jobs: list[Job],
    taxonomy: Taxonomy,
    policy: Policy,
    *,
    require_human_review: bool = False,
) -> Snapshot:
    snapshot = Snapshot.model_validate(json.loads(path.read_bytes(), object_pairs_hook=unique_keys))
    payload = snapshot.model_dump(mode="json", exclude={"content_digest"})
    if fingerprint(payload) != snapshot.content_digest:
        raise ValueError(f"{path}: snapshot fingerprint mismatch; freeze again from reviewed input")
    for name, value in binding(jobs, taxonomy, policy).items():
        if getattr(snapshot, name) != value:
            raise ValueError(f"{path}: snapshot {name} does not match evaluation input")
    validate_annotations(
        jobs, snapshot.annotations, taxonomy, allow_provisional=not require_human_review
    )
    return snapshot
