"""
1.1.8: an online API key that is wrong, revoked or out of credit no longer falls back silently to simple rules
while the report says the AI wrote the descriptions. The key is checked for free (when it is saved and at the start
of a run); a request that fails because of the key stops the online AI for the rest of the run, and the app and the
report say what happened and what to do. No test sends anything over the internet: the services are simulated.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import requests

from pdfaccessguru.LLM import client, fallback
from pdfaccessguru.LLM.client import KeyCheck, LLMClient, LLMSettings

KEY = "sk-" + "or-" + "v1-NOT-A-REAL-KEY-0123456789abcd"     # built in pieces, so key scans do not flag this file
RESOURCES = Path(__file__).resolve().parents[1] / "resources"
REAL_CHECK_KEY = client.check_key            # the tests' stand-in (conftest.py) replaces it only while a test runs


class _Answer:
    def __init__(self, status: int, data: dict | None = None, text: str = ""):
        self.status_code, self._data = status, data or {}
        self.text = text or json.dumps(self._data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


def _service(monkeypatch, answers: dict):
    """requests.get answered per address; every address asked is recorded (without the key)."""
    asked = []

    def get(url, headers, timeout):
        asked.append(url)
        assert headers["Authorization"] == f"Bearer {KEY}"
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(client.requests, "get", get)
    return asked


OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
CREDITS_URL = "https://openrouter.ai/api/v1/credits"


@pytest.mark.parametrize("answers, state", [
    ({OPENROUTER_KEY_URL: _Answer(401, text='{"error":{"message":"User not found.","code":401}}')}, "key_rejected"),
    ({OPENROUTER_KEY_URL: _Answer(200, {"data": {"limit": 1, "limit_remaining": 0}})}, "no_credit"),
    ({OPENROUTER_KEY_URL: _Answer(200, {"data": {"limit": None, "limit_remaining": None}}),
      CREDITS_URL: _Answer(200, {"data": {"total_credits": 5, "total_usage": 5.0}})}, "no_credit"),
    ({OPENROUTER_KEY_URL: _Answer(200, {"data": {"limit": 1, "limit_remaining": 0.95}}),
      CREDITS_URL: _Answer(200, {"data": {"total_credits": 5, "total_usage": 1.2}})}, "ok"),
    ({OPENROUTER_KEY_URL: _Answer(200, {"data": {"limit_remaining": None}}),
      CREDITS_URL: _Answer(403, text="forbidden")}, "ok"),                 # credits not told: the run shows it
    ({OPENROUTER_KEY_URL: requests.ConnectionError("no network")}, "unreachable"),
])
def test_openrouter_keys_are_checked_without_using_credit(monkeypatch, answers, state):
    asked = _service(monkeypatch, answers)
    assert client._check_key("openrouter", KEY, "openai/gpt-6-luna") == KeyCheck(state, "OpenRouter")
    assert all(url.startswith("https://openrouter.ai/api/v1/") and "chat" not in url for url in asked)


@pytest.mark.parametrize("answer, state", [(_Answer(401), "key_rejected"), (_Answer(200, {"data": []}), "ok"),
                                           (requests.Timeout("slow"), "unreachable")])
def test_openai_keys_are_checked_with_the_free_list_of_models(monkeypatch, answer, state):
    _service(monkeypatch, {"https://api.openai.com/v1/models": answer})
    assert client._check_key("openai", KEY) == KeyCheck(state, "OpenAI")


def test_a_check_is_kept_for_a_minute_so_saving_starting_and_running_ask_once(monkeypatch):
    calls = []
    monkeypatch.setattr(client, "_check_key", lambda provider, key, model="": calls.append(1) or KeyCheck("ok", "OpenRouter"))
    monkeypatch.setattr(client, "_CHECKED", {})
    assert REAL_CHECK_KEY("openrouter", KEY).ok and REAL_CHECK_KEY("openrouter", KEY).ok
    assert len(calls) == 1


def _cloud() -> LLMSettings:
    return LLMSettings("openrouter", "https://openrouter.ai/api/v1/chat/completions", KEY, "m", "m")


def _post_answers(monkeypatch, answers: list):
    sent = []

    def post(url, headers, json, timeout):
        sent.append(url)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(client.requests, "post", post)
    return sent


@pytest.mark.parametrize("answer, state", [
    (_Answer(402, text='{"error":{"code":402,"message":"Insufficient credits. Add more using https://openrouter.ai/credits"}}'), "no_credit"),
    (_Answer(401, text='{"error":{"code":401,"message":"User not found."}}'), "key_rejected"),
    (_Answer(429, text='{"error":{"code":"insufficient_quota","message":"You exceeded your current quota"}}'), "no_credit"),
])
def test_a_request_that_fails_because_of_the_key_stops_the_online_ai_for_the_run(monkeypatch, answer, state):
    sent = _post_answers(monkeypatch, [answer])
    with pytest.raises(client.AIStopped):
        LLMClient(_cloud()).send_message("system", "user")
    assert client.problem() == KeyCheck(state, "OpenRouter")
    with pytest.raises(client.AIStopped):                       # no second request in this run
        LLMClient(_cloud()).send_message("system", "user")
    assert len(sent) == 1


def test_a_service_that_cannot_be_reached_three_times_in_a_row_is_given_up(monkeypatch):
    sent = _post_answers(monkeypatch, [requests.ConnectionError("down")] * 3)
    for _ in range(3):
        with pytest.raises(client.OpenRouterConnectionFailedException):
            LLMClient(_cloud()).send_message("system", "user")
    assert client.problem() == KeyCheck("unreachable", "OpenRouter") and len(sent) == 3


def test_other_errors_and_local_models_do_not_stop_the_ai(monkeypatch):
    _post_answers(monkeypatch, [_Answer(500, text="busy"), _Answer(401, text="no")])
    with pytest.raises(client.OpenRouterConnectionFailedException):
        LLMClient(_cloud()).send_message("system", "user")
    local = LLMSettings("ollama", "http://localhost:11434/v1/chat/completions", "ollama", "gemma4:e4b", "gemma4:e4b")
    with pytest.raises(client.OpenRouterConnectionFailedException):
        LLMClient(local).send_message("system", "user")
    assert client.problem() is None


@pytest.fixture
def online(monkeypatch):
    for name in ("PDFACCESSGURU_AI", "PDFACCESSGURU_PRIVACY", "OPENAI_API_KEY", "PDFACCESSGURU_TEXT_MODEL",
                 "PDFACCESSGURU_VISION_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("PDFACCESSGURU_AI", "openrouter")
    monkeypatch.setattr(client, "load_environment_variables", lambda: None)
    yield monkeypatch
    client.settings(refresh=True)


def _messages(report: dict) -> list[str]:
    from pdfaccessguru.reporting.customer_report import _all_messages
    return _all_messages(report)


def test_a_rejected_key_at_the_start_means_no_ai_and_the_report_says_why(online, tmp_path):
    from pdfaccessguru.pipeline.reporting.context import pipeline_report_session

    online.setattr(client, "check_key", lambda provider, key, model="": KeyCheck("key_rejected", "OpenRouter"))
    from pdfaccessguru.pipeline.reporting.scopes import report_phase

    with pipeline_report_session(str(tmp_path / "in.pdf"), str(tmp_path / "out.pdf")) as report:
        with report_phase("detection"):
            fallback.start_run()
        assert not fallback.ai_available()
    text = " ".join(_messages(report))
    assert "The online AI was not used. OpenRouter did not accept your API key." in text
    assert "written by: OpenRouter" not in text and KEY not in json.dumps(report)


def test_a_run_whose_ai_stops_says_so_and_which_texts_the_rules_wrote(online, tmp_path):
    """The whole pipeline with a picture: the first request finds the credit used up."""
    from pdfaccessguru.pipeline.pipeline import run_pipeline
    from pdfaccessguru.reporting.customer_report import build_customer_report_markdown

    sent = _post_answers(online, [_Answer(402, text='{"error":{"code":402,"message":"Insufficient credits"}}')] * 5)
    source = tmp_path / "figure.pdf"
    shutil.copy(RESOURCES / "veraPDF_corpus/7.3-t01-fail-a.pdf", source)
    report = run_pipeline(str(source), str(tmp_path / "out.pdf"))
    assert len(sent) == 1                                          # stopped after the first answer
    messages = _messages(report)
    assert any(m.startswith("The online AI stopped working during this run. The credit for your API key at "
                            "OpenRouter is used up.") for m in messages)
    assert any(m.startswith("Written with simple rules instead of the AI: ") and "picture description" in m
               for m in messages)
    assert not any("written by an AI model" in m for m in messages)
    english = build_customer_report_markdown(report, False, False, "en")
    german = build_customer_report_markdown(report, False, False, "de")
    assert "The online AI stopped working during this run." in english and "add credit at openrouter.ai" in english
    assert "Die Online-KI hat während dieses Durchlaufs aufgehört zu arbeiten." in german
    assert "Statt von der KI mit einfachen Regeln geschrieben: 1 Bildbeschreibung." in german
    assert KEY not in json.dumps(report) and KEY not in english


def test_problem_messages_in_both_languages_say_what_to_do():
    for state, english, german in (("key_rejected", "create a new API key at openrouter.ai", "einen neuen API-Schlüssel"),
                                   ("no_credit", "add credit at openrouter.ai", "Guthaben auf"),
                                   ("unreachable", "check the internet connection", "Internetverbindung")):
        check = KeyCheck(state, "OpenRouter")
        assert english in fallback.problem_message(check, "before")
        assert german in fallback.problem_message(check, "before", "de")
        assert fallback.translate_note(fallback.problem_message(check, "during")) == \
            fallback.problem_message(check, "during", "de")
