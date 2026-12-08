"""1.1.9: texts are shortened only by whole sentences, never cut inside one."""

from pdfaccessguru.whole_sentences import sentences, whole_sentences


def test_short_text_is_unchanged():
    assert whole_sentences("Short.", 40) == "Short."


def test_keeps_the_whole_sentences_that_fit():
    text = "Main finding is X. Second sentence. Third one is long and does not fit."
    assert whole_sentences(text, 40) == "Main finding is X. Second sentence."


def test_a_first_sentence_longer_than_the_limit_is_kept_complete():
    first = "A flowchart with three steps: register online, attend both days and get your certificate."
    assert whole_sentences(first + " Then go home.", 20) == first
    assert whole_sentences("word " * 50, 30) == ("word " * 50).strip()


def test_abbreviations_and_initials_do_not_end_a_sentence():
    assert sentences("See Fig. 3 for the trend. It rises.") == ["See Fig. 3 for the trend.", "It rises."]
    assert sentences("This is e.g. Data from J. Smith. Next.") == ["This is e.g. Data from J. Smith.", "Next."]
    assert sentences("Siehe z.B. Abb. 2 unten. Weiter geht es.") == ["Siehe z.B. Abb. 2 unten.", "Weiter geht es."]


def test_numbers_with_points_stay_in_their_sentence():
    assert sentences("It grew by 3.5 percent. Then it fell.") == ["It grew by 3.5 percent.", "Then it fell."]


def test_nothing_is_ever_cut_inside_a_sentence():
    text = ("The chart compares four years. Participation grew every year, from 18 people in 2023 to 31 in 2024, "
            "46 in 2025 and 64 in 2026. The largest rise was in the last year.")
    for limit in range(1, len(text) + 5):
        kept = whole_sentences(text, limit)
        assert text.startswith(kept) and kept.endswith(".")
