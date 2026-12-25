import csv
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from skill_eval.cli import parser_for_cli, run
from skill_eval.contracts import Job, file_digest
from skill_eval.data import Taxonomy, load_policy, load_predictions, read_jsonl
from skill_eval.extraction import Extraction, Extractor

ROOT = Path(__file__).resolve().parents[1]


def job(text):
    return Job(jd_id="demo", company="Example", title="Demo", description=text)


@pytest.fixture
def extractor():
    taxonomy, _ = load_policy(ROOT / "data/skill-list.csv", ROOT / "config/evaluation_policy.json")
    return Extractor(taxonomy)


def test_longest_compounds_and_explicit_context(extractor):
    record = job(
        "Our team uses Java. Required: User Research, Power-BI, C++ and JavaScript. "
        "Nice to have: PostgreSQL. SQL is not required."
    )
    found = extractor.extract(record)
    assert {s.skill: s.modality for s in found.accepted} == {
        "User Research": "required",
        "Power BI": "required",
        "C++": "required",
        "JavaScript": "required",
        "PostgreSQL": "optional",
    }
    assert {(s.term, s.reason) for s in found.rejected} == {("Java", "context"), ("SQL", "negated")}
    assert all(s.evidence in record.description for s in found.accepted)


def test_ambiguous_terms_and_conflicts_are_reviewable(extractor):
    result = extractor.extract(job("Required: TS, Python. Python is optional. Required: Node."))
    assert not result.accepted
    assert {item.term for item in result.review} == {"Python", "TypeScript", "Node.js"}
    supported = extractor.extract(job("Required: TS, JS and React."))
    assert {r.skill for r in supported.accepted} == {"JavaScript", "TypeScript", "React"}
    assert not extractor.resolve("API") and not extractor.resolve("Social Media")


def test_unsupported_tags_and_duplicates_remain_auditable(extractor):
    result = extractor.extract(job("Must have: MS Excel, Excel, Git."))
    assert [s.skill for s in result.accepted] == ["Git", "Microsoft Excel"]
    rejected = extractor.audit_predictions(result, "Excel;MS Excel;API;SAP")
    assert [r.reason for r in rejected] == [
        "duplicate",
        "outside taxonomy",
        "no verified role evidence",
    ]


def test_choices_sections_and_negation(extractor):
    record = job(
        "You must know Python or R.\nRequirements:\n- SQL\nOptional:\n- Tableau\n"
        "Benefits:\n- Docker courses"
    )
    result = extractor.extract(record)
    skills = {item.skill: item for item in result.accepted}
    assert set(skills) == {"Python", "R", "Tableau", "SQL"}
    assert skills["SQL"].modality == "required"
    assert skills["Tableau"].modality == "optional"
    assert skills["R"].alternative_group == skills["Python"].alternative_group
    assert skills["R"].alternative_group and skills["R"].modality == "optional"
    assert all(s.evidence in record.description for s in skills.values())
    assert not extractor.extract(job("No experience with Python is needed.")).accepted


def test_invalid_text_or_ambiguous_configuration_fails_closed(tmp_path):
    for bad in ("", " \t", "a\0b", None, 123):
        with pytest.raises(ValidationError):
            job(bad)
    with pytest.raises(ValueError, match="Ambiguous punctuation"):
        Extractor(Taxonomy({"power bi": "Power BI", "power-bi": "Power-BI"}, {}))
    policy = tmp_path / "bad.json"
    policy.write_text(
        '{"version":"x","synonyms":{"JS":"SQL","JS":"JavaScript"},"annotation_rules":["Use text"]}'
    )
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        load_policy(ROOT / "data/skill-list.csv", policy)


def test_extraction_command_has_no_prediction_dependency(tmp_path):
    blind = tmp_path / "jobs.jsonl"
    output = tmp_path / "found.jsonl"
    run(
        parser_for_cli().parse_args(
            ["blind", "--jobs", str(ROOT / "data/job-descriptions-tagged.csv"), "--out", str(blind)]
        )
    )
    run(parser_for_cli().parse_args(["extract", "--jobs", str(blind), "--out", str(output)]))
    records = read_jsonl(output, Extraction)
    assert len(records) == 50
    assert [r.jd_id for r in records if r.review] == ["JD024"]
    assert sum(len(r.accepted) for r in records) == 227
    assert "model_tags" not in blind.read_text(encoding="utf-8")


def test_original_artifacts_pinned_and_reconciled():
    manifest = json.loads((ROOT / "results/metrics.json").read_bytes())
    assert (
        file_digest(ROOT / "data/job-descriptions-tagged.csv")
        == "7822ec510c9fdc4435b7d29db01357386f4dfa125d86185485967b82b568867d"
    )
    assert (
        file_digest(ROOT / "annotations/frozen.json")
        == "96c2af980ec239bd365ffd01fd2d5d4b68c415e8c3a3dd7124687f88ebddef7c"
    )
    assert file_digest(ROOT / "results/labels.csv") == manifest["labels_file_sha256"]
    assert (
        file_digest(ROOT / "results/metrics.json")
        == "cfb0183fc4fbd57d62d6892c895b580cb785474193f0c5274354d122dbd0c2ff"
    )
    rows = load_predictions(ROOT / "data/job-descriptions-tagged.csv")
    with (ROOT / "results/labels.csv").open(encoding="utf-8", newline="") as stream:
        raw = {r["jd_id"]: r["model_tags_raw"] for r in csv.DictReader(stream)}
    assert raw == {r.job.jd_id: r.model_tags for r in rows}
