"""Key words of a document: its tags plus the most significant terms of its text (OCR included).

Plain frequency over the document's own text, without French and English stop words, numbers or very short tokens;
two-word expressions that come back several times are kept too ("bon commande", "révision prix"). Computed on demand,
nothing is stored, no AI call.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

STOP = set("""
a à au aux avec ce ces cet cette d dans de des du elle en et être eux il ils je la le les leur leurs lui ma mais me même
mes moi mon ne nos notre nous on ou où par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre
vous y été est sont sera ont avait avoir fait faire plus moins tout tous toute toutes très peut cas lors afin ainsi
selon entre sans sous chez dont celui celle ceux celles cela ceci si non oui aussi donc puis car comme alors bien
the and for with that this from are was were will have has had not you your our their they them its into than then
of to in on at by an or be as is it if no yes all any can may such per
page pages date total article objet monsieur madame cordialement
""".split())
TOKEN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{2,}")


def _norm(word: str) -> str:
    w = word.lower().strip("'’-")
    return w.split("'")[-1].split("’")[-1]


def keywords(text: str | None, limit: int = 20) -> list[dict]:
    if not text:
        return []
    words = [_norm(w) for w in TOKEN.findall(text[:400_000])]
    words = [w for w in words if len(w) >= 4 and w not in STOP and not w.isdigit()]
    if not words:
        return []
    single = Counter(words)
    pairs = Counter(f"{a} {b}" for a, b in zip(words, words[1:], strict=False) if a != b)
    scored = [(term, n, n * 1.0) for term, n in single.items() if n >= 2 or len(single) < 40]
    scored += [(term, n, n * 1.6) for term, n in pairs.items() if n >= 2]
    scored.sort(key=lambda x: (-x[2], x[0]))
    out: list[dict] = []
    seen: set[str] = set()
    for term, n, _ in scored:
        key = unicodedata.normalize("NFKD", term)
        if key in seen:
            continue
        seen.add(key)
        out.append({"term": term, "count": n})
        if len(out) >= limit:
            break
    return out
