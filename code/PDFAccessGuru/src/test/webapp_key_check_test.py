"""
1.1.8: the app checks an online API key with the service (free) when it is saved and before a run, and says clearly,
in English and German, when the online AI cannot be used or stops during a run, and what to do. The key is never shown.
"""

from __future__ import annotations

import json
import time

import pytest

from pdfaccessguru.LLM import client
from pdfaccessguru.LLM.client import KeyCheck
from test.webapp_key_model_test import OPENAI, OPENROUTER, files  # noqa: F401  (fixture)
from test.webapp_test import _request, _upload, app  # noqa: F401  (fixture)

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
SCRIPT = {**FORM, "Accept": "application/json"}


def _service_says(monkeypatch, state: str, service: str = "OpenRouter") -> list:
    asked = []

    def check(provider, key, model=""):
        asked.append(provider)
        return KeyCheck(state, service)

    monkeypatch.setattr(client, "check_key", check)
    return asked


def test_a_key_the_service_rejects_is_not_saved_and_the_page_says_what_to_do(app, files, monkeypatch):  # noqa: F811
    env_file, _ = files
    asked = _service_says(monkeypatch, "key_rejected")
    status, _, body = _request(app, "POST", f"/{app.token}/key?lang=en", f"api_key={OPENROUTER}", SCRIPT)
    answer = json.loads(body)
    assert status == 400 and answer["ok"] is False and asked == ["openrouter"]
    assert answer["message"].startswith("OpenRouter did not accept your API key. It may be mistyped, deleted or expired.")
    assert "create a new API key at openrouter.ai" in answer["message"]
    assert not env_file.exists() and OPENROUTER not in body.decode()
    status, _, body = _request(app, "POST", f"/{app.token}/key?lang=de", f"api_key={OPENROUTER}", FORM)   # no JavaScript
    assert status == 400 and "OpenRouter hat Ihren API-Schlüssel nicht angenommen." in body.decode()
    assert not env_file.exists()


def test_a_key_without_credit_is_saved_with_a_visible_warning(app, files, monkeypatch):  # noqa: F811
    env_file, _ = files
    _service_says(monkeypatch, "no_credit", "OpenAI")
    status, _, body = _request(app, "POST", f"/{app.token}/key?lang=en", f"api_key={OPENAI}", SCRIPT)
    answer = json.loads(body)
    assert status == 200 and answer["ok"] and answer["message"].startswith("API key saved. The credit for your API key")
    assert '<p class="alert" id="key-warning">The credit for your API key at OpenAI is used up.' in answer["part"]
    assert "platform.openai.com" in answer["part"] and f"OPENAI_API_KEY={OPENAI}" in env_file.read_text(encoding="utf-8")


def test_a_key_that_is_fine_is_saved_as_before(app, files, monkeypatch):  # noqa: F811
    _service_says(monkeypatch, "ok", "OpenAI")
    answer = json.loads(_request(app, "POST", f"/{app.token}/key?lang=en", f"api_key={OPENAI}", SCRIPT)[2])
    assert answer["message"] == "API key saved." and 'id="key-warning"' not in answer["part"]


@pytest.mark.parametrize("language, words", [("en", "The credit for your API key at OpenRouter is used up."),
                                             ("de", "Das Guthaben für Ihren API-Schlüssel bei OpenRouter ist aufgebraucht.")])
def test_a_run_with_a_used_up_key_does_not_start_and_the_page_says_why(app, files, monkeypatch, language, words):  # noqa: F811
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER)
    _service_says(monkeypatch, "no_credit")
    answer = json.loads(_request(app, "GET", f"/{app.token}/key-check?lang={language}")[2])
    assert answer["ok"] is False and answer["message"].startswith(words)
    status, _ = _upload(app, b"%PDF-1.7\n%%EOF\n", ai="cloud", language_ui=language)     # without JavaScript
    assert status == 400 and app.running_job() is None and not app.jobs


def test_the_start_page_checks_the_key_before_it_sends_the_files(app, files, monkeypatch):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert '<div class="alert" role="alert" id="start-problem" hidden></div>' in page
    assert '/key-check?lang=en' in page and 'if (checked || !cloud || !cloud.checked) return;' in page
    assert 'id="start-form"' in page and "Checking your API key" in page
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER)
    _service_says(monkeypatch, "ok")
    assert json.loads(_request(app, "GET", f"/{app.token}/key-check?lang=en")[2]) == {"ok": True, "message": ""}


def test_when_the_ai_stops_during_a_run_the_progress_and_result_pages_say_it(app, files, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER)
    _service_says(monkeypatch, "unknown")                    # the check before the run cannot tell
    release = []

    def fake_fix(job, number, result, options, progress):
        progress("Describing pictures and formulas", 0.5)
        client.set_problem(KeyCheck("no_credit", "OpenRouter"))     # the first request found the credit used up
        progress("Describing pictures and formulas", 0.6)
        while not release:
            time.sleep(0.02)
        raise RuntimeError("stop here")

    monkeypatch.setattr(app, "_fix_one", fake_fix)
    status, _ = _upload(app, b"%PDF-1.7\n%%EOF\n", ai="cloud", language_ui="de")
    assert status == 303
    job = next(iter(app.jobs.values()))
    for _ in range(200):
        if job.ai_problem is not None:
            break
        time.sleep(0.02)
    state = json.loads(_request(app, "GET", f"/{app.token}/job/{job.job_id}/status")[2])
    assert state["warning"].startswith("Die Online-KI hat während dieses Durchlaufs aufgehört zu arbeiten.")
    page = _request(app, "GET", f"/{app.token}/job/{job.job_id}")[2].decode()
    assert 'id="ai-problem">Die Online-KI hat' in page and "Guthaben auf" in page
    release.append(1)
    for _ in range(200):
        if job.state != "running":
            break
        time.sleep(0.02)


def test_the_result_page_says_when_the_ai_was_not_used(app, files, monkeypatch):  # noqa: F811
    from pdfaccessguru.webapp.server import Job, Result

    job = Job("j1", "file.pdf", "en", app.work, [Result("file.pdf", app.work / "file.pdf")])
    job.ai_problem, job.ai_problem_when = KeyCheck("key_rejected", "OpenRouter"), "start"
    summary = app._summary(job, job.results[0])
    assert ('<div class="alert" role="alert" id="ai-problem">The online AI was not used. OpenRouter did not accept '
            'your API key.') in summary
    assert "All descriptions were written with simple rules instead." in summary
