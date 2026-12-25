# Reproduction and test evidence

## Synthetic holdout

After installing the project and downloading the approved local vocabulary as described in the [README](../README.md), run this Python snippet from the repository root. It checks the frozen fixture hash, replays the combined extraction arm, and scores the predictions without a provider call.

```python
from pathlib import Path

from skill_eval.data import load_policy
from skill_eval.evaluate import evaluate
from skill_eval.experiments import HOLDOUT_HASH, challenge, transform
from skill_eval.extraction import Extractor

taxonomy, policy = load_policy(Path("data/skill-list.csv"), Path("config/evaluation_policy.json"))
rows, reference = challenge(Path("engineering/holdout.jsonl"), taxonomy, policy, HOLDOUT_HASH)
predictions, _ = transform(rows, Extractor(taxonomy), "combined")
_, metrics = evaluate(predictions, reference, taxonomy)
result = metrics["required_only"]
assert (result["tp"], result["fp"], result["fn"]) == (19, 0, 6)
print(result)
```

The approved vocabulary SHA-256 is `9f78f1822dce52cbe2492b54c70006fad7a77334e1b074411f4e28db982fcec2`. The original 50-description replay requires the organizer predictions and the private frozen snapshot. In the authorized private workspace, the frozen archive command reproduced the labels, metrics, error ledger, and one-page report byte for byte. The portfolio records the verified aggregate counts.

## Recorded acceptance checks

| Check | Observed result | Context |
| --- | --- | --- |
| Core regression suite | 41 passed | Original local workspace with authorized inputs and mocked provider responses |
| Studio API suite | 8 passed | Local extraction, evidence offsets, review persistence, and data boundaries |
| Chromium integration and visual checks | 16 passed | Built app over loopback |
| Firefox and WebKit acceptance | 6 workflows per engine passed | Built local app |
| Source build | TypeScript and Vite passed | Local production build |

The portfolio includes the test source. Full original-data and private-workspace checks need the omitted inputs. The fixture-based commands in the README can run from this checkout. Automated browser exercises measure workflow behavior. They provide no evidence of customer adoption, hiring improvement, or production readiness.
