"""The AI behind the agent. Every class here takes the chat history and returns the next steps in Gemini's format."""
import json
import re
import time

import httpx

from .config import settings


class ModelError(RuntimeError):
    pass


class Gemini:
    name = "gemini"
    label = "Google Gemini"

    def respond(self, system: str, history: list[dict], tools: list[dict]) -> list[dict]:
        try:
            r = httpx.post(
                settings.gemini_url, timeout=45,
                headers={"x-goog-api-key": settings.gemini_api_key, "Api-Revision": "2026-05-20"},
                json={"model": settings.gemini_model, "system_instruction": system, "input": history, "tools": tools, "store": False},
            )
            r.raise_for_status()
            steps = r.json()["steps"]
        except httpx.TimeoutException as e:
            raise ModelError("Gemini took too long to answer.") from e
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            raise ModelError("Gemini's free limit is used up for now." if code == 429 else f"Gemini returned an error ({code}).") from e
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise ModelError("Could not read an answer from Gemini.") from e
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            raise ModelError("Gemini returned an unexpected answer.")
        return steps


class ChatCompletions:
    """Groq and xAI's Grok are different companies, but both accept this request format."""
    LABELS = {"groq": "Groq", "grok": "Grok"}
    LONGEST_WAIT = 30  # seconds in total for one AI request, so short per-minute limits can clear

    def __init__(self, name: str):
        self.name, self.label = name, self.LABELS[name]
        self.key, self.model, self.url = (getattr(settings, f"{name}_{part}") for part in ("api_key", "model", "url"))

    def respond(self, system: str, history: list[dict], tools: list[dict]) -> list[dict]:
        body = {"model": self.model, "messages": [{"role": "system", "content": system}, *self._messages(history)],
                "tools": [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters")}} for t in tools]}
        try:
            r, left = self._post(body), self.LONGEST_WAIT
            for _ in range(4):
                wait = self._retry_after(r)
                if wait is None or wait > left:
                    break
                time.sleep(wait)
                left -= wait
                r = self._post(body)
            r.raise_for_status()
            return self._steps(r.json()["choices"][0]["message"])
        except httpx.TimeoutException as e:
            raise ModelError(f"{self.label} took too long to answer.") from e
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            raise ModelError({401: f"{self.label} didn't accept the API key.", 429: f"{self.label}'s limit is used up for now."}.get(
                code, f"{self.label} returned an error ({code}).")) from e
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise ModelError(f"Could not read an answer from {self.label}.") from e

    def _post(self, body: dict) -> httpx.Response:
        return httpx.post(self.url, timeout=45, headers={"Authorization": f"Bearer {self.key}"}, json=body)

    def _retry_after(self, r: httpx.Response) -> float | None:
        """Seconds to wait before another try, or None if trying again won't help."""
        if r.status_code == 400 and "failed_generation" in r.text:
            return 0  # the AI wrote a broken tool call
        try:
            return max(0.0, float(r.headers["retry-after"])) + 0.5 if r.status_code == 429 else None
        except (KeyError, ValueError):
            return None

    @staticmethod
    def _messages(history: list[dict]) -> list[dict]:
        messages: list[dict] = []
        for s in history:
            kind = s.get("type")
            if kind == "function_result":
                messages.append({"role": "tool", "tool_call_id": s["call_id"], "name": s["name"], "content": s["result"][0]["text"]})
            elif kind == "function_call":
                if not messages or messages[-1]["role"] != "assistant":
                    messages.append({"role": "assistant", "content": ""})
                args = s["arguments"] if isinstance(s["arguments"], dict) else {}
                messages[-1].setdefault("tool_calls", []).append(
                    {"id": s["id"], "type": "function", "function": {"name": s["name"], "arguments": json.dumps(args, ensure_ascii=False)}})
            elif kind in ("user_input", "model_output"):
                text = "".join(p.get("text", "") for p in s["content"])
                messages.append({"role": "user" if kind == "user_input" else "assistant", "content": text})
        return messages

    @staticmethod
    def _steps(message: dict) -> list[dict]:
        steps = []
        if message.get("content"):
            steps.append({"type": "model_output", "content": [{"type": "text", "text": message["content"]}]})
        for c in message.get("tool_calls") or []:
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except ValueError:
                args = None  # tools.run tells the AI what it got wrong
            steps.append({"type": "function_call", "id": c["id"], "name": c["function"]["name"], "arguments": args})
        return steps


class Practice:
    """Fixed rules that stand in for the AI, so the app can be tried and tested without a key. This is not AI."""
    name = "practice"
    label = None
    INTENTS = [
        ("person", r"\b(human|person|manager|someone|representative)\b"),
        ("cancel", r"\bcancel"),
        ("refund", r"\b(refund|return|money back|broken|broke|damaged|cracked|faulty|wrong item)\b"),
        ("orders", r"\b(where|track|status|show|my orders?|arriv\w*)\b"),
    ]

    def respond(self, system: str, history: list[dict], tools: list[dict]) -> list[dict]:
        start = max(i for i, s in enumerate(history) if s["type"] == "user_input")
        said = [s["content"][0]["text"] for s in history if s["type"] == "user_input"]
        done = {s["name"]: json.loads(s["result"][0]["text"]) for s in history[start:] if s["type"] == "function_result"}
        text, intent = said[-1], self._intent(said[-1])
        before = history[start - 1] if start else {}
        if not intent and before.get("type") == "model_output" and before["content"][0]["text"].endswith("?"):
            text, intent = f"{said[-2]} {text}", self._intent(said[-2])  # answering the agent's question
        order = re.findall(r"\b\d{4}\b", text)
        order_id = order[-1] if order else None

        def call(name: str, **args) -> list[dict]:
            return [{"type": "function_call", "id": f"p{len(history)}", "name": name, "arguments": args}]

        def say(message: str) -> list[dict]:
            return [{"type": "model_output", "content": [{"type": "text", "text": message}]}]

        if intent == "person":
            return say("I've passed this chat to a member of staff. They'll reply here.") if "hand_to_person" in done else call("hand_to_person", summary=text)
        if intent in ("refund", "cancel") and "search_policy" not in done:
            return call("search_policy", query=text)
        if intent in ("refund", "cancel", "orders"):
            if not order_id:
                if "list_orders" not in done:
                    return call("list_orders")
                lines = "\n".join(f"{o['order_id']}: {o['items']} ({o['status']})" for o in done["list_orders"]["orders"])
                return say(f"Here are your orders:\n{lines}" + ("" if intent == "orders" else "\nWhich order number is this about?"))
            if "get_order" not in done:
                return call("get_order", order_id=order_id)
            found = done["get_order"]
            if "error" in found:
                return say("I can't find that order on your account. Please check the number.")
            if intent == "orders":
                when = f" on {found['delivered_on']}" if found["delivered_on"] else ""
                return say(f"Order {order_id} is {found['status']}{when}.")
            if intent == "cancel":
                if "request_cancellation" not in done:
                    return call("request_cancellation", order_id=order_id)
                error = done["request_cancellation"].get("error")
                return say(error or f"I've asked our staff to cancel order {order_id}. They'll check it and reply here.")
            named = [i for i in found["items"] if any(w in text.lower() for w in i["name"].lower().split() if len(w) > 3)]
            items = named or found["items"]
            if len(items) != 1:
                return say("Which item is this about: " + " or ".join(i["name"] for i in items) + "?")
            if "request_refund" not in done:
                wrong, damaged = "wrong item" in text.lower(), re.search(r"brok|damag|crack|fault", text.lower())
                reason = "wrong_item" if wrong else "damaged" if damaged else "changed_mind"
                return call("request_refund", item_id=items[0]["item_id"], reason=reason)
            result = done["request_refund"]
            return say(result.get("error") or f"I've asked our staff to refund ₹{result['amount']:,} for the {items[0]['name']}. They'll check it and reply here.")
        if "search_policy" not in done:
            return call("search_policy", query=text)
        found = done["search_policy"]["sections"]
        return say(found[0]["text"] if found else "I couldn't find that in our policies. Would you like to talk to a person?")

    def _intent(self, text: str) -> str | None:
        return next((name for name, pattern in self.INTENTS if re.search(pattern, text.lower())), None)


def current() -> ChatCompletions | Gemini | Practice:
    for name in ChatCompletions.LABELS:
        if getattr(settings, f"{name}_api_key"):
            return ChatCompletions(name)
    return Gemini() if settings.gemini_api_key else Practice()
