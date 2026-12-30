"""Tokenization, normalization and stopword handling.

The same analyzer runs at index time and at query time, so a query term always
matches the way it was stored in the inverted index.
"""

from __future__ import annotations

import re
import unicodedata

# A token is a run of Unicode letters/digits (no underscores). Hyphens, dots and
# other punctuation split tokens: "state-of-the-art" -> state, of, the, art.
TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

MAX_TERM_LENGTH = 60

# A compact English stopword list. Stopwords are not stored in the index, but
# they keep their position slot so phrase queries stay accurate.
_STOPWORD_TEXT = """
a about above after again against all am an and any are as at be because been
before being below between both but by can could did do does doing down during
each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no
nor not now of off on once only or other our ours ourselves out over own same
she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was we were what when
where which while who whom why will with would you your yours yourself
yourselves
"""
STOPWORDS: frozenset[str] = frozenset(_STOPWORD_TEXT.split())


def normalize_token(token: str) -> str:
    """Unicode-normalize and case-fold a single token."""
    return unicodedata.normalize("NFKC", token).casefold()[:MAX_TERM_LENGTH]


def analyze(text: str, *, remove_stopwords: bool = True) -> list[tuple[str, int]]:
    """Return ``(term, position)`` pairs for ``text``.

    ``position`` is the index of the token in the full token stream (stopwords
    included), which lets phrase matching detect gaps left by removed stopwords.
    """
    if not text:
        return []
    normalized = unicodedata.normalize("NFKC", text).casefold()
    result: list[tuple[str, int]] = []
    for position, match in enumerate(TOKEN_RE.finditer(normalized)):
        term = match.group(0)[:MAX_TERM_LENGTH]
        if remove_stopwords and term in STOPWORDS:
            continue
        result.append((term, position))
    return result


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Return the list of index terms for ``text``."""
    return [term for term, _ in analyze(text, remove_stopwords=remove_stopwords)]
