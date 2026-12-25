# Evaluation methodology

1. Read a prediction-blind export of the descriptions. Require verbatim evidence for approved taxonomy skills. Explicit requirements and direct core duties are required. Explicit preferences are optional, including when a title or related duty suggests the skill. Generic context and negated or adjacent skills are excluded.
2. Freeze the reference before inspecting predictions. Normalize Unicode, case, and whitespace, then resolve configured synonyms. Preserve meaningful punctuation and count each normalized prediction once per job.
3. Classify predicted required skills as true positives, unsupported or unknown predictions as false positives, and unpredicted required skills as false negatives. Supported optional predictions and optional omissions are tracked separately.
4. Sum counts across jobs before computing precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, missed-skill rate `FN/(TP+FN)`, and F1 `2TP/(2TP+FP+FN)`. An exact required match has neither unsupported predictions nor required omissions.

## Original model on all 50 jobs

Of 200 predictions, 20 were supported preferences and excluded from primary scoring. The remaining 180 predictions contain 150 correct required tags and 30 unsupported tags. Of 178 required skills, 28 were missed. Required-only F1 is 83.80% and 13 of 50 jobs are exact matches. Counting all preferences as targets gives 170/200 precision (85.00%) and 58/228 missed (25.44%). [Aggregate experiment table](../engineering/results/development/experiments.csv)

An alias-aware taxonomy filter addresses the 18 unmapped predictions. In a paired validation with at least 200 fresh representative jobs, have reviewers label requirements blind to system output. Target zero unmapped predictions, a precision gain of at least five points, and a required-recall loss of at most one point. Check per-role recall and optional coverage as well as request latency.

The original evaluation used a frozen AI-assisted reference. Zero of the 50 jobs have independent human sign-off. One inferred required skill is a judgment call. The 12-case synthetic holdout and a separate 20-case synthetic diagnostic expose weaker recall on unfamiliar phrasings. Those cases test transfer of the rules and are too small and artificial to estimate real-world hiring outcomes.
