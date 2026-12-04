"""
What the tool does when no AI model is available (Phase 4), and how it tells the user.

Every task that can use an AI also works without one. The simple method is used, and the report
says once per task, in plain words, what was done instead, so the user knows which texts to
check. Some tasks use the simple method first even with an AI, because it is reliable and fast
(e.g. the language of long text).
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache

from pdfaccessguru.LLM import client
from pdfaccessguru.LLM.client import settings
from pdfaccessguru.pipeline.reporting.writer import report_info, report_warn

# What the report says when a task had to do without an AI (one sentence each).
FALLBACK_NOTES = {
    "language": "The language of some short texts could not be recognised without an AI model, "
                "so the language of the whole document was used for them.",
    "alt_text": "Picture descriptions were written from the text in and around each picture, "
                "without an AI model. Please review them.",
    "link_text": "Link descriptions were made from each link's text or address, without an AI model.",
    "title": "The document title was taken from its first heading or first line, without an AI model.",
    "unicode": "Some characters could not be identified without an AI model; they are listed as still open.",
    "form_field": "Form field descriptions were made from the field names, without an AI model. Please review them.",
    "formula": "Formula descriptions were made from the text of each formula, without an AI model. Please review them.",
    "table": "Some table rows could not be worked out without an AI model; they are listed as still open.",
}

_noted: set[str] = set()
_rules_instead: Counter = Counter()      # texts written by simple rules although an AI was set up (1.1.8)
_problem_at_start = False


def ai_available() -> bool:
    """An AI is set up and can still be used in this run (1.1.8: not after the online AI stopped, see client.problem())."""
    config = settings()
    return config.available and (config.local or client.problem() is None)


def start_run() -> None:
    """Called at the start of each run: report which AI is used, and forget earlier notes. 1.1.8: an online API key
    is checked first (free); if the service does not accept it or its credit is used up, no AI is used in this
    run and the report says why and what to do."""
    global _problem_at_start
    _noted.clear()
    _rules_instead.clear()
    client.set_problem(None)
    _problem_at_start = False
    config = settings(refresh=True)
    if config.available and not config.local:
        check = client.check_key(config.provider, config.api_key, config.text_model)
        if not check.ok:
            client.set_problem(check)
            _problem_at_start = True
            report_warn(problem_message(check, "start"))
            return
    if config.available:
        report_info(f"Texts such as picture descriptions are written by: {config.describe()}.")
    else:
        report_warn(
            f"No AI model is used ({config.reason}). Picture descriptions, link texts and similar "
            "texts are written with simple rules instead, which can be less helpful. To use an AI, "
            "install Ollama (a free AI that runs on this computer), or add a key for an online AI like "
            "ChatGPT (OpenAI) or OpenRouter; "
            "'pdfaccessguru doctor' shows how.")


def note_fallback(task: str) -> None:
    """Say once per run that a task was done without an AI."""
    if task in _noted:
        return
    _noted.add(task)
    report_info("Without AI: " + FALLBACK_NOTES.get(task, f"{task} was done with simple rules."))


def wrote_with_rules(task: str, count: int = 1) -> None:
    """
    A text was written by simple rules (1.1.8). Without an AI set up, the report says so once per task, as before.
    With an AI set up (it stopped, or gave no usable answer for this text), it is counted, so the report says how
    many texts of each kind were written by rules instead of by the AI.
    """
    if count <= 0:
        return
    if settings().available:
        _rules_instead[task] += count
    else:
        note_fallback(task)


def problem_when() -> str | None:
    """"start" if the online AI could not be used at all in this run, "during" if it stopped during it, else None."""
    if client.problem() is None:
        return None
    return "start" if _problem_at_start else "during"


def finish_run() -> None:
    """Called after the fixes: say if the online AI stopped during the run, and which texts the rules wrote instead."""
    check = client.problem()
    if check is not None and not _problem_at_start:
        report_warn(problem_message(check, "during"))
    if _rules_instead:
        report_info(rules_instead_message(dict(_rules_instead)))


# --- what the app and the report say when the online AI cannot be used (1.1.8) -------------------------------------

_SITES = {"OpenRouter": "openrouter.ai", "OpenAI": "platform.openai.com"}
_PROBLEM_TEXTS = {
    "en": {
        "key_rejected": "{service} did not accept your API key. It may be mistyped, deleted or expired.",
        "no_credit": "The credit for your API key at {service} is used up.",
        "unreachable": "{service} could not be reached. Maybe there is no internet connection.",
        "start": "All descriptions were written with simple rules instead.",
        "during": "From then on, the descriptions were written with simple rules.",
        "todo_key_rejected": "What to do: create a new API key at {site}, paste it under “An online AI like ChatGPT” "
                             "and select Save API key.",
        "todo_no_credit": "What to do: add credit at {site}, or raise the limit of your API key there.",
        "todo_unreachable": "What to do: check the internet connection.",
        "todo_again": "Then make the PDF accessible again. Or choose the AI on your computer or simple rules.",
        "todo_choose": "Or choose the AI on your computer or simple rules.",
        "head_start": "The online AI was not used.",
        "head_during": "The online AI stopped working during this run.",
    },
    "de": {
        "key_rejected": "{service} hat Ihren API-Schlüssel nicht angenommen. Vielleicht ist er falsch kopiert, gelöscht "
                        "oder abgelaufen.",
        "no_credit": "Das Guthaben für Ihren API-Schlüssel bei {service} ist aufgebraucht.",
        "unreachable": "{service} war nicht erreichbar. Vielleicht besteht keine Internetverbindung.",
        "start": "Alle Beschreibungen wurden stattdessen mit einfachen Regeln geschrieben.",
        "during": "Ab dann wurden die Beschreibungen mit einfachen Regeln geschrieben.",
        "todo_key_rejected": "Was Sie tun können: Erstellen Sie bei {site} einen neuen API-Schlüssel, fügen Sie ihn unter "
                             "„Eine Online-KI wie ChatGPT“ ein und wählen Sie API-Schlüssel speichern.",
        "todo_no_credit": "Was Sie tun können: Laden Sie bei {site} Guthaben auf, oder erhöhen Sie dort das Limit Ihres "
                          "API-Schlüssels.",
        "todo_unreachable": "Was Sie tun können: Prüfen Sie die Internetverbindung.",
        "todo_again": "Machen Sie die PDF dann noch einmal barrierefrei. Oder wählen Sie die KI auf Ihrem Computer oder "
                      "einfache Regeln.",
        "todo_choose": "Oder wählen Sie die KI auf Ihrem Computer oder einfache Regeln.",
        "head_start": "Die Online-KI wurde nicht verwendet.",
        "head_during": "Die Online-KI hat während dieses Durchlaufs aufgehört zu arbeiten.",
    },
}


def problem_message(check, when: str, language: str = "en") -> str:
    """
    Plain words for a problem with the online AI, in English or German: what happened, what it means and what to do.
    when: "start" (no AI used in this run), "during" (it stopped during the run), "before" (the app checks the key
    before a run starts or when it is saved: no consequence yet).
    """
    words = _PROBLEM_TEXTS["de" if language == "de" else "en"]
    service = check.service or "The online AI"
    site = _SITES.get(check.service, "the website of the AI service")
    parts = []
    if when in ("start", "during"):
        parts.append(words["head_" + when])
    parts.append(words[check.state].format(service=service))
    if when in ("start", "during"):
        parts.append(words[when])
    parts.append(words["todo_" + check.state].format(site=site))
    parts.append(words["todo_again"] if when in ("start", "during") else words["todo_choose"])
    return " ".join(parts)


_KINDS = {
    "alt_text": (("picture description", "picture descriptions"), ("Bildbeschreibung", "Bildbeschreibungen")),
    "formula": (("formula description", "formula descriptions"), ("Formelbeschreibung", "Formelbeschreibungen")),
    "link_text": (("link description", "link descriptions"), ("Linkbeschreibung", "Linkbeschreibungen")),
    "form_field": (("form field description", "form field descriptions"),
                   ("Beschreibung eines Formularfelds", "Beschreibungen von Formularfeldern")),
    "title": (("title", "titles"), ("Titel", "Titel")),
}
_RULES_INSTEAD = ("Written with simple rules instead of the AI: ", "Statt von der KI mit einfachen Regeln geschrieben: ")


def rules_instead_message(counts: dict, language: str = "en") -> str:
    german = language == "de"
    parts = []
    for task, count in counts.items():
        names = _KINDS.get(task, ((task, task), (task, task)))[1 if german else 0]
        parts.append(f"{count} {names[0] if count == 1 else names[1]}")
    return _RULES_INSTEAD[german] + ", ".join(parts) + "."


@lru_cache(maxsize=1)
def _language_identifier():
    from py3langid.langid import MODEL_FILE, LanguageIdentifier
    return LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)


def detect_language(text: str | None, min_confidence: float = 0.9) -> str | None:
    """
    The language of a text as a language tag ("de", "en", ...), or None if the text is too
    short or the result is not clear enough. Works without an AI (word and letter statistics).
    """
    if not text:
        return None
    letters = sum(char.isalpha() for char in text)
    if letters < 12:
        return None
    language, confidence = _language_identifier().classify(text[:5000])
    return language if confidence >= min_confidence else None


# German versions of the notes above, for German reports (Phase 7a).
_NOTES_DE = {
    "language": "Die Sprache einiger kurzer Texte ließ sich ohne KI-Modell nicht erkennen; für sie wurde die "
                "Sprache des ganzen Dokuments verwendet.",
    "alt_text": "Bildbeschreibungen wurden ohne KI-Modell aus dem Text in und um jedes Bild erstellt. Bitte sehen Sie sie durch.",
    "link_text": "Linkbeschreibungen wurden ohne KI-Modell aus dem Text oder der Adresse jedes Links erstellt.",
    "title": "Der Dokumenttitel wurde ohne KI-Modell aus der ersten Überschrift oder ersten Zeile übernommen.",
    "unicode": "Einige Zeichen ließen sich ohne KI-Modell nicht bestimmen; sie stehen bei den offenen Problemen.",
    "form_field": "Beschreibungen von Formularfeldern wurden ohne KI-Modell aus den Feldnamen erstellt. Bitte sehen Sie sie durch.",
    "formula": "Formelbeschreibungen wurden ohne KI-Modell aus dem Text jeder Formel erstellt. Bitte sehen Sie sie durch.",
    "table": "Einige Tabellenzeilen ließen sich ohne KI-Modell nicht bestimmen; sie stehen bei den offenen Problemen.",
}


def translate_note(message: str) -> str:
    """The German version of a note or status line written by this module (else unchanged)."""
    for key, english in FALLBACK_NOTES.items():
        if message == english:
            return _NOTES_DE[key]
    if message.startswith(_RULES_INSTEAD[0]):                  # 1.1.8
        counts = {}
        for part in message[len(_RULES_INSTEAD[0]):].rstrip(".").split(", "):
            number, _, name = part.partition(" ")
            task = next((task for task, (english, _) in _KINDS.items() if name in english), None)
            if not number.isdigit() or task is None:
                return message
            counts[task] = int(number)
        return rules_instead_message(counts, "de")
    for when in ("start", "during"):
        for state in client.PROBLEMS:
            for service in list(_SITES) + [""]:
                check = client.KeyCheck(state, service)
                if message == problem_message(check, when):
                    return problem_message(check, when, "de")
    if message.startswith("Texts such as picture descriptions are written by: "):
        who = message[len("Texts such as picture descriptions are written by: "):].rstrip(".")
        who = who.replace("on this computer", "auf diesem Computer").replace("in the cloud", "in der Cloud").replace("model", "Modell")
        return f"Texte wie Bildbeschreibungen schreibt: {who}."
    if message.startswith("No AI model is used"):
        return ("Es wird kein KI-Modell verwendet. Bildbeschreibungen, Linktexte und ähnliche Texte werden "
                "stattdessen mit einfachen Regeln erstellt, die weniger hilfreich sein können. Für eine KI "
                "installieren Sie Ollama (eine kostenlose KI, die auf diesem Computer läuft) oder hinterlegen "
                "einen Schlüssel für eine Online-KI wie ChatGPT (OpenAI) oder OpenRouter; 'pdfaccessguru doctor' zeigt, wie.")
    return message
