"""Claude calls: follow-up rewriting and grounded answer generation.

When no ANTHROPIC_API_KEY is configured the app still works in "extractive"
mode (see graph.py); nothing in this module is called then.
"""

from __future__ import annotations

import logging
from functools import lru_cache

import anthropic

from app.config import get_settings

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

ANSWER_SYSTEM = """You answer questions about the user's documents using only the numbered sources provided in each request.

Rules:
- Base every statement on the sources. Do not use outside knowledge, and do not guess.
- Cite the supporting source after each claim with its number in square brackets, e.g. "Revenue rose 12% [2]." Use several markers when several sources support a claim, e.g. [1][3]. Cite only sources that actually support the claim.
- If the sources do not contain the answer, say plainly that the documents do not cover it, and mention anything related that they do say. A partial answer is fine if you say what is missing.
- When sources disagree, say so and cite each side.
- Answer directly in a few short paragraphs or a short list. Quote exact figures, names and dates as they appear. Do not mention "sources" or source numbers other than through the bracket markers."""

CONDENSE_SYSTEM = """You rewrite a follow-up question from a conversation about documents into a standalone search query.

Resolve pronouns and references ("it", "that year", "the second one") using the conversation, keep every specific name, number and term, and add nothing that was not asked. If the question already stands alone, return it unchanged. Reply with the rewritten question only."""


class LLMError(Exception):
    pass


@lru_cache
def _client() -> anthropic.Anthropic:
    s = get_settings()
    return anthropic.Anthropic(api_key=s.anthropic_api_key, timeout=300.0)


def _call(system: str, messages: list[dict], effort: str, max_tokens: int) -> str:
    s = get_settings()
    kwargs: dict = {
        "model": s.llm_model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
        "output_config": {"effort": effort},
        # Thinking is adaptive by default on current Claude models.
    }
    if s.llm_refusal_fallback:
        # On a safety-policy refusal, the API re-runs the request on a
        # fallback model chosen by the refusal category.
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"
    try:
        response = _client().beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as exc:
        raise LLMError("The Anthropic API key was rejected") from exc
    except anthropic.RateLimitError as exc:
        raise LLMError("Rate limited by the Anthropic API; try again shortly") from exc
    except anthropic.APIStatusError as exc:
        raise LLMError(f"Anthropic API error ({exc.status_code}): {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMError("Could not reach the Anthropic API") from exc

    if response.stop_reason == "refusal":
        log.warning("Model declined: %s", response.stop_details)
        return "I can't help with that request."
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if response.stop_reason == "max_tokens":
        text += "\n\n(Answer truncated: it reached the length limit.)"
    return text


def condense_question(question: str, history: list[dict]) -> str:
    transcript = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)
    prompt = (
        f"<conversation>\n{transcript}\n</conversation>\n\n"
        f"<follow_up_question>\n{question}\n</follow_up_question>"
    )
    out = _call(CONDENSE_SYSTEM, [{"role": "user", "content": prompt}], "low", 2000)
    return out.strip().strip('"') or question


def generate_answer(question: str, sources: str, history: list[dict]) -> str:
    s = get_settings()
    messages: list[dict] = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append(
        {
            "role": "user",
            "content": f"<sources>\n{sources}\n</sources>\n\nQuestion: {question}",
        }
    )
    return _call(ANSWER_SYSTEM, messages, s.llm_effort, s.llm_max_tokens)
