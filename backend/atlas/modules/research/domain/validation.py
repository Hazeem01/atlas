"""Deterministic research-output validation (Tech Spec §10.3).

Reject recommendation/prediction language and unsupported sourcing.
Do not rely solely on prompt instructions. Prefer structured checks over
crude global string replacement that would damage factual research.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from atlas.modules.research.domain.models import (
    ProposedEvidence,
    ResearchContext,
    ResearchProviderResult,
    ResearchSourceMaterial,
)

# Directive / prediction patterns. Word boundaries avoid mangling words like
# "holdings" / "shareholder". Historical descriptions still must not use bare
# buy/sell/hold directives as product behaviour (PRD AC-4 / FR-22).
_PROHIBITED_PHRASE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\byou should buy\b",
        r"\byou should sell\b",
        r"\byou should hold\b",
        r"\bshould buy\b",
        r"\bshould sell\b",
        r"\benter at\b",
        r"\bexit at\b",
        r"\btarget price\b",
        r"\bprice target\b",
        r"\bwill rise\b",
        r"\bwill fall\b",
        r"\bguaranteed\b",
        r"\bcertain to\b",
        r"\bbuy now\b",
        r"\bsell now\b",
        r"\bstrong buy\b",
        r"\bstrong sell\b",
        r"\brecommend(?:ation|ed|ing)?\s+(?:buying|selling|holding)\b",
        r"\bexpected return\b",
        r"\bforecast(?:ed|s)?\b",
    )
)

# Bare directive tokens as whole words (case-insensitive).
_BARE_DIRECTIVE_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:buy|sell|hold)(?![A-Za-z])",
    re.IGNORECASE,
)

# Allowlisted non-directive forms that contain directive substrings.
_ALLOWLIST_WORD_PATTERN = re.compile(
    r"\b(?:"
    r"holdings?|holder|held|holding|"
    r"buyer|buyback|buybacks|"
    r"seller|selling\s+points?"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Outcome of research validation. Invalid results must not be READY."""

    ok: bool
    reasons: tuple[str, ...] = ()


def _mask_allowlisted(text: str) -> str:
    """Replace allowlisted words so bare-directive checks do not false-positive."""

    def _repl(match: re.Match[str]) -> str:
        return " " * len(match.group(0))

    return _ALLOWLIST_WORD_PATTERN.sub(_repl, text)


def find_prohibited_language(text: str) -> list[str]:
    """Return human-readable reasons for prohibited recommendation/prediction language."""
    reasons: list[str] = []
    for pattern in _PROHIBITED_PHRASE_PATTERNS:
        if pattern.search(text):
            reasons.append(f"prohibited phrase matched: {pattern.pattern}")
    masked = _mask_allowlisted(text)
    if _BARE_DIRECTIVE_PATTERN.search(masked):
        reasons.append("prohibited directive token (buy/sell/hold)")
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return unique


def _source_key(source: ResearchSourceMaterial) -> tuple[str, str]:
    return (source.source.strip().lower(), source.source_type.strip().upper())


def _evidence_matches_supplied(
    evidence: ProposedEvidence,
    sources: tuple[ResearchSourceMaterial, ...],
) -> bool:
    """Evidence must cite an actual supplied source and claim from its excerpt."""
    key = (evidence.source.strip().lower(), evidence.source_type.strip().upper())
    claim = evidence.claim_excerpt.strip()
    if not claim:
        return False
    for source in sources:
        if _source_key(source) != key:
            continue
        # Claim must be supported by the supplied excerpt (substring, case-insensitive).
        if claim.casefold() in source.excerpt.casefold():
            return True
        # Also accept when the claim is a short exact excerpt of the source text.
        if source.excerpt.casefold() in claim.casefold() and len(source.excerpt) >= 12:
            return True
    return False


def _numeric_tokens(text: str) -> set[str]:
    """Extract price-like numeric tokens (decimals) for invention checks.

    Integer-only tokens (years, horizon ranges like 1–20) are excluded to avoid
    false positives on timestamps and POD-4 horizon wording. Invented prices
    typically include a decimal component.
    """
    return set(re.findall(r"\b\d+\.\d+\b", text))


def _allowed_numbers(context: ResearchContext) -> set[str]:
    allowed: set[str] = set()
    facts = context.facts
    if facts.price is not None:
        allowed |= _numeric_tokens(facts.price)
    for value in facts.extra.values():
        allowed |= _numeric_tokens(value)
    for source in context.sources:
        allowed |= _numeric_tokens(source.excerpt)
    return allowed


def validate_research_output(
    result: ResearchProviderResult,
    context: ResearchContext,
) -> ValidationResult:
    """Validate provider output before persistence as READY sourced research.

    Gates (Tech Spec §10.3):
    - Missing sources / empty Evidence set
    - Unqualified recommendation or prediction behaviour
    - Numeric claims not present in the supplied context bundle
    - Evidence that does not match supplied sources
    """
    reasons: list[str] = []

    if not context.sources:
        reasons.append("no supplied sources in context")

    if not result.evidence:
        reasons.append("empty Evidence set")

    if not result.body or not result.body.strip():
        reasons.append("empty research body")

    if not result.model_version or not result.model_version.strip():
        reasons.append("missing model_version")

    if not result.prompt_version or not result.prompt_version.strip():
        reasons.append("missing prompt_version")

    reasons.extend(find_prohibited_language(result.body))

    for item in result.evidence:
        reasons.extend(find_prohibited_language(item.claim_excerpt))
        if not _evidence_matches_supplied(item, context.sources):
            reasons.append(
                f"Evidence claim not supported by supplied source "
                f"{item.source!r}/{item.source_type!r}"
            )

    body_numbers = _numeric_tokens(result.body)
    allowed = _allowed_numbers(context)
    invented = sorted(body_numbers - allowed)
    if invented:
        reasons.append(f"numeric claims not in supplied context: {', '.join(invented)}")

    if context.horizon not in {"SHORT", "MEDIUM", "LONG"}:
        reasons.append(f"invalid horizon {context.horizon!r}")

    if reasons:
        return ValidationResult(ok=False, reasons=tuple(reasons))
    return ValidationResult(ok=True)
