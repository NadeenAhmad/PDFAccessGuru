"""1.1.7: the review page is prepared in the background and shows how far it is; repeated clicks join the preparation
that runs; saving runs in the background too; pictures come from the prepared copy; the two links on the result page
are clearly different."""

from __future__ import annotations

import json
import re
import threading
import time
from urllib.parse import urlencode

import pytest

from pdfaccessguru.webapp import review
from test.webapp_review_test import _pdfs, _review_page, _save
from test.webapp_test import RESOURCES, _request, _upload, _wait, app  # noqa: F401  (fixture)


@pytest.fixture
def done_job(app):  # noqa: F811
    """A fixed file in the app, and the address of its review page."""
    pdf = (RESOURCES / "veraPDF_corpus/7.3-t01-fail-a.pdf").read_bytes()
    _, headers = _upload(app, pdf, language_ui="en")
    job_path = headers["Location"]
    assert _wait(app, job_path)["state"] == "done"
    job = app.jobs[job_path.rsplit("/", 1)[1]]
    return job, job_path, job_path + "/check/1"


def _slow_prepare(monkeypatch):
    """prepare() that reports 45 of 140 steps and then waits until it is let go; counts how often it runs."""
    real, release, calls = review.prepare, threading.Event(), []

    def prepare(fixed, original, progress=None, previous=None):
        calls.append(1)
        progress(45, 140)
        release.wait(30)
        return real(fixed, original, progress, previous)

    monkeypatch.setattr(review, "prepare", prepare)
    return release, calls


def _status(app, check):  # noqa: F811
    return json.loads(_request(app, "GET", check + "/status")[2])


def _until(condition, seconds=20):
    deadline = time.time() + seconds
    while not condition() and time.time() < deadline:
        time.sleep(0.05)
    assert condition()


