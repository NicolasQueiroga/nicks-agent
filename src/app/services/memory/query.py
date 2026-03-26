"""Query expansion for hybrid search — stop words and keyword extraction.

Extracts significant keywords from a query for PostgreSQL full-text search.
Stop words for both Portuguese (BR) and English are filtered to improve
BM25 precision.  Portuguese is the primary language; English is included
because the agent may store technical terms in English.
"""

import re

# fmt: off
PORTUGUESE_STOP_WORDS: frozenset[str] = frozenset({
    "a", "ao", "aos", "aquela", "aquelas", "aquele", "aqueles", "aquilo",
    "as", "até", "com", "como", "da", "das", "de", "dela", "delas",
    "dele", "deles", "depois", "do", "dos", "e", "ela", "elas", "ele",
    "eles", "em", "entre", "era", "essa", "essas", "esse", "esses",
    "esta", "estas", "este", "estes", "estou", "eu", "foi", "for",
    "foram", "há", "isso", "isto", "já", "lhe", "lhes", "mais", "mas",
    "me", "mesmo", "meu", "meus", "minha", "minhas", "muito", "na",
    "nas", "não", "nem", "no", "nos", "nós", "nossa", "nossas", "nosso",
    "nossos", "num", "numa", "nuns", "numas", "o", "os", "ou", "para",
    "pela", "pelas", "pelo", "pelos", "por", "pra", "pro", "qual",
    "quando", "que", "quem", "são", "se", "sem", "ser", "seu", "seus",
    "sou", "sua", "suas", "só", "também", "te", "tem", "tinha", "tô", "tu",
    "tua", "tuas", "tudo", "um", "uma", "umas", "uns", "vai", "você",
    "vocês",
})

ENGLISH_STOP_WORDS: frozenset[str] = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "done", "each", "for", "from", "get",
    "got", "had", "has", "have", "he", "her", "here", "him", "his", "how", "i",
    "if", "in", "into", "is", "it", "its", "just", "let", "may", "me", "might",
    "mine", "more", "most", "much", "must", "my", "no", "nor", "not", "now",
    "of", "on", "only", "or", "other", "our", "out", "own", "per", "put",
    "say", "she", "should", "so", "some", "still", "such", "take", "than",
    "that", "the", "their", "them", "then", "there", "these", "they", "this",
    "those", "through", "to", "too", "under", "until", "up", "upon", "us",
    "very", "was", "we", "well", "were", "what", "when", "where", "which",
    "while", "who", "whom", "why", "will", "with", "would", "yet", "you",
    "your",
})
# fmt: on

# Merged set — PT-BR primary, English for technical terms
STOP_WORDS: frozenset[str] = PORTUGUESE_STOP_WORDS | ENGLISH_STOP_WORDS

_WORD_RE = re.compile(r"[\w]+", re.UNICODE)

# Minimum keyword length — shorter words are rarely meaningful in search
_MIN_KEYWORD_LEN = 3


def extract_keywords(query: str) -> list[str]:
    """Extract significant keywords from a search query.

    Tokenises the input, strips stop words and short tokens, and returns
    the remaining keywords in order.  Returns an empty list if no
    significant keywords remain.

    Args:
        query: Raw user query string.

    Returns:
        List of lowercase keywords suitable for FTS search.
    """
    tokens = _WORD_RE.findall(query.lower())
    return [t for t in tokens if t not in STOP_WORDS and len(t) >= _MIN_KEYWORD_LEN]


def build_tsquery(keywords: list[str]) -> str:
    """Build a PostgreSQL tsquery string from keywords.

    Joins keywords with ``|`` (OR) for broader matching.  Returns empty
    string if no keywords (caller should fall back to semantic-only).

    Example::

        build_tsquery(["corinthians", "joga"]) → "corinthians | joga"
    """
    if not keywords:
        return ""
    # Escape single quotes to prevent injection
    safe = [kw.replace("'", "''") for kw in keywords]
    return " | ".join(safe)
