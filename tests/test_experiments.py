import csv
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from engineering.package import CORE, REVIEW, prepare, validate
from skill_eval.contracts import PredictionRow
from skill_eval.data import load_policy, load_predictions
from skill_eval.experiments import ARMS, run, transform
from skill_eval.extraction import Extractor


def test_release_integrity_and_private_content_guard(tmp_path):
    for secret in (b"sk-" + b"x" * 34, b"person" + b"@example.com", b"file:" + b"/" * 3 + b"local"):
        with pytest.raises(ValueError, match="personal"):
            validate("README.md", secret)
    archive = prepare("test.zip", {name: name for name in CORE}, tmp_path)
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist()) == len(CORE)
        assert not any(
            name.startswith("engineering/") or name.endswith(".sqlite3") for name in z.namelist()
        )
    with ZipFile(prepare("review.zip", REVIEW, tmp_path)) as z:
        assert "model_tags" not in z.read("review.csv").decode()
        assert len(z.read("blind.jsonl").splitlines()) == 50


def test_counterfactual_predictions_cannot_change_combined_tags():
    taxonomy, _ = load_policy(Path("data/skill-list.csv"), Path("config/evaluation_policy.json"))
    rows = load_predictions(Path("data/job-descriptions-tagged.csv"))
    changed = [PredictionRow(job=r.job, model_tags="Fake;SAP;AWS") for r in rows]
    extractor = Extractor(taxonomy)
    assert transform(rows, extractor, "combined")[0] == transform(changed, extractor, "combined")[0]


def test_all_experiments_and_review_records_reconcile(tmp_path):
    run(tmp_path, 1)
    for sample, n in (("development", 50), ("challenge", 20), ("transfer", 16), ("holdout", 12)):
        folder = tmp_path / sample
        metrics = json.loads((folder / "metrics.json").read_bytes())
        assert metrics["descriptions"] == n
        with (folder / "experiments.csv").open(newline="", encoding="utf-8") as stream:
            arms = list(csv.DictReader(stream))
        assert tuple(r["experiment"] for r in arms) == ARMS
        for row in arms:
            assert int(row["tp"]) + int(row["fp"]) == int(row["evaluated_predictions"])
            assert int(row["tp"]) + int(row["fn"]) == int(row["ground_truth_skills"])
        assert arms[-1]["unmapped"] == "0"
        for name in ("labels.csv", "decisions.jsonl", "metrics.json"):
            assert (folder / name).read_bytes() == (
                Path("engineering/results") / sample / name
            ).read_bytes()
    with (tmp_path / "errors.csv").open(newline="", encoding="utf-8") as stream:
        errors = list(csv.DictReader(stream))
    assert len({(r["jd_id"], r["pattern"], r["skill"]) for r in errors}) == 58
    assert [r["jd_id"] for r in errors if r["combined_outcome"] == "remaining"] == ["JD024"]
    with (tmp_path / "review/review.csv").open(newline="", encoding="utf-8") as stream:
        reviews = list(csv.DictReader(stream))
    assert len(reviews) == 50
    assert sum(bool(r["ambiguity_flag"]) for r in reviews) == 6
    assert all(
        not r["decision"] and not r["reviewer_id"] and not r["sign_off_date"] for r in reviews
    )
    assert all(
        excerpt in r["description"] for r in reviews for excerpt in r["evidence"].splitlines()
    )
