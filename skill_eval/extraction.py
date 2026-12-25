"""Conservative, description-only extraction. No scoring or annotation inputs."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Literal

from .contracts import Contract, Job, NonBlank, Skill, key
from .data import Taxonomy, verify_skills

# Keep dots inside Node.js and React.js. Preserve source text for evidence.
BREAK = re.compile(
    r"(?<=[.!?])\s+|[\r\n;]+|,\s*(?=(?:but |while )?(?:no |not |optional:|preferred:|required:))",
    re.I,
)
REQUIRED = re.compile(
    r"\b(?:required (?:skills|qualifications)|requirements?|must[- ]haves?|essential|"
    r"responsibilities|duties|qualifications|what you.ll do)\s*:|"
    r"\b(?:you['’]ll|you (?:must|will|need|should)|we (?:require|need)|must know|must have|"
    r"must be|experience (?:in|with)|proficien(?:t in|cy in)|strong knowledge of|"
    r"mandatory|required|essential)\b"
)
OPTIONAL = re.compile(
    r"\b(?:bonus|preferred|optional|nice[- ]to[- ]have|desirable|helpful|a plus|"
    r"not a must|advantageous)\b"
)
NEGATED = re.compile(
    r"\b(?:no|without|never|neither|do not|don't|not(?! a must\b)|isn't required|isn’t required)\b"
)
CONTEXT = re.compile(
    r"^(?:about (?:us|the company)|benefits|perks|our (?:company|platform|team|clients?|"
    r"customers?|analysts?|product|stack)|the (?:company|team|client)|we (?:use|build|sell|offer))\b"
)
HEADER = re.compile(
    r"^(?:(?:your|key|job|role|minimum|core|technical|basic|essential|daily) )*"
    r"(requirements?|required(?: skills)?|qualifications|must[- ]haves?|responsibilities|duties|"
    r"preferred(?: skills)?|optional|nice[- ]to[- ]have|benefits|about us|perks)\s*:?$"
)
ALTERNATIVE = re.compile(r"\bor\b")
DUTY = re.compile(
    r"\b(?:you will|you'll|responsibilities|duties)\b.*\b(?:write|draft|compose|author)\w*\b.*\b(?:articles?|posts?|guides?|pages?|content|blogs?)\b"
)
SHORT_CONTEXT = {
    "ts": r"typescript|javascript|react|frontend|angular|web development",
    "js": r"javascript|typescript|react|frontend|html|node\.?js|web development",
    "wp": r"wordpress|blog|cms|website|content writing",
    "ml": r"machine learning|python|data science|pytorch|training models?|statistics",
    "node": r"node\.js|javascript|backend|express|rest apis?|typescript",
    "r": r"python|statistics|data analysis|statistical|rstudio|programming",
}
SEPARATORS = re.compile(r"[\s\u2010-\u2015_-]+")


def surface(value: str) -> str:
    return SEPARATORS.sub(" ", key(value)).strip()


class Finding(Contract):
    term: NonBlank
    reason: NonBlank
    evidence: NonBlank | None = None


class Extraction(Contract):
    jd_id: NonBlank
    accepted: list[Skill]
    review: list[Finding]
    rejected: list[Finding]


def classify(text: str, section: str) -> str:
    if CONTEXT.search(text):
        return "context"
    if NEGATED.search(text):
        return (
            "review"
            if OPTIONAL.search(text) or re.search(r"\b(?:and|but|while)\b", text)
            else "negated"
        )
    if re.search(
        r"\b(?:used to|formerly|historically|legacy|prior employer|"
        r"(?:migrat\w*|mov\w*|transition\w*|switch\w*) (?:away )?from|phasing out)\b",
        text,
    ):
        return "review"
    if OPTIONAL.search(text):
        if REQUIRED.search(text) and re.search(r"\b(?:and|but|while)\b", text):
            return "review"
        return "optional"
    if REQUIRED.search(text):
        return "required"
    return section


class Extractor:
    """Compile longest-first taxonomy patterns once per batch."""

    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        self.terms: dict[str, str] = {}
        for spelling, canonical in (taxonomy.names | taxonomy.aliases).items():
            normalized = surface(spelling)
            if not normalized or self.terms.setdefault(normalized, canonical) != canonical:
                raise ValueError(f"Ambiguous punctuation normalization: {spelling}")
        choices = "|".join(
            re.escape(term) for term in sorted(self.terms, key=lambda v: (-len(v), v))
        )
        self.matcher = re.compile(r"(?<![\w+#])(?:" + choices + r")(?![\w+#])")

    def resolve(self, spelling: str) -> str | None:
        return self.terms.get(surface(spelling))

    def extract(self, job: Job) -> Extraction:
        accepted: dict[str, Skill] = {}
        review: list[Finding] = []
        rejected: list[Finding] = []
        blocked = set()
        section = "context"
        header_start: int | None = None
        start = 0
        possible_duties = []
        for number, piece in enumerate(BREAK.split(job.description), 1):
            quote = piece.strip().lstrip("-•* ").strip()
            if not quote:
                continue
            position = job.description.index(quote, start)
            start = position + len(quote)
            text = surface(quote)
            heading = HEADER.fullmatch(text)
            if heading:
                section = classify(heading[1] + ":", "context")
                header_start = position
                continue
            if text.endswith(":") and not self.matcher.search(text):
                section = "review"
                header_start = position
                continue
            if DUTY.search(text) and not NEGATED.search(text):
                possible_duties.append(quote)
            matches = list(self.matcher.finditer(text))
            if not matches:
                continue
            mode = classify(text, section)
            if len(matches) > 1 and OPTIONAL.search(text) and REQUIRED.search(text):
                mode = "review"
            evidence = quote
            if header_start is not None and mode == section:
                evidence = job.description[header_start:start]
            if mode in ("required", "optional") and ALTERNATIVE.search(text):
                if len(matches) == 2 and re.fullmatch(
                    r"\s+or\s+", text[matches[0].end() : matches[1].start()]
                ):
                    mode = "alternative"
                else:
                    mode = "review"
            for match in matches:
                token = match.group()
                name = self.terms[token]
                if mode == "context" or mode == "negated":
                    rejected.append(Finding(term=name, reason=mode, evidence=evidence))
                    if mode == "negated":
                        blocked.add(name)
                    continue
                if mode == "review" or (
                    token in SHORT_CONTEXT
                    and not re.search(r"\b(?:" + SHORT_CONTEXT[token] + r")\b", text)
                ):
                    review.append(
                        Finding(
                            term=name, reason="uncertain scope or abbreviation", evidence=evidence
                        )
                    )
                    continue
                modality: Literal["required", "optional"] = (
                    "required" if mode == "required" else "optional"
                )
                item = Skill(
                    skill=name,
                    modality=modality,
                    evidence=evidence,
                    alternative_group=f"choice-{number}" if mode == "alternative" else None,
                    note="One acceptable alternative" if mode == "alternative" else None,
                )
                previous = accepted.get(name)
                if previous and (previous.modality, previous.alternative_group) != (
                    modality,
                    item.alternative_group,
                ):
                    blocked.add(name)
                else:
                    accepted[name] = item

        for name in sorted(blocked & accepted.keys()):
            item = accepted.pop(name)
            review.append(Finding(term=name, reason="conflicting evidence", evidence=item.evidence))

        groups: dict[str, list[str]] = defaultdict(list)
        for item in accepted.values():
            if item.alternative_group:
                groups[item.alternative_group].append(item.skill)
        for names in groups.values():
            if len(names) == 1:
                item = accepted.pop(names[0])
                review.append(
                    Finding(
                        term=item.skill, reason="incomplete alternative", evidence=item.evidence
                    )
                )

        if self.taxonomy.resolve("Content Writing") and "Content Writing" not in accepted:
            for quote in possible_duties:
                review.append(
                    Finding(
                        term="Content Writing",
                        reason="possible implicit writing duty",
                        evidence=quote,
                    )
                )
        valid, issues = verify_skills(job, list(accepted.values()), self.taxonomy)
        if issues:
            raise ValueError(f"{job.jd_id}: invalid extraction: {issues}")
        return Extraction(jd_id=job.jd_id, accepted=valid, review=review, rejected=rejected)

    def audit_predictions(self, extraction: Extraction, raw: str) -> list[Finding]:
        """Explain exclusions after the description-only result has been finalized."""
        supported = {item.skill for item in extraction.accepted}
        rejected = []
        seen = set()
        for token in raw.split(";") if raw.strip() else []:
            canonical = self.resolve(token)
            identity = canonical or key(token)
            if identity in seen:
                reason = "duplicate"
            elif not canonical:
                reason = "outside taxonomy"
            elif canonical not in supported:
                reason = "no verified role evidence"
            else:
                seen.add(identity)
                continue
            seen.add(identity)
            rejected.append(Finding(term=token.strip(), reason=reason))
        return rejected
