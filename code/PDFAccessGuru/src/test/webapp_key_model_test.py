"""1.1.0.post1: the key can be pasted in the app, and the model can be chosen, so nobody has to edit a settings file."""

from __future__ import annotations

import json
import os
import re
import stat

import pytest

from pdfaccessguru.utils import environment_variables as env
from test.webapp_test import _request, _upload, app  # noqa: F401  (fixture)

OPENROUTER = "sk-" + "or-" + "v1-NOT-A-REAL-KEY-0123456789abcd"   # built in pieces, so key scans do not flag this file
OPENAI = "sk-" + "proj-" + "NOT-A-REAL-KEY-0123456789wxyz"


@pytest.fixture
def files(tmp_path, monkeypatch):
    """The user's settings folder is a temporary one; no key in the environment; Ollama has the given models."""
    env_file, settings = tmp_path / ".env", tmp_path / "settings.json"
    monkeypatch.setattr(env, "user_env_file", lambda: env_file)
    monkeypatch.setattr("pdfaccessguru.updates.settings_file", lambda: settings)
    monkeypatch.setattr("pdfaccessguru.LLM.client.load_environment_variables", lambda: None)
    for name in ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "PDFACCESSGURU_VISION_MODEL", "PDFACCESSGURU_TEXT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("pdfaccessguru.LLM.client._ollama_models",
                        lambda url: ["qwen2.5:7b", "embeddinggemma:latest", "gemma3:4b", "gemma4:e4b"])
    reads = {"qwen2.5:7b": False, "gemma3:4b": True, "gemma4:e4b": True}
    monkeypatch.setattr("pdfaccessguru.LLM.client.model_reads_pictures", lambda name: reads.get(name))
    return env_file, settings


def test_a_key_is_saved_in_the_settings_file_replaced_and_removed(files):
    env_file, _ = files
    env_file.write_text("OTHER=1\nOPENAI_API_KEY=old-key-0000000000000000\n", encoding="utf-8")
    assert env.save_api_key("  " + OPENROUTER + "\n") == "OPENROUTER_API_KEY"
    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert lines == ["OTHER=1", f"OPENROUTER_API_KEY={OPENROUTER}"]
    assert os.environ["OPENROUTER_API_KEY"] == OPENROUTER and "OPENAI_API_KEY" not in os.environ
    if os.name != "nt":
        assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert env.api_key_end() == "abcd"
    env.remove_api_keys()
    assert env_file.read_text(encoding="utf-8").splitlines() == ["OTHER=1"]
    assert "OPENROUTER_API_KEY" not in os.environ
    with pytest.raises(ValueError):
        env.save_api_key("not a key")


def test_without_a_key_the_page_has_a_key_field_outside_the_main_form(app, files):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert '<input type="password" id="api-key" name="api_key" form="key-form"' in page
    assert re.search(r'</form>\s*<form id="key-form" method="post" action="/[^/]+/key\?lang=en"></form>', page)
    assert "No API key set up yet. Choose this option, then paste your API key." in page and "Write OPENAI_API_KEY" not in page


def test_pasting_a_key_saves_it_and_the_page_shows_only_its_end(app, files):  # noqa: F811
    env_file, _ = files
    status, headers, _ = _request(app, "POST", f"/{app.token}/key?lang=en", f"api_key={OPENAI}",
                                  {"Content-Type": "application/x-www-form-urlencoded"})
    assert status in (302, 303) and headers["Location"].endswith("&ai=cloud#tour-2")   # the online AI stays chosen
    assert f"OPENAI_API_KEY={OPENAI}" in env_file.read_text(encoding="utf-8")
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert "API key found: OpenAI (ends with wxyz)" in page and OPENAI not in page and OPENAI[:12] not in page
    assert 'form="key-remove-form"' in page and 'name="api_key"' not in page
    assert 'value="gpt-6-luna"' in page                       # the OpenAI name of the default model
    _request(app, "POST", f"/{app.token}/key-remove?lang=en", "", {"Content-Type": "application/x-www-form-urlencoded"})
    assert "OPENAI_API_KEY" not in env_file.read_text(encoding="utf-8")


