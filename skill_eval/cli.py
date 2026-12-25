"""Command-line entry points for blind annotation and API-free evaluation."""

from __future__ import annotations

import argparse
from pathlib import Path

from .contracts import Annotation, file_digest, write_jsonl
from .data import (
    export_blind,
    freeze,
    load_blind,
    load_policy,
    load_predictions,
    load_snapshot,
    read_jsonl,
)
from .evaluate import evaluate, write_evaluation

DEFAULT_DATA = Path("data/job-descriptions-tagged.csv")
DEFAULT_SNAPSHOT = Path("annotations/frozen.json")


def common_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--taxonomy", type=Path, default=Path("data/skill-list.csv"))
    parser.add_argument("--policy", type=Path, default=Path("config/evaluation_policy.json"))


def parser_for_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skill-eval", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    blind = commands.add_parser("blind", help="export prediction-free job records")
    blind.add_argument("--jobs", type=Path, default=DEFAULT_DATA)
    blind.add_argument("--out", type=Path, required=True)

    extract = commands.add_parser(
        "extract", help="extract evidenced skills from blind jobs offline"
    )
    common_paths(extract)
    extract.add_argument("--jobs", type=Path, required=True)
    extract.add_argument("--out", type=Path, required=True)

    annotate = commands.add_parser("annotate", help="run or resume AI candidate annotation")
    common_paths(annotate)
    annotate.add_argument(
        "--jobs", type=Path, required=True, help="prediction-free JSONL from blind"
    )
    annotate.add_argument("--out", type=Path, required=True)
    annotate.add_argument("--state-dir", type=Path, default=Path("run"))
    annotate.add_argument("--provider", choices=["openai", "google_genai"], required=True)
    annotate.add_argument("--model", required=True)
    annotate.add_argument(
        "--model-revision", required=True, help="provider or operator model revision"
    )
    annotate.add_argument("--timeout", type=float, default=30)
    annotate.add_argument("--attempts", type=int, default=3, help="attempts per graph model step")
    annotate.add_argument("--max-backoff", type=float, default=12)
    annotate.add_argument("--max-output-tokens", type=int, default=2048)
    annotate.add_argument("--workers", type=int, default=2)
    annotate.add_argument("--input-usd-per-million", type=float)
    annotate.add_argument("--output-usd-per-million", type=float)
    annotate.add_argument("--retry-failed", action="store_true")

    frozen = commands.add_parser("freeze", help="validate and freeze imported JSONL annotations")
    common_paths(frozen)
    frozen.add_argument("--jobs", type=Path, required=True, help="prediction-free JSONL from blind")
    frozen.add_argument("--annotations", type=Path, required=True)
    frozen.add_argument("--out", type=Path, required=True)
    frozen.add_argument("--allow-provisional", action="store_true")

    offline = commands.add_parser(
        "evaluate", help="score original predictions against a frozen snapshot"
    )
    common_paths(offline)
    offline.add_argument("--jobs", type=Path, default=DEFAULT_DATA)
    offline.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    offline.add_argument("--out", type=Path, default=Path("results"))
    offline.add_argument("--require-human-review", action="store_true")

    report = commands.add_parser(
        "report", help="rebuild the official assignment's analysis and PDF"
    )
    report.add_argument("--results", type=Path, default=Path("results"))
    report.add_argument("--jobs", type=Path, default=DEFAULT_DATA)
    report.add_argument("--pdf", type=Path, default=Path("output/pdf/evaluation_report.pdf"))
    return parser


def prevent_overwrite(output: Path, *inputs: Path) -> None:
    if output.resolve() in {path.resolve() for path in inputs}:
        raise ValueError(f"Output path overlaps an input file: {output}")


def run(args: argparse.Namespace) -> int:
    if args.command == "blind":
        export_blind(args.jobs, args.out)
        print(f"Wrote prediction-free jobs to {args.out}")
        return 0

    if args.command == "report":
        from .report import build_report

        by_id = {row.job.jd_id: row.job for row in load_predictions(args.jobs)}
        prevent_overwrite(
            args.pdf,
            args.jobs,
            args.results / "labels.csv",
            args.results / "metrics.json",
            args.results / "failure_analysis.csv",
        )
        build_report(args.results, by_id, args.jobs, args.pdf)
        print(f"Wrote failure analysis and {args.pdf}")
        return 0

    taxonomy, policy = load_policy(args.taxonomy, args.policy)
    if args.command == "extract":
        from .extraction import Extractor

        prevent_overwrite(args.out, args.jobs, args.taxonomy, args.policy)
        extractor = Extractor(taxonomy)
        jobs = load_blind(args.jobs)
        write_jsonl(args.out, (extractor.extract(job) for job in jobs))
        print(f"Extracted skills for {len(jobs)} jobs to {args.out}")

    elif args.command == "freeze":
        prevent_overwrite(args.out, args.jobs, args.annotations, args.taxonomy, args.policy)
        freeze(
            load_blind(args.jobs),
            read_jsonl(args.annotations, Annotation),
            taxonomy,
            policy,
            args.out,
            allow_provisional=args.allow_provisional,
        )
        print(f"Validated and froze annotations to {args.out}")

    elif args.command == "evaluate":
        for name in ("metrics.json", "labels.csv"):
            prevent_overwrite(args.out / name, args.jobs, args.taxonomy, args.policy, args.snapshot)
        predictions = load_predictions(args.jobs)
        snapshot = load_snapshot(
            args.snapshot,
            [row.job for row in predictions],
            taxonomy,
            policy,
            require_human_review=args.require_human_review,
        )
        labels, metrics = evaluate(predictions, snapshot, taxonomy)
        metrics["inputs"] = {
            "original_csv_sha256": file_digest(args.jobs),
            "taxonomy_csv_sha256": file_digest(args.taxonomy),
            "policy_file_sha256": file_digest(args.policy),
            "snapshot_file_sha256": file_digest(args.snapshot),
        }
        write_evaluation(args.out, labels, metrics)
        print(f"Evaluated {len(labels)} descriptions. Wrote labels and metrics to {args.out}")

    elif args.command == "annotate":
        from .workflow import Settings, run_annotations

        prevent_overwrite(
            args.out,
            args.jobs,
            args.taxonomy,
            args.policy,
            args.state_dir / "annotation.sqlite3",
            args.state_dir / "calls.jsonl",
            args.state_dir / "runner.lock",
        )
        options = {name: getattr(args, name) for name in Settings.model_fields}
        counts = run_annotations(
            load_blind(args.jobs),
            taxonomy,
            policy,
            Settings(**options),
            args.state_dir,
            args.out,
            retry_failed=args.retry_failed,
        )
        print(f"Annotation outcomes {counts}. Wrote records to {args.out}")
        return 2 if counts.get("failed") else 0

    return 0


def main() -> int:
    parser = parser_for_cli()
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, ValueError, ImportError, TimeoutError) as exc:
        parser.exit(2, f"skill-eval: {exc}\n")
