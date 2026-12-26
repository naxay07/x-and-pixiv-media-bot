"""Work out which tag a message means, allowing for typos and initials."""

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Match:
    tag: str | None = None
    suggestions: list[str] = field(default_factory=list)


def words(text: str) -> list[str]:
    """Lower-case words without accents; dotted and dotless i are the same."""
    text = unicodedata.normalize("NFKD", text.replace("ı", "i").replace("İ", "i").casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", text)


def key(text: str) -> str:
    return "".join(words(text))


def distance(a: str, b: str) -> int:
    """Edits between two strings, a swap of neighbouring letters counting as one."""
    before, prev = [], list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            cost = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, before[j - 2] + 1)
            row.append(cost)
        before, prev = prev, row
    return prev[-1]


def allowed_typos(length: int) -> int:
    return 0 if length <= 3 else 1 if length <= 7 else 2 if length <= 12 else 3


def numbers(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def match(text: str, tags: list[str]) -> Match:
    wanted = key(text)
    if not wanted:
        return Match(suggestions=list(tags))

    exact = [t for t in tags if key(t) == wanted]
    if exact:
        return Match(exact[0])

    initials = [t for t in tags if len(words(t)) > 1 and "".join(w[0] for w in words(t)) == wanted]
    if initials:
        return Match(initials[0]) if len(initials) == 1 else Match(suggestions=initials)

    def score(tag: str) -> int:
        reordered = distance("".join(sorted(words(text))), "".join(sorted(words(tag))))
        return min(distance(wanted, key(tag)), reordered)

    scores = {t: score(t) for t in tags}
    ranked = sorted(tags, key=lambda t: (not set(words(t)) & set(words(text)), scores[t]))
    close = [
        t for t in tags
        if scores[t] <= allowed_typos(min(len(wanted), len(key(t)))) and numbers(t) == numbers(text)
    ]
    if close:
        best = min(scores[t] for t in close)
        winners = [t for t in close if scores[t] == best]
        if len(winners) == 1:
            return Match(winners[0])
        return Match(suggestions=winners)
    return Match(suggestions=ranked)
