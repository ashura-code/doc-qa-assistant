"""The Claude wrapper, with the SDK client replaced by a stub (no network)."""

from types import SimpleNamespace

from app.config import get_settings
from app.rag import llm


class _StubMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def _stub(monkeypatch, stop_reason="end_turn", text="Answer [1]."):
    resp = SimpleNamespace(
        stop_reason=stop_reason,
        stop_details=None,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
    )
    messages = _StubMessages(resp)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    monkeypatch.setattr(llm, "_client", lambda: client)
    return messages


def test_generate_answer_sends_sources_effort_and_fallback(monkeypatch):
    messages = _stub(monkeypatch)
    out = llm.generate_answer("Q?", '<source id="1">x</source>', [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
    assert out == "Answer [1]."
    kw = messages.kwargs
    s = get_settings()
    assert kw["model"] == s.llm_model
    assert kw["output_config"] == {"effort": s.llm_effort}
    assert kw["fallbacks"] == "default" and llm.FALLBACK_BETA in kw["betas"]
    assert kw["messages"][-1]["content"].startswith("<sources>")
    assert len(kw["messages"]) == 3


def test_refusal_is_reported_not_raised(monkeypatch):
    _stub(monkeypatch, stop_reason="refusal", text="")
    assert "can't help" in llm.generate_answer("Q?", "", [])


def test_condense_uses_low_effort(monkeypatch):
    messages = _stub(monkeypatch, text='"What was Acme revenue in 2024?"')
    out = llm.condense_question("and revenue?", [{"role": "user", "content": "Tell me about Acme 2024"}])
    assert out == "What was Acme revenue in 2024?"
    assert messages.kwargs["output_config"] == {"effort": "low"}

