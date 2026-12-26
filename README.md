# Skill Reliability Studio

An evaluation workbench for teams that use skill tags to filter and rank job postings. Unsupported tags can pull in unsuitable results. Missing requirements can hide a role from qualified candidates. Studio lets teams inspect the evidence behind tags, compare candidate fixes, and record decisions that need human review.

![Studio overview showing original and development results alongside held-out recall](docs/images/overview.png)

## What the evaluation found

| Evaluation | Precision | Required recall | Scope |
| --- | ---: | ---: | --- |
| Original model | 83.33% (150/180) | 84.27% (150/178) | 50 organizer-supplied synthetic postings |
| Alias normalization and taxonomy filter | 92.59% (150/162) | 84.27% (150/178) | Replay on the same 50 postings |
| Combined extractor | 100.00% (177/177) | 99.44% (177/178) | Development sample used to tune rules |
| Combined extractor | 100.00% (19/19) | 76.00% (19/25) | Separately frozen 12-case synthetic holdout |

The original model missed 28 of 178 required skills (15.73%). The 30 false positives split into 18 out-of-taxonomy tags and 12 approved tags without role evidence. Normalizing aliases before applying the taxonomy filter removed all 18 unmapped tags while keeping all 150 correct required predictions on the original sample. Validate the change on a fresh representative sample with prediction-blind reviewers and a required-recall guardrail before rollout. [Evaluation method and limitations](docs/evaluation.md)

## How it works

The React client calls a same-origin FastAPI service. The Python extractor normalizes approved aliases, distinguishes requirements from preferences, and returns evidence spans. Optional LangChain and LangGraph steps produce and verify structured annotations with bounded retries and local checkpoints. A separate offline scorer compares the original predictions with a frozen reference. The local review workflow records an initial judgment before revealing the reference and exports completed adjudications. [Architecture diagram](studio/architecture.md) · [Engineering trade-offs](docs/architecture.md)

![Extraction playground with an original synthetic job description](docs/images/playground.png)

## Run it locally

Use Python 3.14, Node.js 24, and [uv](https://docs.astral.sh/uv/). From the repository root, download the approved vocabulary directly from its publisher into the ignored `data/` directory, then install and build the app.

```sh
curl --fail --location --create-dirs --output data/skill-list.csv https://www.insiderone.in/work-samples/ai-ml/skill-list.csv
uv sync --locked --extra ai --extra dev
uv pip install -r studio/requirements.txt
npm --prefix studio/web ci
npm --prefix studio/web run build
```

In PowerShell use `curl.exe` and `npm.cmd` for the commands above. Start the credential-free demo with `STUDIO_PUBLIC` set to `1`:

```sh
STUDIO_PUBLIC=1 uv run --no-sync python -m uvicorn studio.server:app --host 127.0.0.1 --port 41937
```

```powershell
$env:STUDIO_PUBLIC = '1'
uv run --no-sync python -m uvicorn studio.server:app --host 127.0.0.1 --port 41937
```

Open [Studio on loopback](http://127.0.0.1:41937). The demo includes synthetic records, aggregate results, and live deterministic extraction. [Setup and private-workspace prerequisites](studio/README.md)

## Reproduce and verify

- Run the prediction-blind workflow tests with `uv run --no-sync python -m pytest tests/test_workflow.py`.
- Run the data-independent scoring tests with `uv run --no-sync python -m pytest tests/test_evaluation.py -k "not official_end_to_end and not shipped_report"`.
- Replay the synthetic holdout and inspect the recorded browser and integration checks. [Reproduction and test evidence](docs/verification.md)

The reference labels are AI-assisted and have zero independent human sign-offs in the 50-job evaluation. Synthetic cases do not establish performance on live hiring traffic. The combined extractor misses indirect requirements and can fail to flag omissions. The repository includes aggregate organizer results, original synthetic cases, and application source. Organizer files and the anonymous assignment archive are kept separately.

## AI disclosure

The applicant directed the project scope, business objectives, engineering requirements, quality standards, and validation strategy, and reports that the project underwent human verification. Codex generated the implementation, evaluation methodology, annotations, analysis, and documentation under iterative applicant guidance. Independent sign-offs for the 50 reference annotations remain undocumented.
