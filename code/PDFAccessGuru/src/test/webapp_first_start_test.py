"""1.1.7: on the first start, downloading the helper programs is the obvious first step, and the guided tour shows it;
the tour's last step says why the start button is still grey."""

from __future__ import annotations

import json
import re
import threading

from test.webapp_start_page_test import _tour_data
from test.webapp_test import _request, app  # noqa: F401  (fixture)


def _page(app, monkeypatch, missing: bool, language: str = "en") -> str:  # noqa: F811
    monkeypatch.setattr(app, "tools_missing", lambda: missing)
    return _request(app, "GET", f"/{app.token}/?lang={language}")[2].decode()


def test_the_download_is_the_first_step_at_the_top_of_the_page(app, monkeypatch):  # noqa: F811
    page = _page(app, monkeypatch, missing=True)
    card = re.search(r'<section class="card first-step" id="tour-0" aria-labelledby="tools-heading">.*?</section>',
                     page, re.S).group(0)
    assert '<h2 id="tools-heading">First step: download the helper programs</h2>' in card
    assert '<button type="submit" class="big" aria-describedby="tools-text">Download them now</button>' in card
    assert "Meanwhile you can already choose your file and the options below" in card
    # at the top: right after the page title, before the introduction and before box 1
    assert page.index("<h1>") < page.index(card) < page.index('<p class="lead">') < page.index('id="tour-1"')
    assert page.count('class="card first-step"') == 1
    assert "disabled" in re.search(r'<button type="submit" class="big" id="start-button"[^>]*>', page).group(0)
    assert ".first-step { border: 3px solid var(--teal); }" in page
    german = _page(app, monkeypatch, missing=True, language="de")
    assert "Erster Schritt: die Hilfsprogramme herunterladen" in german and "Jetzt herunterladen" in german


def test_without_missing_helpers_there_is_no_first_step(app, monkeypatch):  # noqa: F811
    page = _page(app, monkeypatch, missing=False)
    assert "first-step" not in page.split("</style>", 1)[1] and 'id="tour-0"' not in page
    data = _tour_data(page)
    assert [step[2] for step in data["steps"]] == [f"tour-{n}" for n in range(1, 7)]


def test_while_downloading_the_first_step_shows_how_far_it_is(app, monkeypatch):  # noqa: F811
    release = threading.Event()

    def download(progress):
        progress("Downloading Java ...")
        release.wait(30)

    monkeypatch.setattr("pdfaccessguru.tool_installer.ensure_tools", download)
    monkeypatch.setattr(app, "tools_missing", lambda: True)
    app.install_tools()
    try:
        page = _request(app, "GET", f"/{app.token}/?lang=en")[2].decode()
        card = re.search(r'<section class="card first-step" id="tour-0".*?</section>', page, re.S).group(0)
        assert "The helper programs are being downloaded" in card and 'role="status" id="tools-status"' in card
        assert 'id="tools-progress"' in card and "Download them now" not in card
        assert '$("tools-heading").textContent = d.done;' in page               # says "ready" when it is done
        assert _tour_data(page)["steps"][0][:2] == ["Helper programs", "The helper programs are being downloaded. "
                                                    "Meanwhile you can choose your file and the options."]
    finally:
        release.set()


def test_the_tour_starts_with_the_download_and_explains_the_grey_start_button(app, monkeypatch):  # noqa: F811
    page = _page(app, monkeypatch, missing=True)
    data = _tour_data(page)
    assert data["steps"][0] == ["Helper programs", "Before the first use, select “Download them now” here. It takes "
                                "about a minute; meanwhile you can choose your file and the options.", "tour-0"]
    assert [step[2] for step in data["steps"]] == ["tour-0"] + [f"tour-{n}" for n in range(1, 7)]
    assert data["start_disabled"] == ("Click here to start. The button is grey for now: {reason} Afterwards you can "
                                      "download the new PDF, review and correct the descriptions, and see the reading order.")
    # the last step reads the reason next to the button when the button is grey, at the moment the step shows
    assert 'if (data.steps[number][2] === "tour-6" && button && button.disabled)' in page
    assert 'data.start_disabled.replace("{reason}", reason ? reason.textContent : "")' in page
    assert re.search(r'<p class="help start-reason" id="start-reason">First download the helper programs', page)
    assert 'function target() { return $(data.steps[index][2]); }' in page
    german = _tour_data(_page(app, monkeypatch, missing=True, language="de"))
    assert german["steps"][0][0] == "Hilfsprogramme" and "grau" in german["start_disabled"]


def test_the_tour_examples_still_belong_to_their_steps(app, monkeypatch):  # noqa: F811
    page = _page(app, monkeypatch, missing=True)
    assert 'var example = "tour-ex-" + data.steps[number][2].slice(5);' in page
    for number in (2, 3, 4):
        assert f'id="tour-ex-{number}"' in page and json.dumps(f"tour-{number}") in json.dumps(_tour_data(page)["steps"])
