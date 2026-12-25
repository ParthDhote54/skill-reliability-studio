from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from skill_eval.cli import parser_for_cli, run
from skill_eval.contracts import Annotation, Job, Policy, PredictionRow, Skill, write_jsonl
from skill_eval.data import (
    Taxonomy,
    export_blind,
    freeze,
    load_blind,
    load_policy,
    load_predictions,
    load_snapshot,
    read_jsonl,
)
from skill_eval.evaluate import aggregate, evaluate, score_job

ROOT = Path(__file__).resolve().parents[1]
JOB_FILE = ROOT / "data/job-descriptions-tagged.csv"
SKILL_FILE = ROOT / "data/skill-list.csv"
POLICY_FILE = ROOT / "config/evaluation_policy.json"
FROZEN_FILE = ROOT / "annotations/frozen.json"


@pytest.fixture
def small_data():
    taxonomy = Taxonomy(
        names={"microsoft excel": "Microsoft Excel", "sql": "SQL", "tableau": "Tableau"},
        aliases={"excel": "Microsoft Excel"},
    )
    policy = Policy(
        version="test", synonyms={"Excel": "Microsoft Excel"}, annotation_rules=["Exact evidence."]
    )
    job = Job(
        jd_id="A",
        title="Analyst",
        company="Example",
        description="Required: Microsoft Excel and SQL. Nice to have: Tableau.",
    )
    skills = [
        Skill(skill=name, modality="required", evidence="Required: Microsoft Excel and SQL.")
        for name in ("Microsoft Excel", "SQL")
    ] + [Skill(skill="Tableau", modality="optional", evidence="Nice to have: Tableau.")]
    row = Annotation(
        jd_id="A",
        skills=skills,
        source="human_reviewed",
        reviewer="reviewer-1",
        notes=[],
        status="candidate",
        issues=[],
    )
    return job, row, taxonomy, policy


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ("SQL; Microsoft Excel", (2, 0, 0, 0)),
        ("Excel; SQL; Tableau", (2, 0, 0, 1)),
        (" excel ; EXCEL;SQL;Python; PYTHON", (2, 1, 0, 0)),
        ("SQL; Python", (1, 1, 1, 0)),
        ("", (0, 0, 2, 0)),
    ],
)
def test_per_job_scoring(small_data, tags, expected):
    job, annotation, taxonomy, _ = small_data
    label = score_job(PredictionRow(job=job, model_tags=tags), annotation, taxonomy)
    assert (
        tuple(
            len(label[field])
            for field in (
                "true_positives",
                "false_positives",
                "false_negatives",
                "predicted_optional",
            )
        )
        == expected
    )
    if "PYTHON" in tags:
        assert label["duplicate_predictions"] == [" EXCEL", " PYTHON"]
        assert label["out_of_taxonomy_predictions"] == ["Python", " PYTHON"]
        assert label["model_tags_raw"] == tags


def test_hand_calculated_aggregation(small_data):
    job, annotation, taxonomy, _ = small_data
    labels = [
        score_job(PredictionRow(job=job, model_tags=text), annotation, taxonomy)
        for text in ("Excel; SQL; Tableau", "SQL; Python", "")
    ]
    primary = aggregate(labels, include_optional=False)
    assert (primary["tp"], primary["fp"], primary["fn"]) == (3, 1, 3)
    assert primary["evaluated_predictions"] == 4
    assert primary["ground_truth_skills"] == 6
    assert primary["precision"] == 0.75
    assert primary["recall"] == 0.5
    assert primary["f1"] == 0.6
    assert primary["missed_skill_rate"] == 0.5
    assert primary["exact_match_rate"] == pytest.approx(1 / 3)

    inclusive = aggregate(labels, include_optional=True)
    assert (inclusive["tp"], inclusive["fp"], inclusive["fn"]) == (4, 1, 5)
    assert inclusive["precision"] == 0.8
    assert inclusive["recall"] == pytest.approx(4 / 9)


