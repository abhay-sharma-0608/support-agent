"""Finds the policy sections that best match a question (BM25 ranking, no AI)."""
import math
import re
from collections import Counter
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "policies"
SKIP = set("a an and are be but by can do for from get has have how i in is it its me my of on or our so that the "
           "this to was we what when will with you your".split())


def words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in SKIP:
            continue
        for end in ("ing", "ed", "es", "s"):
            if w.endswith(end) and len(w) - len(end) >= 4:
                w = w[: -len(end)]
                break
        out.append(w.rstrip("e") if len(w) > 4 else w)
    return out


@cache
def sections() -> list[dict]:
    out = []
    for path in sorted(FOLDER.glob("*.md")):
        title, *parts = re.split(r"^## ", path.read_text("utf-8"), flags=re.M)
        for part in parts:
            heading, text = part.split("\n", 1)
            out.append({"title": f"{title.strip('# \n')}: {heading.strip()}", "text": " ".join(text.split())})
    return out


def search(query: str, limit: int = 3) -> list[dict]:
    docs = [Counter(words(s["title"] + " " + s["title"] + " " + s["text"])) for s in sections()]
    average = sum(d.total() for d in docs) / len(docs)
    scores = []
    for section, doc in zip(sections(), docs):
        score = 0.0
        for w in set(words(query)):
            found = sum(w in d for d in docs)
            if doc[w]:
                rarity = math.log(1 + (len(docs) - found + 0.5) / (found + 0.5))
                score += rarity * doc[w] * 2.5 / (doc[w] + 1.5 * (0.25 + 0.75 * doc.total() / average))
        scores.append((score, section))
    return [s for score, s in sorted(scores, key=lambda x: -x[0])[:limit] if score > 0]
