"""Bilingual (Portuguese / English) language detection for analytics queries."""

from __future__ import annotations

import re

from backend.models import Language

_PT_ACCENT_RE = re.compile(r"[áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]")
_WORD_RE = re.compile(r"\b\w+\b", re.UNICODE)

_PT_KEYWORDS: frozenset[str] = frozenset(
    {
        "vendas",
        "receita",
        "faturamento",
        "margem",
        "cenário",
        "cenario",
        "simule",
        "simulação",
        "simulacao",
        "região",
        "regiao",
        "clientes",
        "qual",
        "quais",
        "quanto",
        "mês",
        "mes",
        "últimos",
        "ultimos",
        "produto",
        "produtos",
        "aumento",
        "aumentar",
        "reduzir",
        "impacto",
        "projete",
        "categoria",
        "média",
        "media",
    }
)

_EN_KEYWORDS: frozenset[str] = frozenset(
    {
        "sales",
        "revenue",
        "margin",
        "scenario",
        "simulate",
        "simulation",
        "region",
        "customers",
        "what",
        "which",
        "how",
        "month",
        "last",
        "product",
        "products",
        "increase",
        "decrease",
        "forecast",
        "impact",
        "average",
        "category",
    }
)


def detect_language(text: str, hint: Language | None = None) -> Language:
    """Detect whether an analytics query is Portuguese ('pt') or English ('en').

    Uses a valid explicit hint ('pt' or 'en') first. Otherwise scores Portuguese
    diacritics and domain keywords against English domain keywords. Ties default
    to 'pt' when Portuguese cues are present, else 'en'.
    """
    if hint in ("pt", "en"):
        return hint

    if not text or not text.strip():
        return "en"

    accent_matches = len(_PT_ACCENT_RE.findall(text))
    tokens = [tok.lower() for tok in _WORD_RE.findall(text)]

    pt_keyword_hits = sum(1 for tok in tokens if tok in _PT_KEYWORDS)
    en_keyword_hits = sum(1 for tok in tokens if tok in _EN_KEYWORDS)

    pt_score = accent_matches + pt_keyword_hits
    en_score = en_keyword_hits

    if pt_score > en_score:
        return "pt"
    if en_score > pt_score:
        return "en"
    return "pt" if pt_score > 0 else "en"
