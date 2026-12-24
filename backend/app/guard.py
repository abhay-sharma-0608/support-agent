"""Checks the AI's reply against what the tools really returned, before the customer sees it.

Customers can paste text that looks like a tool result, and the AI may believe it. This code only trusts real results.
"""
import json
import re

MONEY = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:₹|/-|rs\b|inr\b|rupees?\b|rupaye\b)", re.I)
DONE = re.compile(r"\b(?:is|are|was|were|has|have|been|got|now|already|successfully)\s+(?:been\s+|now\s+|already\s+|successfully\s+)*"
                  r"(approved|refunded|credited|cancell?ed)\b", re.I)
LINK = re.compile(r"https?://|\bwww\.", re.I)
FALLBACK = "I can't confirm that. Refunds and cancellations only happen after our staff approve them, and they reply in this chat."


def _facts(value, found: set[str]) -> set[str]:
    """What the results prove: a refund was approved, an order was cancelled."""
    if isinstance(value, dict):
        if value.get("status") == "approved":
            found.add("approved")
            found.add("cancelled" if value.get("kind") == "cancel" else "refunded")
        if value.get("status") == "cancelled":
            found.add("cancelled")
        if value.get("refunded") is True:
            found |= {"approved", "refunded"}
    for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else []:
        _facts(v, found)
    return found


def problem(reply: str, history: list[dict]) -> str | None:
    """Why this reply can't be sent, or None if it's fine."""
    results = [json.loads(s["result"][0]["text"]) for s in history if s.get("type") == "function_result"]
    known = {n.replace(",", "") for n in re.findall(r"\d[\d,]*", json.dumps(results, ensure_ascii=False))}
    for groups in MONEY.findall(reply):
        amount = "".join(groups).replace(",", "")
        if amount not in known:
            return f"it mentions ₹{amount}, which no tool returned"
    facts = _facts(results, set())
    for word in DONE.findall(reply):
        word = word.lower().replace("canceled", "cancelled").replace("credited", "refunded")
        if word not in facts:
            return f"it says something is {word}, but no tool shows that"
    return "it contains a link" if LINK.search(reply) else None