def test_a_wrong_key_is_not_saved_and_the_page_says_why(app, files):  # noqa: F811
    env_file, _ = files
    status, _, body = _request(app, "POST", f"/{app.token}/key?lang=de", "api_key=hello",
                               {"Content-Type": "application/x-www-form-urlencoded"})
    assert status == 400 and "vollständiger API-Schlüssel" in body.decode()
    assert not env_file.exists()


def test_the_model_menu_lists_installed_models_pictures_first_and_keeps_the_last_choice(app, files):  # noqa: F811
    _, settings = files
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    menu = re.search(r'<select id="ollama-model" name="ollama_model"[^>]*>(.*?)</select>', page).group(1)
    assert re.findall(r'value="([^"]+)"', menu) == ["gemma4:e4b", "gemma3:4b", "qwen2.5:7b"]   # no embedding model
    assert '<option value="gemma4:e4b" selected>' in menu and "Found on your computer: gemma4:e4b" in page
    settings.write_text(json.dumps({"ollama_model": "gemma3:4b"}), encoding="utf-8")
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert '<option value="gemma3:4b" selected>' in page and "Found on your computer: gemma3:4b" in page


@pytest.mark.parametrize("fields, expected", [
    ({"ai": "ollama", "ollama_model": "gemma3:4b"}, "gemma3:4b"),
    ({"ai": "ollama", "ollama_model": "not-installed:1b"}, None),
    ({"ai": "cloud", "online_model": "google/gemma-4-26b-a4b-it"}, "google/gemma-4-26b-a4b-it"),
    ({"ai": "cloud", "online_model": "bad model; rm -rf"}, None),
    ({"ai": "none", "ollama_model": "gemma3:4b"}, None),
])
def test_the_chosen_model_is_used_for_the_job_and_remembered(app, files, monkeypatch, fields, expected):  # noqa: F811
    _, settings = files
    if fields["ai"] == "cloud":
        monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER)      # the online AI needs a key to start
    seen = {}

    def fake_fix(job, number, result, options, progress):
        seen["vision"] = os.environ.get("PDFACCESSGURU_VISION_MODEL")
        seen["text"] = os.environ.get("PDFACCESSGURU_TEXT_MODEL")
        raise RuntimeError("stop here")

    monkeypatch.setattr(app, "_fix_one", fake_fix)
    _upload(app, b"%PDF-1.7\n%%EOF\n", **fields)
    for _ in range(200):
        if seen:
            break
        import time
        time.sleep(0.02)
    assert seen == {"vision": expected, "text": expected}
    if expected:
        key = "ollama_model" if fields["ai"] == "ollama" else "online_model"
        assert json.loads(settings.read_text(encoding="utf-8"))[key] == expected
    for name in ("PDFACCESSGURU_VISION_MODEL", "PDFACCESSGURU_TEXT_MODEL"):
        os.environ.pop(name, None)


def test_model_and_key_fields_belong_to_their_option_and_open_when_it_is_chosen(app, files):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert re.search(r'<div class="choice-extra" data-for="ai-ollama">.*?id="ollama-model"', page, re.S)
    assert re.search(r'<div class="choice-extra" data-for="ai-cloud">.*?id="api-key".*?id="online-model"', page, re.S)
    assert "extra.hidden = !radio.checked" in page       # without JavaScript all fields stay visible
    page = _request(app, "GET", f"/{app.token}/?lang=en&ai=cloud")[2].decode()
    assert "checked" in re.search(r'<input type="radio" id="ai-cloud"[^>]*>', page).group(0)
    assert "checked" not in re.search(r'<input type="radio" id="ai-ollama"[^>]*>', page).group(0)


def test_starting_with_the_online_ai_without_a_key_asks_for_the_key(app, files):  # noqa: F811
    status, _ = _upload(app, b"%PDF-1.7\n%%EOF\n", ai="cloud")
    assert status == 400
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()   # nothing was started
    assert app.running_job() is None


def test_the_tour_explains_the_model_and_the_key(app, files):  # noqa: F811
    from pdfaccessguru.webapp.pages import TEXT
    step = dict(TEXT["en"]["tour_steps"])["Descriptions"]
    assert "model" in step and "key" in step and "Save API key" in step
    assert "Modell" in dict(TEXT["de"]["tour_steps"])["Beschreibungen"]


