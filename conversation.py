"""Bounded conversation data, never system instructions from a client."""
import re

from config import HISTORY_MAX_CHARS_PER_MESSAGE, HISTORY_MAX_MESSAGES


def sanitize_history(raw_history):
    if not isinstance(raw_history, list):
        return []
    cleaned, total = [], 0
    for item in reversed(raw_history[-HISTORY_MAX_MESSAGES:]):
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        value = item.get("content")
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()[:min(HISTORY_MAX_CHARS_PER_MESSAGE, 48000 - total)]
        if not value:
            break
        cleaned.append({"role": item["role"], "content": value})
        total += len(value)
    return list(reversed(cleaned))


def history_as_messages(history):
    return sanitize_history(history)


def history_as_transcript(history):
    return "\n\n".join(x["role"].upper() + ": " + x["content"] for x in sanitize_history(history)) or "No earlier conversation."


_RETRY_PHRASE = re.compile(
    r"(?:(?:please|can you|could you|would you) )?"
    r"(?:try (?:again|once more|that again)|retry(?: (?:it|that|the request))?|"
    r"do (?:it|that) again|answer (?:again|it|the question)|"
    r"continue(?: please)?|go ahead|same question)"
    r"(?: please)?[.!?]*", re.I)


def _failed_response(turn):
    result = turn.get("result")
    return (turn.get("role") == "assistant" and isinstance(result, dict)
            and (result.get("status") == "unavailable" or result.get("success") is False
                 or result.get("incomplete") is True))


def failed_response_retry(question, stored_turns):
    """Resolve short retries using server-owned failure metadata, never error text.

    Remove the failed exchange from model context so its error cannot become the
    subject of the new answer. Successful answers and substantive new questions
    keep their normal follow-up behavior. Call only with owned database turns.
    """
    if not _RETRY_PHRASE.fullmatch(" ".join(question.strip().split())) or len(stored_turns) < 2:
        return None
    last = stored_turns[-1]
    result = last.get("result")
    if not _failed_response(last):
        return None
    original = stored_turns[-2]
    if original.get("role") != "user" or not isinstance(original.get("content"), str) or not original["content"].strip():
        return None
    context_end = len(stored_turns) - 2
    # Repeated retries must not reintroduce earlier copies of the same failure.
    while context_end >= 2:
        earlier_question, earlier_response = stored_turns[context_end-2:context_end]
        if (earlier_question.get("role") != "user"
                or earlier_question.get("content") != original["content"]
                or not _failed_response(earlier_response)):
            break
        context_end -= 2
    return {"question": original["content"], "history": stored_turns[:context_end],
            "route": result.get("route"), "agreement_target": result.get("agreement_target")}