def test_empty_ground_truth_and_zero_denominators(small_data):
    job, row, taxonomy, _ = small_data
    empty = row.model_copy(update={"skills": [], "notes": ["No skills"]})
    none_predicted = score_job(PredictionRow(job=job, model_tags=""), empty, taxonomy)
    metrics = aggregate([none_predicted], include_optional=False)
    for metric in ("precision", "recall", "f1", "missed_skill_rate"):
        assert metrics[metric] is None
    assert metrics["exact_match_rate"] == 1
    when_predicted = score_job(PredictionRow(job=job, model_tags="SQL"), empty, taxonomy)
    assert when_predicted["false_positives"] == ["SQL"]
    assert aggregate([when_predicted], include_optional=False)["precision"] == 0


def test_snapshot_rejects_missing_duplicate_unsupported_and_unreviewed(small_data, tmp_path):
    job, row, taxonomy, policy = small_data
    output = tmp_path / "frozen.json"
    with pytest.raises(ValueError, match="coverage mismatch"):
        freeze([job], [], taxonomy, policy, output)
    with pytest.raises(ValueError, match="duplicate jd_id"):
        freeze([job], [row, row], taxonomy, policy, output)
    with pytest.raises(ValueError, match="human review"):
        freeze(
            [job],
            [row.model_copy(update={"source": "ai_assisted", "reviewer": None})],
            taxonomy,
            policy,
            output,
        )
    invalid = row.skills[0].model_copy(update={"evidence": "Invented quote"})
    with pytest.raises(ValueError, match="source excerpt"):
        freeze([job], [row.model_copy(update={"skills": [invalid]})], taxonomy, policy, output)
    escalation = row.model_copy(update={"status": "review", "issues": ["Unclear"]})
    with pytest.raises(ValueError, match="resolve review"):
        freeze([job], [escalation], taxonomy, policy, output, allow_provisional=True)
    assert not output.exists()


def test_snapshot_blocks_drift_and_tampering(small_data, tmp_path):
    job, row, taxonomy, policy = small_data
    output = tmp_path / "frozen.json"
    freeze([job], [row], taxonomy, policy, output)
    assert load_snapshot(output, [job], taxonomy, policy, require_human_review=True)
    changed = job.model_copy(update={"description": job.description + " Changed."})
    with pytest.raises(ValueError, match="jobs_digest"):
        load_snapshot(output, [changed], taxonomy, policy)
    changed_policy = policy.model_copy(update={"version": "different"})
    with pytest.raises(ValueError, match="policy_digest"):
        load_snapshot(output, [job], taxonomy, changed_policy)
    data = json.loads(output.read_text())
    data["annotations"][0]["notes"] = ["Edited"]
    output.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        load_snapshot(output, [job], taxonomy, policy)


def test_input_validation_and_blind_projection(tmp_path):
    job_file = tmp_path / "jobs.csv"
    blind_file = tmp_path / "blind.jsonl"
    header = "jd_id,title,company,description,model_tags\n"
    job_file.write_text(header + "JD1,Analyst,Example,Works with SQL.,SQL;;Python\n")
    with pytest.raises(ValueError, match="empty token"):
        load_predictions(job_file)
    export_blind(job_file, blind_file)
    assert load_blind(blind_file)[0].jd_id == "JD1"
    assert "model_tags" not in blind_file.read_text()
    bad_blind_job = json.loads(blind_file.read_text())
    bad_blind_job["model_tags"] = "SQL"
    blind_file.write_text(json.dumps(bad_blind_job))
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        load_blind(blind_file)
    job_file.write_text(header + "JD1,Analyst,Example,Works with SQL.,SQL\n" * 2)
    with pytest.raises(ValueError, match="duplicate jd_id"):
        load_predictions(job_file)
    job_file.write_text("jd_id,title\nJD1,Analyst\n")
    with pytest.raises(ValueError, match="expected columns"):
        load_predictions(job_file)


