
# Studio architecture

```mermaid
flowchart LR
    Client["React Studio"] --> API["FastAPI"]
    API --> Extract["Python extractor<br/>Clause parsing, taxonomy, evidence"]
    Extract --> Findings["Required, optional, alternatives,<br/>exclusions and review flags"]
    API -. "Optional private mode" .-> Provider["LangChain + LangGraph<br/>Structured extraction and verification"]
    Provider --> Findings
    API --> Report["Recorded evaluation artifacts"]
    API --> Store["Private SQLite review history"]
    Store --> Blind["Save independent annotation"]
    Blind --> Adjudicate["Reveal reference and adjudicate"]
    Adjudicate --> Export["Completed decisions in JSONL"]
    Frozen["Frozen reference and model tags"] --> Offline["Offline evaluator"]
    Offline --> Report
```

The API compiles the approved taxonomy once per process. Extraction accepts description text and an optional list of candidate tags to audit. Candidate tags are checked after extraction. Every accepted item includes a source quote and character offsets. The extractor raises review flags for uncertainty it detects. The holdout demonstrates that unfamiliar phrasing can escape those checks.

The review workflow saves append-only SQLite events. A version check prevents one revision from overwriting a concurrent decision. An initial blind save unlocks the reference in the workbench. Adjudications export as candidates for the existing freeze workflow. The Studio reports local completion separately from the independent verification count of the frozen benchmark.

The public image contains synthetic source records and official aggregate measurements. The official CSV, descriptions, raw prediction records, review database, and provider configuration are omitted from the image. Public routes enforce the same boundary.