def test_a_long_review_shows_a_progress_page_and_opens_when_it_is_ready(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job
    release, calls = _slow_prepare(monkeypatch)
    app.review_wait = 0.2
    page = _request(app, "GET", check)[2].decode()
    assert page.count("<h1>") == 1 and "The review page is being prepared." in page
    assert '<progress id="bar" max="100"' in page and '<label for="bar">Progress</label>' in page
    assert re.search(r'<div class="visually-hidden" role="status" aria-live="polite" id="review-said">', page)
    assert f'"status": "{check}/status"' in page and "window.location.replace(d.url)" in page
    assert "Date.now() - said >= 10000" in page                          # screen readers: every 10 seconds, not every second
    assert f'<noscript><p><a href="{check}">' in page                     # without JavaScript: show the page again
    _until(lambda: _status(app, check)["percent"] == 32)
    assert _status(app, check) == {"state": "running", "percent": 32,
                                   "text": "Preparing the review: step 45 of 140 (32%)"}

    for _ in range(3):                                                    # more clicks join the preparation that runs
        assert "The review page is being prepared." in _request(app, "GET", check)[2].decode()
    assert calls == [1]

    release.set()
    _until(lambda: _status(app, check)["state"] == "ready")
    form = _request(app, "GET", check)[2].decode()
    assert '<form method="post" action="' in form and 'name="version"' in form
    assert len(calls) == 1
    assert "The review page is ready." in _status(app, check)["text"]
    _request(app, "GET", check)                                           # opening it again: no new preparation
    assert calls == [1]


def test_the_progress_is_said_in_german_too(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job
    job.language = "de"
    release, _ = _slow_prepare(monkeypatch)
    app.review_wait = 0.1
    page = _request(app, "GET", check)[2].decode()
    assert "Die Seite zum Durchsehen wird vorbereitet." in page and '<html lang="de">' in page
    _until(lambda: _status(app, check)["percent"] == 32)
    assert _status(app, check)["text"] == "Die Durchsicht wird vorbereitet: Schritt 45 von 140 (32 %)"
    release.set()


def test_saving_runs_in_the_background_and_a_second_click_is_not_applied_twice(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job
    form = _review_page(app, check)
    key = next(k for k in re.findall(r'<textarea id="([^"]+)"', form) if k.endswith("-Alt"))
    body = urlencode({"version": re.search(r'name="version" value="([^"]+)"', form).group(1), "accept": "",
                      key: "A small logo"}).encode()
    applied, go_on, real_apply = [], threading.Event(), review.apply

    def slow_apply(fixed, changes, show=None):
        applied.append(changes)
        go_on.wait(30)
        return real_apply(fixed, changes, show)

    monkeypatch.setattr(review, "apply", slow_apply)
    app.review_wait = 0.1
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    for _ in range(2):                                                    # a double click on "Save my changes"
        status, answer, _ = _request(app, "POST", check, body, headers)
        assert status == 303 and answer["Location"] == check
    _until(lambda: _status(app, check)["text"] == "Saving your changes …")
    page = _request(app, "GET", check)[2].decode()
    assert "The review page is being prepared." in page                  # the same progress page while saving
    go_on.set()
    saved = _review_page(app, check)
    assert "Saved. The new PDF and the report now include your changes." in saved and "A small logo" in saved
    assert len(applied) == 1                                              # the second click was not applied
    assert "Saved." not in _review_page(app, check)                       # the message is shown once
    status, _, _ = _request(app, "POST", check, body, headers)            # a late second click: still not applied
    assert status == 303 and len(applied) == 1
    assert "changed in the meantime" not in _review_page(app, check)


def test_saving_without_a_change_in_the_file_does_not_prepare_the_page_again(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job
    form = _review_page(app, check)
    calls, real = [], review.prepare
    monkeypatch.setattr(review, "prepare", lambda *a, **k: calls.append(1) or real(*a, **k))
    body = urlencode({"version": re.search(r'name="version" value="([^"]+)"', form).group(1),
                      "accept": "pictures"}).encode()
    saved = _save(app, check, body)
    assert "Picture descriptions (1) – reviewed" in saved and calls == []


def test_a_review_page_that_cannot_be_prepared_says_why_and_can_be_tried_again(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job

    def broken(*args, **kwargs):
        raise ValueError("the file is damaged")

    monkeypatch.setattr(review, "prepare", broken)
    page = _review_page(app, check)
    assert 'role="alert"' in page and "The review page could not be prepared: the file is damaged" in page
    assert f'<a href="{check}">Try again</a>' in page


def test_prepare_counts_its_steps_and_finds_what_collect_finds(tmp_path):
    original, fixed = _pdfs(tmp_path)
    seen = []
    data = review.prepare(fixed, original, lambda done, total: seen.append((done, total)))
    assert seen[0] == (0, 1 + 1 + review.TEXT_STEPS) and seen[-1] == (6, 6)  # 1 picture, 1 page (pictures, text)
    assert all(b[0] >= a[0] for a, b in zip(seen, seen[1:]))
    assert data.version == review.version(fixed)
    assert [(e.key, e.text, e.context) for e in data.entries] == [(e.key, e.text, e.context) for e in review.collect(fixed, original)]
    picture_key = next(e.key for e in data.entries if e.has_picture)
    assert data.picture(picture_key) == review.picture(fixed, picture_key)   # the same picture, without reading the file
    assert data.hidden == review.hidden_pictures(fixed) and data.lines == review.hidden_text(fixed)
    data.close()


def test_pictures_on_the_review_page_come_from_the_prepared_copy(app, done_job, monkeypatch):  # noqa: F811
    job, _, check = done_job
    form = _review_page(app, check)
    picture = re.search(r'<img src="([^"]+/picture/1/[^"]+\.png)"', form).group(1)
    expected = review.picture(app._fixed(job, job.results[0]), picture.rsplit("/", 1)[1][:-4])

    def slow(*args):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(review, "picture", slow)
    status, headers, data = _request(app, "GET", picture)
    assert status == 200 and headers["Content-Type"] == "image/png" and data == expected


def test_the_review_and_the_reading_order_are_clearly_different(app, done_job):  # noqa: F811
    job, job_path, check = done_job
    page = _request(app, "GET", job_path)[2].decode()
    review_link = re.search(r'<a class="main" href="([^"]+/check/1)"><svg[^>]*>.*?</svg><span class="text">'
                            r'Review and correct the tool\'s choices<span class="note">Edit picture descriptions', page)
    assert review_link
    assert re.search(r'<a href="[^"]+/preview/1"><svg[^>]*>.*?</svg><span class="text">See the reading order '
                     r'\(view only\)<span class="note">[^<]*Nothing can be changed on this page\.</span>', page)
    preview_note = re.search(r'See the reading order \(view only\)<span class="note">([^<]*)', page).group(1)
    assert "picture descriptions" not in preview_note.lower()
    assert 'link.setAttribute("aria-disabled", "true")' in page and json.dumps("Opening …") in page   # a second click waits
    preview = _request(app, "GET", job_path + "/preview/1")[2].decode()
    assert (f'Nothing can be changed here. To correct a description, the title or the language, go to '
            f'<a href="{check}">Review and correct the tool&#x27;s choices</a>.') in preview
    job.language = "de"
    page = _request(app, "GET", job_path)[2].decode()
    assert "Lesereihenfolge ansehen (nur Ansicht)" in page and "Auf dieser Seite lässt sich nichts ändern." in page


def test_the_review_page_does_not_send_a_save_twice(app, done_job):  # noqa: F811
    job, _, check = done_job
    form = _review_page(app, check)
    assert 'id="review-form"' in form and "if (sent) { event.preventDefault(); return; }" in form
    assert '<p class="help" id="saving" role="status"></p>' in form and json.dumps("Saving your changes …") in form


def test_a_request_the_browser_gave_up_on_leaves_no_error_in_the_terminal(app):  # noqa: F811
    from pdfaccessguru.webapp.server import _handler

    class GoneBrowser:
        def write(self, data):
            raise ConnectionAbortedError(10053, "An established connection was aborted")

        def flush(self):
            pass

    handler = _handler(app).__new__(_handler(app))
    handler.request_version, handler.requestline, handler.command = "HTTP/1.1", "GET / HTTP/1.1", "GET"
    handler.wfile, handler.close_connection = GoneBrowser(), False
    handler._send(200, b"page")                                          # no exception


def test_after_saving_texts_the_hidden_text_is_not_read_again_but_after_showing_a_picture_it_is(tmp_path, monkeypatch):
    from test.webapp_review_test import _logo_pdf
    from pdfaccessguru.tagging.builder import tag_document
    import pikepdf

    original = _logo_pdf(tmp_path / "original.pdf")
    fixed = tmp_path / "fixed.pdf"
    with pikepdf.open(original) as pdf:
        tag_document(pdf)
        pdf.Root.Lang = pikepdf.String("en")
        pdf.save(fixed)
    first = review.prepare(fixed, original)
    assert first.lines and first.hidden
    review.apply(fixed, {"title": "Examples", "lang": "en-GB"})                # texts only: the pages show the same
    real, calls = review.hidden_text, []
    monkeypatch.setattr(review, "hidden_text", lambda *a, **k: calls.append(1) or real(*a, **k))
    seen = []
    second = review.prepare(fixed, original, lambda done, total: seen.append((done, total)), previous=first)
    assert calls == [] and second.lines == real(fixed) and second.version != first.version
    assert seen[-1] == (3, 3)                                                # 3 pages, no text steps
    review.apply(fixed, {}, {second.hidden[0].key: "Logo of the Institute of Examples"})   # the pages change
    third = review.prepare(fixed, original, previous=second)
    assert calls == [1] and third.lines == real(fixed) and third.hidden == []
    for data in (first, second, third):
        data.close()