def test_a_failed_update_is_explained_with_the_line_to_paste(app, files):  # noqa: F811
    from pdfaccessguru.updates import install_line
    app.update_failed = "99.0.0"
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert "The update to version 99.0.0 did not work." in page
    assert html_escape(install_line()) in page


def html_escape(text):
    import html
    return html.escape(text)


def test_the_app_checks_for_updates_at_every_start_and_shows_it_on_the_first_page(monkeypatch, files):
    import threading
    from http.server import ThreadingHTTPServer

    from pdfaccessguru import updates
    from pdfaccessguru.webapp.server import App, _handler

    calls = []

    def fake_check(**options):
        calls.append(options)
        return updates.UpdateInfo(current="1.1.3", latest="99.0.0")

    monkeypatch.setattr(updates, "check_for_update", fake_check)
    application = App()
    application.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(application))
    threading.Thread(target=application.server.serve_forever, daemon=True).start()
    try:
        page = _request(application, "GET", f"/{application.token}/?lang=en")[2].decode()
    finally:
        application.server.shutdown()
        application.server.server_close()
    assert calls == [{"daily": False}]
    assert "A new version of PDFAccessGuru is available: 99.0.0." in page


def test_heading_names_alt_text_and_detail_levels_hide_for_simple_rules(app, files):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert "Choose who writes the descriptions, such as alt text for images" in page
    assert '<div role="radiogroup" id="detail-group"' in page
    assert 'document.getElementById("detail-group").hidden = !!(none && none.checked)' in page
    assert "Save API key" in page and "paste your API key" in page and "paste your key" not in page
    page = _request(app, "GET", f"/{app.token}/?lang=de")[2].decode()
    assert "etwa Alternativtexte für Bilder" in page and "API-Schlüssel speichern" in page


# --- 1.1.7 ---------------------------------------------------------------------------------------------------------

def test_the_model_menu_marks_which_models_read_pictures(app, files):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    menu = re.search(r'<select id="ollama-model" name="ollama_model"[^>]*>(.*?)</select>', page).group(1)
    assert re.findall(r'<option value="[^"]+"(?: selected)?>([^<]+)</option>', menu) == [
        "gemma4:e4b – reads pictures", "gemma3:4b – reads pictures", "qwen2.5:7b – text only"]
    assert "Only a model that reads pictures can describe them." in page
    page = _request(app, "GET", f"/{app.token}/?lang=de")[2].decode()
    assert "gemma4:e4b – liest Bilder" in page and "qwen2.5:7b – nur Text" in page


def test_models_that_read_pictures_come_first_but_the_preselected_model_stays_as_before(app, files, monkeypatch):  # noqa: F811
    monkeypatch.setattr("pdfaccessguru.LLM.client._ollama_models", lambda url: ["mistral:7b", "qwen3-vl:8b"])
    monkeypatch.setattr("pdfaccessguru.LLM.client.model_reads_pictures", lambda name: name.startswith("qwen3-vl"))
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    menu = re.search(r'<select id="ollama-model" name="ollama_model"[^>]*>(.*?)</select>', page).group(1)
    assert re.findall(r'value="([^"]+)"', menu) == ["qwen3-vl:8b", "mistral:7b"]          # pictures first
    assert '<option value="mistral:7b" selected>' in menu                               # the model 1.1.6 preselected
    assert "Found on your computer: mistral:7b" in page


def test_without_ollama_the_hint_names_no_model_and_links_to_ollama(app, files, monkeypatch):  # noqa: F811
    monkeypatch.setattr("pdfaccessguru.LLM.client._ollama_models", lambda url: [])
    for language, words in (("en", "Not installed. To use it, install Ollama from"),
                            ("de", "Nicht installiert. Installieren Sie dafür Ollama von")):
        page = _request(app, "GET", f"/{app.token}/?lang={language}")[2].decode()
        hint = re.search(r'<p class="help" id="ai-ollama-help">.*?</p>', page, re.S).group(0)
        assert words in hint and '<a href="https://ollama.com" target="_blank" rel="noopener noreferrer">' in hint
        assert not re.search(r"gemma|\bllama|qwen|pull|e4b", hint, re.I)        # "ollama" itself is fine
        assert 'id="ollama-model"' not in page and "disabled" in re.search(r'<input type="radio" id="ai-ollama"[^>]*>', page).group(0)


