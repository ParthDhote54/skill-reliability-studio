"""Same-origin API and built Studio client."""

from __future__ import annotations

import csv
import functools
import io
import json
import logging
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import Field
from starlette.types import ASGIApp, Receive, Scope, Send

from skill_eval.contracts import Annotation, Contract, Job, Skill, key
from skill_eval.data import load_policy, verify_skills
from skill_eval.extraction import Extractor

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "engineering/results"
DIST = ROOT / "studio/web/dist"
PUBLIC = os.environ.get("STUDIO_PUBLIC") == "1"
CORS_ORIGIN = os.environ.get("STUDIO_CORS_ORIGIN", "") if PUBLIC else ""
if CORS_ORIGIN:
    cors_url = urlsplit(CORS_ORIGIN)
    if (
        cors_url.scheme != "https"
        or not cors_url.hostname
        or cors_url.username is not None
        or CORS_ORIGIN != f"https://{cors_url.netloc}"
    ):
        raise ValueError("STUDIO_CORS_ORIGIN must be one HTTPS origin without a path")
DB = Path(os.environ.get("STUDIO_DB", ROOT / "studio/var/reviews.sqlite"))
PROVIDER = os.environ.get("STUDIO_PROVIDER") if not PUBLIC else None
MODEL = os.environ.get("STUDIO_MODEL")
MODE = "hybrid" if PROVIDER in {"openai", "google_genai"} and MODEL else None
SAMPLES = {
    "development": ("Official development", "Tuned on the original assignment sample"),
    "challenge": ("Synthetic challenge", "Used during development"),
    "transfer": ("Synthetic transfer", "Used during development"),
    "holdout": ("Synthetic holdout", "First pass on unseen synthetic cases"),
}
app = FastAPI(
    title="Skill Reliability Studio",
    version="1.0",
    docs_url=None if PUBLIC else "/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
logger = logging.getLogger("uvicorn.error")
LOCAL = {"127.0.0.1", "::1"}


class LimitBody:
    """Bound buffering before Pydantic validation, including chunked requests."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(body) + len(chunk) > 196_608:
                await JSONResponse({"detail": "Request body is too large."}, 413)(
                    scope, receive, send
                )
                return
            body.extend(chunk)
            if not event.get("more_body"):
                break

        message = {"type": "http.request", "body": bytes(body), "more_body": False}

        async def replay():
            nonlocal message
            if message is None:
                return await receive()
            current, message = message, None
            return current

        await self.app(scope, replay, send)


app.add_middleware(LimitBody)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, _error):
    return JSONResponse({"detail": "Check the request fields and limits."}, 422)


def jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def read_csv(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@functools.lru_cache
def taxonomy():
    return load_policy(ROOT / "data/skill-list.csv", ROOT / "config/evaluation_policy.json")


@functools.lru_cache
def extractor():
    return Extractor(taxonomy()[0])


@functools.lru_cache
def experiments(sample: str):
    if sample not in SAMPLES:
        raise HTTPException(404, "Unknown dataset.")
    rows = read_csv(DATA / sample / "experiments.csv")
    output = []
    for row in rows:
        output.append(
            {
                k: v if k == "experiment" else float(v) if v else None
                for k, v in row.items()
                if k != "new_errors"
            }
        )
    return output


@functools.lru_cache
def rows_for(sample: str):
    if sample not in SAMPLES or (PUBLIC and sample == "development"):
        raise HTTPException(404, "Dataset records are unavailable in this workspace.")
    base = DATA / sample
    if sample == "development":
        jobs = jsonl(DATA / "review/blind.jsonl")
        original = {r["jd_id"]: r["model_tags_raw"] for r in read_csv(ROOT / "results/labels.csv")}
        notes = {
            r["jd_id"]: json.loads(r["annotation_notes"])
            for r in read_csv(ROOT / "results/labels.csv")
        }
    else:
        jobs = jsonl(ROOT / f"engineering/{sample}.jsonl")
        original = {r["jd_id"]: r["seed"] for r in jobs}
        notes = {}
    labels = {r["jd_id"]: r for r in read_csv(base / "labels.csv")}
    decisions = {r["jd_id"]: r for r in jsonl(base / "decisions.jsonl")}
    output = []
    for job in jobs:
        jd_id = job["jd_id"]
        label = labels[jd_id]
        output.append(
            {
                "id": jd_id,
                "title": job.get("title", f"Synthetic case {jd_id}"),
                "description": job["description"],
                "original": original[jd_id],
                "optimized": decisions[jd_id]["accepted"],
                "review": decisions[jd_id]["review"],
                "required": json.loads(label["ground_truth_required"]),
                "optional": json.loads(label["ground_truth_optional"]),
                "fp": json.loads(label["false_positives"]),
                "fn": json.loads(label["false_negatives"]),
                "exact": json.loads(label["exact_required_match"]),
                "evidence": json.loads(label["evidence"])
                if sample == "development"
                else decisions[jd_id]["accepted"],
                "notes": notes.get(jd_id, []),
            }
        )
    return output


@functools.lru_cache
def error_counts():
    if PUBLIC and (DATA / "public-errors.json").exists():
        return json.loads((DATA / "public-errors.json").read_text(encoding="utf-8"))
    items = read_csv(DATA / "errors.csv")
    return {
        name: sum(e["pattern"] == name for e in items)
        for name in ("outside_taxonomy", "unsupported_approved", "missed_requirement")
    }


@functools.lru_cache
def reference_reviewed():
    public_reference = DATA / "reference.json"
    source = (
        public_reference if PUBLIC and public_reference.is_file() else ROOT / "results/metrics.json"
    )
    return json.loads(source.read_text(encoding="utf-8"))["human_reviewed_descriptions"]


@app.middleware("http")
async def headers(request: Request, call_next):
    if request.url.path.startswith("/api/") and not PUBLIC:
        host = request.url.hostname
        visitor = request.client.host if request.client else ""
        if host not in LOCAL | {"localhost"} or visitor not in LOCAL:
            return JSONResponse(
                {"detail": "Private workspace access requires loopback."}, status_code=403
            )
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        public_extraction = (
            PUBLIC
            and CORS_ORIGIN
            and origin == CORS_ORIGIN
            and request.method == "POST"
            and request.url.path == "/api/extract"
        )
        cross_origin = request.headers.get("sec-fetch-site") == "cross-site" or (
            origin and urlsplit(origin).netloc != request.headers.get("host")
        )
        if cross_origin and not public_extraction:
            return JSONResponse({"detail": "Cross-origin writes are disabled."}, status_code=403)
    request_id = uuid4().hex
    try:
        response = await call_next(request)
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        if not request.url.path.startswith("/api/"):
            raise
        logger.error("studio_request_failed id=%s category=%s", request_id, type(error).__name__)
        response = JSONResponse(
            {"detail": "A workspace dependency is unavailable. Please retry."}, 503
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


if CORS_ORIGIN:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[CORS_ORIGIN],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        allow_credentials=False,
    )


@app.get("/api/health")
def health():
    if PUBLIC:
        taxonomy()
    return {"status": "ok"}


@app.get("/api/summary")
def summary():
    samples = [
        {
            "id": k,
            "name": v[0],
            "context": v[1],
            "experiments": experiments(k),
            "records": not PUBLIC or k != "development",
        }
        for k, v in SAMPLES.items()
    ]
    return {
        "samples": samples,
        "errors": error_counts(),
        "taxonomy_size": len(taxonomy()[0].names),
        "public": PUBLIC,
        "modes": ["deterministic", MODE] if MODE else ["deterministic"],
        "reference_reviewed": reference_reviewed(),
        "local_completed": completed_reviews() if not PUBLIC else 0,
    }


@app.get("/api/taxonomy")
def taxonomy_index():
    if PUBLIC:
        return sorted(
            {
                name
                for sample in ("challenge", "transfer", "holdout")
                for row in rows_for(sample)
                for name in row["required"] + row["optional"]
            }
        )
    return sorted(taxonomy()[0].names.values())


def matched_phrase(description: str, quote: str, name: str):
    # Preserve original punctuation and case when the vocabulary match is literal.
    import re

    start = description.find(quote)
    if start < 0:
        return None, None
    words = [key(name), *(k for k, v in taxonomy()[0].aliases.items() if v == name)]
    spellings = [
        r"[\s_-]+".join(map(re.escape, word.split()))
        for word in sorted(words, key=len, reverse=True)
    ]
    match = re.search(r"(?<![\w+#])(?:" + "|".join(spellings) + r")(?![\w+#])", quote, re.I)
    return ({"start": start, "end": start + len(quote)}, match.group() if match else None)


class ExtractRequest(Contract):
    description: Annotated[str, Field(min_length=1, max_length=12000)]
    mode: Literal["deterministic", "hybrid"] = "deterministic"
    predictions: Annotated[str, Field(max_length=2000)] = ""


def provider_extract(job: Job):
    from skill_eval.workflow import Settings, run_annotations

    with tempfile.TemporaryDirectory(prefix="studio-annotation-") as directory:
        path = Path(directory)
        output = path / "annotation.jsonl"
        run_annotations(
            [job],
            *taxonomy(),
            Settings(
                provider=PROVIDER,
                model=MODEL,
                model_revision=MODEL,
                timeout=24,
                attempts=1,
                workers=1,
            ),
            path,
            output,
        )
        record = Annotation.model_validate_json(output.read_bytes())
        traces = jsonl(path / "calls.jsonl") if (path / "calls.jsonl").exists() else []
        if record.status == "failed":
            reason = record.issues[0].replace("_", " ")
            raise HTTPException(
                503, f"Provider extraction failed ({reason}). Retry or use deterministic mode."
            )
        return record, traces


@app.post("/api/extract")
def extract(payload: ExtractRequest):
    if not payload.description.strip() or "\x00" in payload.description:
        raise HTTPException(422, "Enter a non-empty job description.")
    if payload.mode == "hybrid" and not MODE:
        raise HTTPException(403, "Provider assistance is disabled.")
    start = time.perf_counter()
    job = Job(
        jd_id="playground", title="Playground", company="Studio", description=payload.description
    )
    result = extractor().extract(job)
    review = [item.model_dump() for item in result.review]
    accepted = {item.skill: (item, "Rule-based") for item in result.accepted}
    traces = []
    if payload.mode == "hybrid":
        try:
            provider, traces = provider_extract(job)
        except (ImportError, ValueError, OSError) as exc:
            raise HTTPException(503, "Provider setup failed. Check server configuration.") from exc
        if provider.status == "candidate":
            accepted.update(
                {
                    item.skill: (item, "Provider + verification")
                    for item in provider.skills
                    if item.skill not in accepted
                }
            )
        review.extend(
            {"term": "Provider verification", "reason": item, "evidence": None}
            for item in provider.issues
        )
    results = []
    for item, source in accepted.values():
        span, phrase = matched_phrase(job.description, item.evidence, item.skill)
        results.append(
            {
                **item.model_dump(),
                "span": span,
                "phrase": phrase,
                "source": source,
                "validation": "Taxonomy and source evidence",
            }
        )
    predictions = ";".join(
        token.strip() for token in payload.predictions.split(";") if token.strip()
    )
    rejections = [
        *result.rejected,
        *extractor().audit_predictions(
            result.model_copy(update={"accepted": [item for item, _ in accepted.values()]}),
            predictions,
        ),
    ]
    usage = [trace.get("total_tokens") for trace in traces]
    return {
        "skills": results,
        "review": review,
        "rejected": rejections,
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        "mode": payload.mode,
        "calls": len(traces),
        "tokens": sum(usage) if all(v is not None for v in usage) else None,
        "cost_usd": None if traces else 0,
    }


def select_records(sample, q="", correctness="", review="", skill="", error=""):
    output = []
    stages = review_states() if sample == "development" and not PUBLIC else {}
    for record in rows_for(sample):
        item = {
            **record,
            "stage": stages.get(record["id"], "pending")
            if sample == "development"
            else "synthetic",
        }
        names = item["required"] + item["optional"]
        if q and key(q) not in key(
            " ".join([item["id"], item["title"], item["description"], *names])
        ):
            continue
        if correctness and item["exact"] != (correctness == "exact"):
            continue
        if review and item["stage"] != review:
            continue
        if skill and skill not in names:
            continue
        if error == "fp" and not item["fp"] or error == "fn" and not item["fn"]:
            continue
        output.append(item)
    return output


@app.get("/api/records")
def records(
    sample: str,
    q: str = "",
    correctness: str = "",
    review: str = "",
    skill: str = "",
    error: str = "",
):
    return select_records(sample, q, correctness, review, skill, error)


@app.get("/api/records.csv")
def export_records(
    sample: str,
    q: str = "",
    correctness: str = "",
    review: str = "",
    skill: str = "",
    error: str = "",
):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "ID",
            "Title",
            "Required",
            "Original",
            "Optimized",
            "False positives",
            "False negatives",
            "Exact match",
            "Review stage",
        ]
    )
    for row in select_records(sample, q, correctness, review, skill, error):
        values = [
            row["id"],
            row["title"],
            ", ".join(row["required"]),
            row["original"],
            ", ".join(s["skill"] for s in row["optimized"]),
            ", ".join(row["fp"]),
            ", ".join(row["fn"]),
            str(row["exact"]),
            row["stage"],
        ]
        writer.writerow(
            ["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in values]
        )
    return Response(
        stream.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="studio-records.csv"'},
    )


@app.get("/api/errors")
def errors():
    return {
        "original": [] if PUBLIC else read_csv(DATA / "errors.csv"),
        "holdout": [r for r in rows_for("holdout") if not r["exact"]],
    }


def private_review():
    if PUBLIC:
        raise HTTPException(403, "Review decisions can only be saved in a private workspace.")


def open_db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        seq INTEGER PRIMARY KEY, jd_id TEXT NOT NULL, stage TEXT NOT NULL,
        payload TEXT NOT NULL, created TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS events_job ON events(jd_id, seq)")
    return conn


def review_states():
    if not DB.exists():
        return {}
    with closing(open_db()) as db:
        return {row["jd_id"]: review_stage(row) for row in db.execute(LATEST_EVENTS)}


def completed_reviews():
    return sum(stage == "completed" for stage in review_states().values())


LATEST_EVENTS = "SELECT e.* FROM events e JOIN (SELECT max(seq) seq FROM events GROUP BY jd_id) latest USING(seq)"


def review_stage(row):
    if row["stage"] == "completed" and not json.loads(row["payload"]).get("attested"):
        return "flagged"
    return row["stage"]


def review_job(jd_id):
    item = next((r for r in rows_for("development") if r["id"] == jd_id), None)
    if item is None:
        raise HTTPException(404, "Unknown review record.")
    return item


@app.get("/api/reviews")
def queue():
    private_review()
    states = review_states()
    return [
        {"id": r["id"], "title": r["title"], "stage": states.get(r["id"], "pending")}
        for r in rows_for("development")
    ]


def history(jd_id):
    with closing(open_db()) as db:
        return [
            {
                **json.loads(r["payload"]),
                "version": r["seq"],
                "stage": review_stage(r),
                "created": r["created"],
            }
            for r in db.execute("SELECT * FROM events WHERE jd_id=? ORDER BY seq", (jd_id,))
        ]


@app.get("/api/reviews/export.jsonl")
def export_reviews():
    private_review()
    lines = []
    if DB.exists():
        with closing(open_db()) as db:
            for row in db.execute(LATEST_EVENTS + " ORDER BY e.jd_id"):
                if review_stage(row) != "completed":
                    continue
                last = json.loads(row["payload"])
                annotation = Annotation(
                    jd_id=row["jd_id"],
                    skills=last["skills"],
                    source="human_reviewed",
                    reviewer=last["reviewer"],
                    notes=[last["comment"]],
                    status="candidate",
                    issues=[],
                )
                lines.append(annotation.model_dump_json() + "\n")
    return Response(
        "".join(lines),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="studio-adjudications.jsonl"'},
    )


@app.get("/api/reviews/{jd_id}")
def get_review(jd_id: str):
    private_review()
    item = review_job(jd_id)
    events = history(jd_id)
    return {
        "id": jd_id,
        "title": item["title"],
        "description": item["description"],
        "events": events,
        "reference": item["evidence"] if events else None,
        "notes": item["notes"] if events else [],
    }


class ReviewWrite(Contract):
    version: Annotated[int, Field(ge=0)]
    action: Literal["blind", "accept", "edit", "reject", "flag"]
    reviewer: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{2,32}$")]
    comment: Annotated[str, Field(min_length=1, max_length=2000)]
    skills: Annotated[list[Skill], Field(max_length=80)]
    attested: bool = False


@app.post("/api/reviews/{jd_id}")
def save_review(jd_id: str, payload: ReviewWrite):
    private_review()
    item = review_job(jd_id)
    job = Job(jd_id=jd_id, title=item["title"], company="Studio", description=item["description"])
    if not payload.comment.strip():
        raise HTTPException(422, "Add a review note before saving.")
    with closing(open_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        latest = db.execute(
            "SELECT seq,stage FROM events WHERE jd_id=? ORDER BY seq DESC LIMIT 1", (jd_id,)
        ).fetchone()
        if payload.version != (latest["seq"] if latest else 0):
            raise HTTPException(409, "This record changed. Reload before saving.")
        if (latest is None) != (payload.action == "blind"):
            raise HTTPException(409, "Save a blind annotation before adjudication.")
        if payload.action in {"accept", "edit", "reject"} and not payload.attested:
            raise HTTPException(
                422, "Confirm that you personally reviewed the source and final decision."
            )
        skills = (
            item["evidence"]
            if payload.action == "accept"
            else []
            if payload.action == "reject"
            else payload.skills
        )
        valid, issues = verify_skills(job, [Skill.model_validate(s) for s in skills], taxonomy()[0])
        if issues:
            raise HTTPException(422, " ".join(issues))
        stage = (
            "annotated"
            if payload.action == "blind"
            else "flagged"
            if payload.action == "flag"
            else "completed"
        )
        db.execute(
            "INSERT INTO events(jd_id,stage,payload,created) VALUES(?,?,?,?)",
            (
                jd_id,
                stage,
                json.dumps({**payload.model_dump(), "skills": [s.model_dump() for s in valid]}),
                datetime.now(UTC).isoformat(),
            ),
        )
    return get_review(jd_id)


DOCUMENTS = {
    "architecture": ("Architecture", ROOT / "docs/architecture.md"),
    "evaluation": ("Evaluation methodology", ROOT / "docs/evaluation_policy.md"),
    "findings": ("Validation and limitations", ROOT / "docs/findings.md"),
    "review": ("Human-review methodology", ROOT / "engineering/review-guide.md"),
    "setup": ("Setup and deployment", ROOT / "studio/README.md"),
}


@app.get("/api/documents")
def documents():
    return [
        {
            "id": k,
            "title": v[0],
            "text": PUBLIC_DOCUMENTS[k]
            if PUBLIC and k in PUBLIC_DOCUMENTS
            else v[1].read_text(encoding="utf-8"),
        }
        for k, v in DOCUMENTS.items()
    ]


PUBLIC_DOCUMENTS = {
    "setup": """# Using the public demo

The Playground runs deterministic extraction against the job text you enter and returns supporting
quotes. Overview and Experiment Lab show previously recorded measurements. Dataset Explorer offers
synthetic demonstration records. Review edits and provider assistance are disabled in this demo.

Recorded metrics load independently of the live extractor. The extractor and dataset requests may
take a moment after inactivity. If a request times out, use Retry once the service has started.
""",
    "evaluation": """# Evaluation methodology

Freeze a prediction-blind reference with required and optional taxonomy skills and verbatim evidence.
Normalize approved aliases before scoring. Unsupported predictions and terms outside the vocabulary
count as false positives. Missing required tags count as false negatives. Exact match requires
all required skills and zero unsupported predictions. The primary score excludes supported preferences.
""",
    "findings": """# Validation and limitations

Official jobs informed development. The first pass on a distinct synthetic holdout tests unfamiliar
wording. The extractor missed indirect requirements and did not route those misses to review.
The official frozen reference remains AI-assisted. Before production, validate on representative
descriptions with independently adjudicated labels and compare per-role recall and false positives.
""",
    "review": """# Human-review methodology

Save an initial annotation against the source before revealing the frozen reference. Compare
required and optional skills with verbatim evidence, resolve disagreements, and record the
adjudicator's rationale. A flagged decision needs further review. Export only completed adjudications.
""",
}


@app.get("/{path:path}", include_in_schema=False)
def client(path: str):
    index = DIST / "index.html"
    if PUBLIC and not path and not index.is_file():
        return {
            **health(),
            "service": app.title,
            "health": "/api/health",
            "demo": "https://skill-reliability-studio.pages.dev/",
        }
    asset = (DIST / path).resolve()
    if asset.is_relative_to(DIST) and asset.is_file():
        return FileResponse(asset)
    if path.startswith(("api/", "assets/")) or not index.is_file():
        raise HTTPException(404, "Resource not found.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
