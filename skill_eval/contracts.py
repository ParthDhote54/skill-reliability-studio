"""Strict contracts shared by independent annotation and offline scoring."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Text = Annotated[str, StringConstraints(min_length=1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Job(Contract):
    """The only job contract accepted by the annotation pipeline."""

    jd_id: NonBlank
    title: NonBlank
    company: NonBlank
    description: Text

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Description is blank or contains a null character")
        return value


class PredictionRow(Contract):
    job: Job
    model_tags: str


class Policy(Contract):
    version: NonBlank
    synonyms: dict[NonBlank, NonBlank]
    annotation_rules: list[NonBlank]

    @model_validator(mode="after")
    def require_rules(self) -> Policy:
        if not self.annotation_rules:
            raise ValueError("annotation_rules must include at least one rule")
        return self


class Skill(Contract):
    skill: NonBlank
    modality: Literal["required", "optional"]
    evidence: Text
    alternative_group: NonBlank | None = None
    note: NonBlank | None = None

    @model_validator(mode="after")
    def check_alternative(self) -> Skill:
        if self.alternative_group and (self.modality != "optional" or not self.note):
            raise ValueError("alternative skills must be optional and include a note")
        return self


class WorkflowOrigin(Contract):
    provider: NonBlank
    model: NonBlank
    model_revision: NonBlank
    prompt_version: NonBlank
    workflow_version: NonBlank
    run_fingerprint: Digest
    thread_id: Digest
    reconsidered: bool


class Annotation(Contract):
    jd_id: NonBlank
    skills: list[Skill]
    source: Literal["ai_assisted", "human_reviewed"]
    reviewer: NonBlank | None = None
    notes: list[NonBlank]
    status: Literal["candidate", "review", "failed"]
    issues: list[NonBlank]
    origin: WorkflowOrigin | None = None

    @model_validator(mode="after")
    def check_provenance(self) -> Annotation:
        if (self.source == "human_reviewed") != bool(self.reviewer):
            raise ValueError("only human-reviewed annotations require a reviewer identifier")
        if (self.status != "candidate") != bool(self.issues):
            raise ValueError("review and failed rows require issues; candidates cannot have issues")
        if self.status == "candidate" and not self.skills and not self.notes:
            raise ValueError("empty candidates require a note explaining the decision")
        return self


class Snapshot(Contract):
    schema_version: Literal[1] = 1
    jobs_digest: Digest
    taxonomy_digest: Digest
    policy_digest: Digest
    annotations: list[Annotation]
    content_digest: Digest


def key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write(path: Path, value: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value.encode("utf-8") if isinstance(value, str) else value
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)


def write_json(path: Path, value: object) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def write_jsonl(path: Path, values: Iterable[BaseModel]) -> None:
    atomic_write(path, "".join(value.model_dump_json() + "\n" for value in values))