def test_the_chosen_model_is_the_one_the_run_really_uses(app, files, monkeypatch):  # noqa: F811
    from pdfaccessguru.LLM import client

    seen = {}

    def fake_fix(job, number, result, options, progress):
        used = client.settings(refresh=True)                     # what the pipeline does at the start of every run
        seen.update(provider=used.provider, text=used.text_model, vision=used.vision_model)
        raise RuntimeError("stop here")

    monkeypatch.setattr(app, "_fix_one", fake_fix)
    _upload(app, b"%PDF-1.7\n%%EOF\n", ai="ollama", ollama_model="gemma3:4b")
    for _ in range(200):
        if seen:
            break
        import time
        time.sleep(0.02)
    assert seen == {"provider": "ollama", "text": "gemma3:4b", "vision": "gemma3:4b"}
    for name in ("PDFACCESSGURU_VISION_MODEL", "PDFACCESSGURU_TEXT_MODEL"):
        os.environ.pop(name, None)


def test_model_reads_pictures_asks_ollama_and_knows_the_usual_picture_models(monkeypatch):
    from pdfaccessguru.LLM import client

    answers = {"new-vision:1b": {"capabilities": ["completion", "vision"]}, "words:1b": {"capabilities": ["completion"]},
               "gemma3:old": {}}

    class Reply:
        def __init__(self, name):
            self.name = name

        def raise_for_status(self):
            if self.name not in answers:
                raise client.requests.HTTPError("not found")

        def json(self):
            return answers[self.name]

    monkeypatch.setattr(client, "_CAPABILITIES", {})
    monkeypatch.setattr(client.requests, "post", lambda url, json, timeout: Reply(json["model"]))
    assert client.model_reads_pictures("new-vision:1b") is True
    assert client.model_reads_pictures("words:1b") is False
    assert client.model_reads_pictures("gemma3:old") is True          # older Ollama does not say: known picture model
    assert client.model_reads_pictures("unknown:1b") is None


def test_saving_the_api_key_keeps_the_page_and_the_chosen_file(app, files):  # noqa: F811
    env_file, _ = files
    status, headers, body = _request(app, "POST", f"/{app.token}/key?lang=en", f"api_key={OPENAI}",
                                     {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    answer = json.loads(body)
    assert status == 200 and answer["ok"] is True and answer["message"] == "API key saved."
    assert answer["state"] == "API key found: OpenAI (ends with wxyz)" and answer["model"] == "gpt-6-luna"
    assert 'form="key-remove-form"' in answer["part"] and 'id="key-said"' in answer["part"]
    assert OPENAI not in body.decode() and OPENAI[:12] not in body.decode()
    assert f"OPENAI_API_KEY={OPENAI}" in env_file.read_text(encoding="utf-8")

    status, _, body = _request(app, "POST", f"/{app.token}/key-remove?lang=de", "",
                               {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    answer = json.loads(body)
    assert status == 200 and answer["message"] == "API-Schlüssel entfernt." and 'id="api-key"' in answer["part"]
    assert "OPENAI_API_KEY" not in env_file.read_text(encoding="utf-8")

    status, _, body = _request(app, "POST", f"/{app.token}/key?lang=en", "api_key=hello",
                               {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    assert status == 400 and json.loads(body) == {"ok": False, "message": "This does not look like a complete API key. "
                                                  "Please copy the whole API key and try again."}


def test_the_page_saves_the_key_with_its_script_and_still_works_without_it(app, files):  # noqa: F811
    page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
    assert '"key-form": "/' in page and '"Accept": "application/json"' in page and "event.preventDefault();" in page
    assert 'document.addEventListener("submit", function (event) {' in page          # the forms come after the script
    assert 'document.getElementById("key-part").innerHTML = answer.part;' in page
    assert '<div id="key-part"><p class="visually-hidden" id="key-said" tabindex="-1" role="status"></p>' in page
    assert '<p class="alert" id="key-error" role="alert" hidden></p>' in page
    assert re.search(r'<form id="key-form" method="post" action="/[^/]+/key\?lang=en"></form>', page)   # without JavaScript
