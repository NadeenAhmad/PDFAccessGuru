"""1.1.9: on the review page, what the document says (caption, nearby text, link text, where a link goes) is shown in
its own framed box, apart from the description, so it is not mistaken for the description or for the tool's words."""

from __future__ import annotations

from pdfaccessguru.webapp.pages import TEXT
from pdfaccessguru.webapp.server import App
from test.webapp_review_progress_test import done_job  # noqa: F401  (fixture)
from test.webapp_review_test import _review_page
from test.webapp_test import app  # noqa: F401  (fixture)


def test_the_text_from_the_document_is_framed_marked_and_quoted():
    box = App._from_document(TEXT["en"], "pictures", [("nearby", "Places are limited to 20 people.")], "help-x")
    assert box.startswith('<div class="from-doc" id="help-x">')
    assert "From the document, to compare with (not part of the description):" in box
    assert "Text near the picture:</span> <q>Places are limited to 20 people.</q>" in box


def test_links_say_where_they_go_and_the_german_page_is_german():
    box = App._from_document(TEXT["de"], "links", [("link_text", "Bitte melden Sie sich an"),
                                                   ("goes_to", "a place in this document")], "help-y")
    assert "Aus dem Dokument, zum Vergleich (nicht Teil der Beschreibung):" in box
    assert "Text um den Link:</span> <q>Bitte melden Sie sich an</q>" in box
    assert "Der Link führt zu:</span> einer Stelle in diesem Dokument" in box


def test_each_description_has_its_own_heading_and_label(app, done_job):  # noqa: F811
    _, _, check = done_job
    page = _review_page(app, check)
    assert '<h3 class="entry-head" id="head-' in page
    assert "Description that screen readers read instead of the picture" in page
    assert 'aria-labelledby="head-' in page


def test_one_save_button_and_a_box_per_group_that_is_not_ticked_before_the_user_does(app, done_job):  # noqa: F811
    import re
    from urllib.parse import urlencode

    from test.webapp_review_test import _save

    _, _, check = done_job
    page = _review_page(app, check)
    assert page.count('type="submit"') == 1 and "Save my changes" in page            # one save is enough (user study)
    assert 'name="accept"' not in page
    box = re.search(r'<input type="checkbox" id="reviewed-pictures" name="reviewed-pictures" value="1"[^>]*>', page)
    assert box and "checked" not in box.group(0)                                     # nothing preselected
    assert "I have checked all picture descriptions" in page
    version = re.search(r'name="version" value="([^"]+)"', page).group(1)
    saved = _save(app, check, urlencode({"version": version, "reviewed-pictures": "1"}).encode())
    assert "Picture descriptions (1) – reviewed" in saved
    assert re.search(r'id="reviewed-pictures" name="reviewed-pictures" value="1" checked>', saved)


def test_result_page_links_have_symbols_and_none_looks_already_chosen(app, done_job):  # noqa: F811
    import re

    from pdfaccessguru.webapp.pages import CSS
    from test.webapp_test import _request

    _, job_path, _ = done_job
    page = _request(app, "GET", job_path)[2].decode()
    downloads = page.split('id="downloads-heading"')[1].split("</section>")[0]
    assert downloads.count('<svg class="icon"') == 3 and downloads.count(" download>") == 3
    assert ".links a.main" not in CSS                                                # no highlighted "chosen" link
    # the logo goes where "Make another PDF accessible" goes (user study)
    logo = re.search(r'<a class="brand" href="([^"]+)"', page).group(1)
    again = re.search(r'<a class="button secondary" href="([^"]+)">Make another PDF accessible', page).group(1)
    assert logo == again
