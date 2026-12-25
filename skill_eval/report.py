"""Generate traceable failure cases and the one-page official assignment report."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path

from .contracts import Job, atomic_write, file_digest, key
from .evaluate import aggregate


@dataclass(frozen=True)
class Pattern:
    code: str
    title: str
    examples: tuple[str, ...]


PATTERNS = (
    Pattern("outside_taxonomy", "Predictions outside the taxonomy", ("JD001", "JD003", "JD023")),
    Pattern(
        "unsupported_approved", "Approved skills without role evidence", ("JD004", "JD025", "JD041")
    ),
    Pattern("missed_requirement", "Required skills omitted", ("JD010", "JD043", "JD049")),
)


def failure_events(rows: list[dict[str, str]], jobs: dict[str, Job]) -> list[dict[str, str]]:
    events = []
    for row in rows:
        jd_id = row["jd_id"]
        unknown = {key(token) for token in json.loads(row["out_of_taxonomy_predictions"])}
        evidence = json.loads(row["evidence"])
        required_excerpts = sorted(
            {item["evidence"] for item in evidence if item["modality"] == "required"}
        )
        for skill in json.loads(row["false_positives"]):
            pattern = PATTERNS[0] if key(skill) in unknown else PATTERNS[1]
            context = list(required_excerpts)
            if (
                skill in {"Communication", "Teamwork"}
                and "Good communication matters in this team." in jobs[jd_id].description
            ):
                context.append("Good communication matters in this team.")
            events.append(
                {
                    "jd_id": jd_id,
                    "pattern": pattern.code,
                    "skill": skill,
                    "expected": "Exclude",
                    "actual": "Predicted",
                    "excerpt_role": "Source context",
                    "source_excerpt": " / ".join(context),
                    "report_example": str(jd_id in pattern.examples).lower(),
                }
            )
        evidence_by_skill = {item["skill"]: item["evidence"] for item in evidence}
        for skill in json.loads(row["false_negatives"]):
            pattern = PATTERNS[2]
            events.append(
                {
                    "jd_id": jd_id,
                    "pattern": pattern.code,
                    "skill": skill,
                    "expected": "Tag as required",
                    "actual": "Omitted",
                    "excerpt_role": "Direct skill evidence",
                    "source_excerpt": evidence_by_skill[skill],
                    "report_example": str(jd_id in pattern.examples).lower(),
                }
            )
    return events


def pattern_summary(events: list[dict[str, str]]) -> list[dict]:
    counts = Counter(row["pattern"] for row in events)
    summary = []
    for pattern in PATTERNS:
        grouped = [row for row in events if row["pattern"] == pattern.code]
        affected = {row["jd_id"] for row in grouped}
        if not set(pattern.examples) <= affected:
            raise ValueError(f"Official report examples do not match results: {pattern.code}")
        examples = []
        for jd_id in pattern.examples:
            skills = ", ".join(row["skill"] for row in grouped if row["jd_id"] == jd_id)
            examples.append(f"{jd_id} ({skills})")
        summary.append(
            {
                "title": pattern.title,
                "errors": counts[pattern.code],
                "jobs": len(affected),
                "examples": examples,
            }
        )
    return summary


def build_report(results: Path, jobs: dict[str, Job], source: Path, target: Path) -> None:
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    labels_file = results / "labels.csv"
    if file_digest(labels_file) != metrics["labels_file_sha256"]:
        raise ValueError("Labels do not match the metrics manifest; run evaluate again")
    if file_digest(source) != metrics["inputs"]["original_csv_sha256"]:
        raise ValueError("Original jobs file does not match the evaluated input")
    with labels_file.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 50 or len(jobs) != 50 or set(jobs) != {row["jd_id"] for row in rows}:
        raise ValueError("The official report requires complete labels for all 50 official jobs")
    plain = {"jd_id", "title", "company", "model_tags_raw", "annotation_source"}
    decoded = [
        {name: value if name in plain else json.loads(value) for name, value in row.items()}
        for row in rows
    ]
    for include_optional, field in ((False, "required_only"), (True, "required_and_optional")):
        if aggregate(decoded, include_optional=include_optional) != metrics[field]:
            raise ValueError("Report metrics disagree with the per-job labels")
    if metrics["descriptions"] != len(rows) or metrics["human_reviewed_descriptions"] != sum(
        row["annotation_source"] == "human_reviewed" for row in rows
    ):
        raise ValueError("Report coverage or reviewer count disagrees with the labels")
    events = failure_events(rows, jobs)
    primary = metrics["required_only"]
    if sum(row["actual"] == "Predicted" for row in events) != primary["fp"] or (
        sum(row["actual"] == "Omitted" for row in events) != primary["fn"]
    ):
        raise ValueError("Error events do not reconcile with metrics")
    summary = pattern_summary(events)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(events[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(events)
    draw_pdf(target, metrics, summary)
    atomic_write(results / "failure_analysis.csv", buffer.getvalue())


def draw_pdf(target: Path, metrics: dict, summary: list[dict]) -> None:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph

    page_width, page_height = A4
    margin = 43
    width = page_width - 2 * margin
    ink = HexColor("#152940")
    text = HexColor("#30465A")
    muted = HexColor("#4F667A")
    accent = HexColor("#126B65")
    soft = HexColor("#EAF4F1")
    line = HexColor("#D2E0E5")

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=True, pageCompression=True)
    pdf.setTitle("How reliable are the skill tags?")
    pdf.setAuthor("")
    pdf.setSubject("insiderOne AI/ML work sample")
    pdf.setCreator("")

    def block(
        content: str,
        y: float,
        size: float = 10.5,
        leading: float = 14.7,
        color=text,
        font: str = "Helvetica",
        x: float = margin,
        max_width: float = width,
    ) -> float:
        paragraph = Paragraph(
            content,
            ParagraphStyle(
                "report",
                fontName=font,
                fontSize=size,
                leading=leading,
                textColor=color,
            ),
        )
        _, height = paragraph.wrap(max_width, page_height)
        paragraph.drawOn(pdf, x, y - height)
        return y - height

    def section(content: str, y: float) -> float:
        return block(content, y, 13.5, 17, ink, "Helvetica-Bold") - 5

    y = page_height - 45
    y = block("INSIDERONE AI/ML WORK SAMPLE", y, 9, 12, accent, "Helvetica-Bold") - 9
    y = block("How reliable are the skill tags?", y, 30, 34, ink, "Helvetica-Bold") - 8
    y = (
        block(
            f"Only {metrics['required_only']['exact_matches']} of {metrics['descriptions']} synthetic jobs had every required skill and no unsupported tag.",
            y,
            11,
            15,
            muted,
        )
        - 19
    )

    primary = metrics["required_only"]
    inclusive = metrics["required_and_optional"]
    cards = (
        (
            "Required precision",
            primary["precision"],
            f"{primary['tp']}/{primary['evaluated_predictions']} scored predictions",
        ),
        (
            "Required skills missed",
            primary["missed_skill_rate"],
            f"{primary['fn']}/{primary['ground_truth_skills']} required skills",
        ),
        ("Required F1", primary["f1"], f"{primary['recall']:.1%} required recall"),
        (
            "Exact required match",
            primary["exact_match_rate"],
            f"{primary['exact_matches']}/{metrics['descriptions']} descriptions",
        ),
    )
    gap = 8
    card_width = (width - (len(cards) - 1) * gap) / len(cards)
    for index, (label, value, count) in enumerate(cards):
        x = margin + index * (card_width + gap)
        pdf.setFillColor(soft)
        pdf.roundRect(x, y - 65, card_width, 65, 6, stroke=0, fill=1)
        block(label, y - 8, 8.6, 10, accent, "Helvetica-Bold", x + 9, card_width - 18)
        block(f"{value:.1%}", y - 21, 20, 22, ink, "Helvetica-Bold", x + 9, card_width - 18)
        block(count, y - 47, 8.2, 10, muted, x=x + 9, max_width=card_width - 18)
    y -= 85

    y = section("Method", y)
    y = (
        block(
            "Codex labeled explicit requirements and direct duties against 54 skills, quoted the source "
            "and froze decisions before seeing predictions. We normalized case, merged aliases such as "
            "Excel and Microsoft Excel, and counted each tag once per job. Unsupported tags count as false "
            "positives. Missing requirements count as misses. Explicit preferences are optional.",
            y,
        )
        - 5
    )
    y = (
        block(
            f"<b>Optional skills.</b> Primary scoring sets aside {inclusive['tp'] - primary['tp']} supported preferences. "
            f"Including all preferences yields {inclusive['precision']:.1%} "
            f"precision ({inclusive['tp']}/{inclusive['evaluated_predictions']}) and "
            f"{inclusive['missed_skill_rate']:.1%} missed ({inclusive['fn']}/{inclusive['ground_truth_skills']}).",
            y,
            10.2,
            14.2,
        )
        - 17
    )

    y = section("Where the model failed", y)
    risks = (
        "Unmapped terms can break skill filters.",
        "Unrelated tags can attract unsuitable applicants.",
        "Omissions can hide suitable jobs from qualified students.",
    )
    for pattern, risk in zip(summary, risks, strict=True):
        y = block(
            f"<b>{escape(pattern['title'])}</b> · {pattern['errors']} tags across {pattern['jobs']} jobs. "
            f"{escape(risk)}",
            y,
            10.5,
            14.7,
        )
        y = block(escape(" · ".join(pattern["examples"])), y - 1, 9.6, 13.5, muted) - 7
    y = (
        block(
            "A job can appear in multiple patterns. Each false positive or false negative is counted once.",
            y - 1,
            9,
            12,
            muted,
        )
        - 15
    )

    y = section("Priority fix and validation", y)
    y = (
        block(
            f"Resolve approved aliases before filtering tags against the taxonomy. On these same jobs, "
            f"this removes {summary[0]['errors']} of {primary['fp']} false positives and retains all {primary['tp']} "
            f"correct required tags ({primary['tp'] / (primary['evaluated_predictions'] - summary[0]['errors']):.1%} precision). "
            "Compare both versions on at least 200 new jobs labeled by reviewers blind "
            "to predictions. Target zero unmapped tags, at least a 5-point precision gain and at most "
            "a 1-point required-recall drop. Check recall by role, optional coverage and p95 latency.",
            y,
        )
        - 12
    )

    pdf.setStrokeColor(line)
    pdf.line(margin, y, page_width - margin, y)
    reviewed = metrics["human_reviewed_descriptions"]
    y = block(
        f"<b>Limitations.</b> Independent human verification covers {reviewed}/{metrics['descriptions']} jobs. "
        "JD024 needs review because writing guides implies Content Writing. These repeated templates "
        "limit conclusions about live job postings.",
        y - 8,
        9.4,
        12.8,
        muted,
    )
    if y < 34:
        raise ValueError(f"Report body exceeds the usable page area ({y:.1f} points remain)")

    pdf.showPage()
    pdf.save()
    atomic_write(target, buffer.getvalue())
