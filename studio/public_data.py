"""Stage allowlisted public artifacts for the container image."""

import csv
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

target = Path(sys.argv[1])
for name in ("challenge", "transfer", "holdout"):
    sample = Path("engineering") / f"{name}.jsonl"
    out = target / sample
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(sample, out)
    folder = Path("engineering/results") / name
    for filename in ("decisions.jsonl", "labels.csv", "experiments.csv"):
        out = target / folder / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / filename, out)
source = Path("engineering/results/development/experiments.csv")
out = target / source
out.parent.mkdir(parents=True, exist_ok=True)
with (
    source.open(encoding="utf-8", newline="") as stream,
    out.open("w", encoding="utf-8", newline="") as dest,
):
    reader = csv.DictReader(stream)
    writer = csv.DictWriter(
        dest, fieldnames=[field for field in reader.fieldnames or [] if field != "new_errors"]
    )
    writer.writeheader()
    for row in reader:
        del row["new_errors"]
        writer.writerow(row)
with Path("engineering/results/errors.csv").open(encoding="utf-8", newline="") as stream:
    counts = Counter(row["pattern"] for row in csv.DictReader(stream))
(target / "engineering/results/public-errors.json").write_text(json.dumps(counts), encoding="utf-8")
metrics = json.loads(
    Path("engineering/results/development/metrics.json").read_text(encoding="utf-8")
)
(target / "engineering/results/reference.json").write_text(
    json.dumps({"human_reviewed_descriptions": metrics["human_reviewed_descriptions"]}),
    encoding="utf-8",
)