def test_invalid_taxonomy_and_normalization(tmp_path):
    skills = tmp_path / "taxonomy.csv"
    config = tmp_path / "policy.json"
    config.write_text('{"version":"test","synonyms":{},"annotation_rules":["Rule"]}')
    skills.write_text("skill\nC++\nC\n")
    taxonomy, _ = load_policy(skills, config)
    assert taxonomy.resolve("c++") == "C++"
    assert taxonomy.resolve("C") == "C"
    assert taxonomy.resolve("C#") is None
    config.write_text('{"version":"test","synonyms":{"C++":"C"},"annotation_rules":["Rule"]}')
    with pytest.raises(ValueError, match="collides"):
        load_policy(skills, config)
    skills.write_text("skill\nC++\nc++\n")
    with pytest.raises(ValueError, match="duplicate skill"):
        load_policy(skills, config)


def test_official_end_to_end(tmp_path):
    blind = tmp_path / "blind.jsonl"
    export_blind(JOB_FILE, blind)
    assert len(load_blind(blind)) == 50
    taxonomy, policy = load_policy(SKILL_FILE, POLICY_FILE)
    predictions = load_predictions(JOB_FILE)
    jobs = [row.job for row in predictions]
    decisions = read_jsonl(ROOT / "annotations/decisions.jsonl", Annotation)
    repackaged = tmp_path / "repacked.json"
    freeze(jobs, decisions, taxonomy, policy, repackaged, allow_provisional=True)
    assert repackaged.read_bytes() == FROZEN_FILE.read_bytes()
    snapshot = load_snapshot(FROZEN_FILE, jobs, taxonomy, policy)
    labels, metrics = evaluate(predictions, snapshot, taxonomy)
    assert len(labels) == metrics["descriptions"] == 50
    assert len(taxonomy.names) == 54
    assert metrics["raw_predictions"] == 200
    assert metrics["duplicate_predictions"] == 0
    assert metrics["optional_predictions_excluded_from_primary"] == 20
    assert [metrics["required_only"][key] for key in ("tp", "fp", "fn", "exact_matches")] == [
        150,
        30,
        28,
        13,
    ]
    assert [metrics["required_and_optional"][key] for key in ("tp", "fp", "fn")] == [170, 30, 58]
    with pytest.raises(ValueError, match="human review"):
        load_snapshot(FROZEN_FILE, jobs, taxonomy, policy, require_human_review=True)
    commands = [
        "evaluate",
        "--jobs",
        str(JOB_FILE),
        "--taxonomy",
        str(SKILL_FILE),
        "--policy",
        str(POLICY_FILE),
        "--snapshot",
        str(FROZEN_FILE),
    ]
    for suffix in ("first", "second"):
        output = tmp_path / suffix
        assert run(parser_for_cli().parse_args([*commands, "--out", str(output)])) == 0
    for name in ("labels.csv", "metrics.json"):
        first = (tmp_path / "first" / name).read_bytes()
        assert first == (tmp_path / "second" / name).read_bytes()
        assert first == (ROOT / "results" / name).read_bytes()

    with (ROOT / "results/failure_analysis.csv").open(newline="", encoding="utf-8") as stream:
        errors = list(csv.DictReader(stream))
    by_job = {job.jd_id: job for job in jobs}
    assert len(errors) == 58
    assert {row["pattern"] for row in errors} == {
        "outside_taxonomy",
        "unsupported_approved",
        "missed_requirement",
    }
    assert all(
        excerpt in by_job[row["jd_id"]].description
        for row in errors
        for excerpt in row["source_excerpt"].split(" / ")
    )


def test_reviewed_import_with_no_provider(small_data, tmp_path):
    job, row, taxonomy, policy = small_data
    annotations = tmp_path / "reviewed.jsonl"
    write_jsonl(annotations, [row])
    output = tmp_path / "frozen.json"
    freeze([job], read_jsonl(annotations, Annotation), taxonomy, policy, output)
    assert load_snapshot(output, [job], taxonomy, policy, require_human_review=True)


def test_shipped_report_has_one_anonymous_page():
    report = PdfReader(ROOT / "output/pdf/evaluation_report.pdf")
    assert len(report.pages) == 1
    assert not report.metadata.author
    assert not report.metadata.creator
    text = report.pages[0].extract_text()
    for expected in ("83.3%", "150/180", "15.7%", "28/178", "JD023", "JD025", "JD049", "0/50"):
        assert expected in text
