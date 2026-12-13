"""
The browser app (Phase 7a): a small web server on this computer only (127.0.0.1), with a random
key in every address, so no website and no other computer can use it. One job runs at a time; a
job can have several files (Phase 7b), which are fixed one after the other. Each report is in the
language of its PDF. Started with `pdfaccessguru app`; it opens the browser by itself.
"""

from __future__ import annotations

import email.parser
import email.policy
import html
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from pdfaccessguru.webapp.markdown_html import markdown_to_html
from pdfaccessguru.webapp.pages import ICONS, TEXT, choice, page, tour

MAX_UPLOAD = 300 * 1024 * 1024          # 300 MB
STATIC = Path(__file__).with_name("static")
STATIC_FILES = {path.name for path in STATIC.iterdir()} if STATIC.is_dir() else set()
IDLE_SHUTDOWN = 2 * 60 * 60              # the app stops after 2 hours without any use
UPDATE_TYPICAL_SECONDS = 45              # an update usually takes this long (measured with uv 0.13, see release notes)


@dataclass
class ReviewState:
    """
    The review page of one file (1.1.7). It is prepared in the background, so long files show how far
    it is instead of a page that loads for minutes; repeated clicks join the preparation that runs.
    Saving runs in the background too, because the page is prepared again afterwards.
    """
    running: str = ""                    # "", "build" (preparing) or "save"
    done: int = 0
    total: int = 0
    data: object = None                  # review.ReviewData of the current version of the file
    message: str = ""                    # shown once on the next review page ("Saved.", or what went wrong)
    alert: bool = False
    error: str = ""                      # the preparation failed
    saved: dict | None = None            # the last form that was saved (the same form again is a second click)
    # 1.2: a save that was refused: the form as the user sent it (shown again, so nothing typed is lost) and the
    # field the message is about (shown next to it; the page moves to it)
    failed_form: dict | None = None
    failed_field: str = ""
    worker: threading.Thread | None = None
    guard: threading.Lock = field(default_factory=threading.Lock)     # starting and ending work
    work: threading.Lock = field(default_factory=threading.Lock)      # one build or save at a time
    idle: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        self.idle.set()


@dataclass
class Result:
    """One file of a job."""
    name: str
    source: Path
    state: str = "waiting"               # waiting, running, done, error, stopped
    error: str = ""
    passes: bool = False
    fixed: int = 0                       # 1.2: problems that disappeared (was: found - still open)
    new: int = 0                         # 1.2: problems that appeared while fixing
    still_open: int = 0
    to_check: int = 0
    language: str = "en"                 # language of the report (= of the PDF)
    files: dict[str, str] = field(default_factory=dict)    # kind (pdf, report_pdf, report_md) -> key in Job.files
    report_html: str = ""
    report: dict | None = None           # the pipeline report; the user's review is added to it
    review_list: bool = False            # the user asked for the review list in the report
    checked: set[str] = field(default_factory=set)          # groups of texts the user marked as checked
    preview: str = ""                                       # "what a screen reader reads", made on request
    review: ReviewState = field(default_factory=ReviewState)  # the review page (1.1.7)


@dataclass
class Job:
    job_id: str
    name: str                            # the file name, or "3 files"
    language: str                        # language of the app pages
    folder: Path
    results: list[Result] = field(default_factory=list)
    text: str = ""
    fraction: float = 0.0
    state: str = "running"               # running, done, error, stopped
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)
    files: dict[str, Path] = field(default_factory=dict)
    ai_problem: object = None            # 1.1.8: why the online AI stopped (client.KeyCheck), shown on the pages
    ai_problem_when: str = ""            # "start" (not used at all) or "during" (stopped during the run)


class App:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(18)
        self.work = Path(tempfile.mkdtemp(prefix="pdfaccessguru-app-"))
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.last_use = time.time()
        self.server: ThreadingHTTPServer | None = None
        self.tools_state = "idle"                 # idle, running, done, failed
        self.tools_text = ""
        self.update = None                        # UpdateInfo, if a newer version exists
        self.update_failed = None                 # the version an earlier "Update now" did not reach
        try:
            from pdfaccessguru.updates import failed_update
            self.update_failed = failed_update()
        except Exception:                         # never stop the app because of this note
            self.update_failed = None
        self.update_checked = threading.Event()
        self.review_wait = 1.5                    # seconds the review page waits before it shows the progress page
        threading.Thread(target=self._check_update, daemon=True).start()

    def _check_update(self) -> None:
        """Every start of the app asks PyPI (in the background), so a new version shows the first time."""
        try:
            from pdfaccessguru.updates import check_for_update
            self.update = check_for_update(daily=False)
        except Exception:
            self.update = None
        finally:
            self.update_checked.set()

    def tools_missing(self) -> bool:
        try:
            from pdfaccessguru.tool_installer import tools_missing
            return tools_missing()
        except Exception:
            return False

    def install_tools(self) -> None:
        if self.tools_state == "running":
            return
        self.tools_state, self.tools_text = "running", ""

        def run() -> None:
            from pdfaccessguru.tool_installer import ensure_tools
            try:
                ensure_tools(progress=lambda text: setattr(self, "tools_text", text))
                self.tools_state = "done"
            except Exception as error:
                self.tools_state, self.tools_text = "failed", str(error)

        threading.Thread(target=run, daemon=True).start()

    def running_job(self) -> Job | None:
        return next((job for job in self.jobs.values() if job.state == "running"), None)

    # --- the work ------------------------------------------------------------------------------

    def start_job(self, uploads: list[tuple[str, bytes]], options: dict[str, str]) -> Job:
        language = "de" if options.get("language_ui") == "de" else "en"
        job_id = secrets.token_hex(6)
        folder = self.work / job_id
        folder.mkdir()
        results = []
        for number, (upload_name, data) in enumerate(uploads, start=1):
            name = Path(upload_name).name or "document.pdf"
            source = folder / str(number) / name           # own folder: two uploads may have the same name
            source.parent.mkdir()
            source.write_bytes(data)
            results.append(Result(name, source))
        title = results[0].name if len(results) == 1 else TEXT[language]["n_files"].format(n=len(results))
        job = Job(job_id, title, language, folder, results)
        self.jobs[job_id] = job
        threading.Thread(target=self._run, args=(job, options), daemon=True).start()
        return job

    def _run(self, job: Job, options: dict[str, str]) -> None:
        ai = options.get("ai", "none")
        model = ""
        if ai == "ollama":
            from pdfaccessguru.LLM.client import local_models

            model = options.get("ollama_model", "") if options.get("ollama_model", "") in local_models() else ""
            if model:
                remember("ollama_model", model)
        elif ai == "cloud":
            model = options.get("online_model", "").strip()
            model = model if re.fullmatch(r"[A-Za-z0-9._:/@-]{1,120}", model) else ""
            if model:
                remember("online_model", model)
        for name in ("PDFACCESSGURU_VISION_MODEL", "PDFACCESSGURU_TEXT_MODEL"):
            if model:
                os.environ[name] = model
            else:
                os.environ.pop(name, None)                  # the automatic choice (or the settings file) applies
        if ai == "cloud":                                   # the only choice that sends anything away
            os.environ["PDFACCESSGURU_AI"] = "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "openai"
            os.environ.pop("PDFACCESSGURU_PRIVACY", None)
        else:                                               # Ollama or simple rules: nothing leaves the computer
            os.environ["PDFACCESSGURU_AI"] = "ollama" if ai == "ollama" else "none"
            os.environ["PDFACCESSGURU_PRIVACY"] = "local"
        detail = options.get("detail", "standard")         # how detailed AI picture descriptions are (1.1)
        os.environ["PDFACCESSGURU_DESCRIPTIONS"] = detail if detail in ("brief", "standard", "detailed") else "standard"
        t = TEXT[job.language]
        count = len(job.results)
        for index, result in enumerate(job.results):
            if job.cancel.is_set():
                result.state = "stopped"
                continue
            result.state = "running"

            def progress(text: str, fraction: float, index=index, result=result) -> None:
                prefix = t["file_n_of"].format(n=index + 1, total=count, name=result.name) + ": " if count > 1 else ""
                # 1.2: the bar never goes back (e.g. "Writing the report" at 97 % after the run said 100 %)
                job.text, job.fraction = prefix + text, max(job.fraction, (index + fraction) / count)
                if job.ai_problem is None and ai == "cloud":       # 1.1.8: said at once, not only in the report
                    self._note_ai_problem(job)

            try:
                self._fix_one(job, index + 1, result, options, progress)
                result.state = "done"
                if job.ai_problem is None and ai == "cloud":
                    self._note_ai_problem(job)
            except InterruptedError:
                result.state = "stopped"
            except Exception as error:                     # shown to the user in plain words
                result.state, result.error = "error", str(error) or error.__class__.__name__
        if count > 1 and any(result.state == "done" for result in job.results):
            self._zip_all(job)
        states = {result.state for result in job.results}
        if "done" in states:
            job.state = "done"
        elif "error" in states:
            job.state = "error"
            job.error = next(result.error for result in job.results if result.state == "error")
        else:
            job.state = "stopped"
        job.fraction, job.text = 1.0, ""

    @staticmethod
    def _note_ai_problem(job: Job) -> None:
        from pdfaccessguru.LLM.client import problem
        from pdfaccessguru.LLM.fallback import problem_when

        job.ai_problem, job.ai_problem_when = problem(), problem_when() or "during"

    def _fix_one(self, job: Job, number: int, result: Result, options: dict[str, str], progress) -> None:
        from pdfaccessguru.pipeline.pipeline import run_pipeline
        from pdfaccessguru.reporting import build_report_metrics
        from pdfaccessguru.reporting.report_language import report_language

        source = result.source
        output = source.with_name(f"{source.stem}_accessible.pdf")
        report = run_pipeline(str(source), str(output), progress_callback=progress, cancel_event=job.cancel,
                              owner_password=options.get("password") or None,
                              fix_contrast=options.get("fix_contrast") == "on")
        progress(TEXT[job.language]["writing_report"], 0.97)
        job.files[f"{number}/{output.name}"] = output
        result.files["pdf"] = f"{number}/{output.name}"
        result.report, result.review_list = report, options.get("review") == "on"
        result.language = report_language(output)
        metrics = build_report_metrics(report)
        result.passes, result.fixed, result.still_open = metrics.passes_verapdf, metrics.fixed_count, metrics.remaining_count
        result.new = metrics.new_count
        self._write_report(job, number, result)

    def _write_report(self, job: Job, number: int, result: Result) -> None:
        """
        The report (text, PDF, pictures of the review list) and its view on the result page, from
        result.report. Written again whenever the user saves on the review page, so the report
        always includes their changes (Phase 12c). The review list always shows the pictures.
        """
        from pdfaccessguru.reporting import (
            build_customer_report_images, build_customer_report_markdown, build_customer_report_pdf,
        )
        from pdfaccessguru.reporting.report_language import text_direction
        from pdfaccessguru.reporting.review_list import build_review_groups

        report, review, source = result.report, result.review_list, result.source
        markdown = build_customer_report_markdown(report, review, review, result.language)
        report_md = source.with_name(f"{source.stem}_report.md")
        report_md.write_text(markdown, encoding="utf-8")
        report_pdf = source.with_name(f"{source.stem}_report.pdf")
        report_pdf.write_bytes(build_customer_report_pdf(report, review, review, result.language))
        for relative, data in (build_customer_report_images(report) if review else {}).items():
            target = source.parent / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            job.files[f"{number}/{relative}"] = target
        for kind, path in (("report_pdf", report_pdf), ("report_md", report_md)):
            job.files[f"{number}/{path.name}"] = path
            result.files[kind] = f"{number}/{path.name}"
        result.to_check = sum(len(group.pending) for group in build_review_groups(report))   # as in the report
        prefix = f"/{self.token}/job/{job.job_id}/file/{number}/"
        body = markdown.split("\n", 1)[1] if markdown.startswith("# ") else markdown   # the page has its own title
        offset = 1 if len(job.results) == 1 else 2
        inner = markdown_to_html(body, lambda path: prefix + quote(path), heading_offset=offset)
        result.report_html = f'<div lang="{result.language}" dir="{text_direction(result.language)}">{inner}</div>'

    def _zip_all(self, job: Job) -> None:
        """All new files and reports of a job in one ZIP, one folder per file."""
        import zipfile

        archive = job.folder / "PDFAccessGuru.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for key, path in job.files.items():
                number, _, relative = key.partition("/")
                if not relative:                           # the ZIP file itself
                    continue
                result = job.results[int(number) - 1]
                bundle.write(path, f"{number} {Path(result.name).stem}/{relative}")
        job.files["PDFAccessGuru.zip"] = archive

    # --- pages ---------------------------------------------------------------------------------

    def updating_page(self, language: str, expected: str) -> bytes:
        """
        Shown while the update runs: the steps, a progress bar with the time that is probably left, and the new version
        in this same tab when it answers (it opens again at this address). If the old version answers again after the
        app was gone, the update did not work, and the page says what to do.
        """
        from pdfaccessguru import __version__
        from pdfaccessguru.updates import install_line

        t = TEXT[language]
        title = t["updating_title"].format(version=expected) if expected else t["updating_title_any"]
        steps = "".join(f'<li id="up-{number}" data-state="{state}"><span class="up-mark" aria-hidden="true"></span>'
                        f'<span class="up-name">{html.escape(name)}</span><span class="visually-hidden up-said"></span></li>'
                        for number, (name, state) in enumerate(zip(t["updating_steps"], ("done", "active", "waiting")),
                                                               start=1))
        data = json.dumps({"current": __version__, "expected": expected, "typical": UPDATE_TYPICAL_SECONDS,
                           "base": f"/{self.token}/", "language": language, "left": t["updating_left"],
                           "longer": t["updating_longer"], "done": t["updating_done"], "failed": t["updating_failed"],
                           "line": install_line(), "states": t["updating_states"], "elapsed": t["updating_elapsed"]})
        body = f"""
<h1>{html.escape(title)}</h1>
<p class="lead">{html.escape(t['updating_intro'])}</p>
<section class="card">
<ol class="up-steps">{steps}</ol>
<div class="progress-head"><label for="up-bar">{t['progress_label']}</label><span id="up-elapsed" aria-hidden="true"></span></div>
<progress id="up-bar" max="100" value="3">3%</progress>
<p id="up-left" class="help"></p>
<div class="status" role="status" aria-live="polite" id="up-status">{html.escape(t['updating_steps'][1])}</div>
<div id="up-failed" class="alert" role="alert" hidden></div>
</section>"""
        script = """<script>
(function () {
  var d = %s, $ = function (id) { return document.getElementById(id); };
  var start = Date.now(), away = false, finished = false, spoken = 0;
  function seconds() { return Math.round((Date.now() - start) / 1000); }
  function mark(number, state) {
    var item = $("up-" + number); item.dataset.state = state;
    item.querySelector(".up-said").textContent = " (" + d.states[state] + ")";
  }
  [1, 2, 3].forEach(function (n) { mark(n, $("up-" + n).dataset.state); });
  function tick() {
    if (finished) return;
    var s = seconds(), left = d.typical - s;
    $("up-elapsed").textContent = d.elapsed.replace("{m}", Math.floor(s / 60)).replace("{ss}", ("0" + s %% 60).slice(-2));
    $("up-bar").value = Math.min(95, 3 + 92 * s / d.typical);
    var text = left > 5 ? d.left.replace("{s}", Math.ceil(left / 5) * 5) : d.longer;
    $("up-left").textContent = text;
    if (s - spoken >= 20) { $("up-status").textContent = text; spoken = s; }   /* not every second for screen readers */
  }
  function done(version) {
    finished = true; mark(2, "done"); mark(3, "done"); $("up-bar").value = 100; $("up-left").textContent = "";
    $("up-status").textContent = d.done.replace("{version}", version);
    setTimeout(function () { location.href = d.base + "?lang=" + d.language + "&updated=" + encodeURIComponent(version); }, 1500);
  }
  function failed() {
    finished = true; mark(2, "failed");
    var box = $("up-failed"); box.hidden = false;
    box.innerHTML = "<p></p><p><code></code></p>";
    box.querySelector("p").textContent = d.failed;
    box.querySelector("code").textContent = d.line;
    $("up-left").textContent = "";
  }
  function poll() {
    if (finished) return;
    fetch(d.base + "version", {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (answer) {
      if (answer.version !== d.current && (!d.expected || answer.version === d.expected)) { mark(3, "active"); done(answer.version); }
      else if (away) { failed(); }                     /* the old version opened again: the update did not work */
      else { setTimeout(poll, 2000); }
    }).catch(function () { away = true; setTimeout(poll, 2000); });
  }
  tick(); setInterval(tick, 1000); setTimeout(poll, 2500);
})();
</script>""" % data
        return page(language, title, body, script, token=self.token, tour_link=False)   # stay on this page meanwhile

    def form(self, language: str, message: str = "", ai_choice: str = "", updated: str = "") -> bytes:
        from pdfaccessguru.updates import install_line

        t = TEXT[language]
        other = "de" if language == "en" else "en"
        busy = self.running_job() is not None
        alert = f'<div class="alert" role="alert">{html.escape(message)}</div>' if message else ""
        self.update_checked.wait(timeout=2.5)     # the first page waits a moment for the answer, later pages not
        from pdfaccessguru import __version__
        if updated and updated == __version__:
            alert += f'<div class="status" role="status">{html.escape(t["updated_ok"].format(version=updated))}</div>'
        if self.update_failed:
            alert += (f'<div class="alert" role="alert"><p>{html.escape(t["update_failed"].format(version=self.update_failed))}</p>'
                      f'<p><code>{html.escape(install_line())}</code></p></div>')
        notices = ""
        if self.update is not None:
            notices += f"""<section class="status" aria-labelledby="update-text"><p id="update-text">{html.escape(t['update'].format(version=self.update.latest))}</p>
<form method="post" action="/{self.token}/update"><p class="help" id="update-help">{t['update_help']}</p>
<p><button type="submit" aria-describedby="update-help">{t['update_button']}</button></p></form></section>"""
        tools_needed = self.tools_missing()
        watch = first = ""
        if self.tools_state == "running":
            # 1.1.7: the download is the first step, at the top of the page; the rest waits for it
            first = f"""<section class="card first-step" id="tour-0" aria-labelledby="tools-heading">
<h2 id="tools-heading">{t['tools_first_working']}</h2>
<div class="status" role="status" id="tools-status">{html.escape(t["tools_working"].format(text=self.tools_text or "…"))}</div>
<p id="tools-progress"><a href="/{self.token}/?lang={language}">{t["progress_label"]}</a></p>
<p class="help">{t['tools_meanwhile']}</p></section>"""
            watch = self._tools_watch(t)
        elif self.tools_state == "done":
            notices += f'<div class="status" role="status">{t["tools_done"]}</div>'
        if tools_needed and self.tools_state != "running":
            failed = (f'<div class="alert" role="alert">{html.escape(t["tools_failed"].format(error=self.tools_text))}</div>'
                      if self.tools_state == "failed" else "")
            first = f"""<section class="card first-step" id="tour-0" aria-labelledby="tools-heading">
<h2 id="tools-heading">{t['tools_first']}</h2>
{failed}<p id="tools-text">{t['tools_needed']}</p>
<form method="post" action="/{self.token}/install?lang={language}"><p><button type="submit" class="big" aria-describedby="tools-text">{t['tools_button']}</button></p></form>
<p class="help">{t['tools_meanwhile']}</p></section>"""
        elif self.tools_state == "failed":
            notices += f'<div class="alert" role="alert">{html.escape(t["tools_failed"].format(error=self.tools_text))}</div>'
        if tools_needed:                          # why the start button cannot be used yet, said right next to it
            reason = t["start_waits_for_tools"] if self.tools_state == "running" else t["start_needs_tools"]
        else:
            reason = t["busy"] if busy else ""
        busy = busy or tools_needed
        body = f"""
<h1>{t['hero_title']}</h1>
{first}
<p class="lead">{t['intro']}</p>
<ul class="promises"><li>{t['promise_local']}</li><li>{t['promise_original']}</li><li>{t['promise_standard']}</li><li>{t['promise_free']}</li></ul>
{alert}
{notices}
{f'<div class="status" role="status">{t["busy"]}</div>' if busy and not tools_needed else ''}
<form method="post" action="/{self.token}/start" enctype="multipart/form-data" id="start-form">
<input type="hidden" name="language_ui" value="{language}">
<fieldset class="card" id="tour-1"><legend><h2><span class="num" aria-hidden="true">1</span>{t['file_legend'][3:]}</h2></legend>
  <div class="drop">
  <label for="file">{t['file_label']}</label>
  <p class="help" id="file-help">{t['file_help']}</p>
  <input type="file" id="file" name="file" accept="application/pdf,.pdf" multiple required aria-describedby="file-help">
  </div>
</fieldset>
<fieldset class="card" id="tour-2" aria-describedby="ai-intro"><legend><h2><span class="num" aria-hidden="true">2</span>{t['ai_legend'][3:]}</h2></legend>
  <p class="help" id="ai-intro">{t['ai_intro']}</p>
{self._ai_choices(t, ai_choice)}
</fieldset>
<fieldset class="card" id="tour-3"><legend><h2><span class="num" aria-hidden="true">3</span>{t['contrast_legend'][3:]}</h2></legend>
{choice("checkbox", "fix_contrast", "on", "fix-contrast", t['contrast_label'], [t['contrast_help']])}
</fieldset>
<fieldset class="card" id="tour-4" aria-describedby="report-language"><legend><h2><span class="num" aria-hidden="true">4</span>{t['report_legend'][3:]}</h2></legend>
  <p class="help" id="report-language">{t['report_language']}</p>
{choice("checkbox", "review", "on", "review", t['review_label'], [t['review_help']])}
</fieldset>
<fieldset class="card" id="tour-5"><legend><h2><span class="num" aria-hidden="true">5</span>{t['protected_legend'][3:]}</h2></legend>
  <label for="password">{t['password_label']}</label>
  <p class="help" id="password-help">{t['password_help']}</p>
  <input type="password" id="password" name="password" autocomplete="off" aria-describedby="password-help">
</fieldset>
<div class="actions" id="tour-6"><div class="alert" role="alert" id="start-problem" hidden></div>
<button type="submit" class="big" id="start-button"{' disabled aria-describedby="start-reason"' if busy else ''}>{t['start']} <span aria-hidden="true">→</span></button>
{f'<p class="help start-reason" id="start-reason">{html.escape(reason)}</p>' if busy else ''}<p class="help" role="status" id="start-checking"></p></div>
</form>
<form id="key-form" method="post" action="/{self.token}/key?lang={language}"></form>
<form id="key-remove-form" method="post" action="/{self.token}/key-remove?lang={language}"></form>
<form method="post" action="/{self.token}/quit"><p><button type="submit" class="secondary">{t['quit']}</button></p></form>
{self._key_check_script(language)}
"""
        nav = (f'<nav aria-label="{t["lang_nav"]}"><a href="/{self.token}/?lang={other}" lang="{other}">'
               f'{"Deutsch" if other == "de" else "English"}</a></nav>')
        tools = "running" if self.tools_state == "running" else "needed" if tools_needed else ""
        body += tour(language, self.token, auto=not tour_seen(), tools=tools)
        return page(language, t["title"], body, watch, token=self.token, nav=nav)

    def _key_check_script(self, language: str) -> str:
        """
        1.1.8: before a run with the online AI, the page asks the service (through the app, free) whether it accepts
        the saved API key and has credit. If not, it says why and what to do right above the start button, and the
        chosen files stay chosen. If the check cannot be made, the run starts as before (the run checks again).
        Without JavaScript the app checks when the form arrives.
        """
        data = json.dumps({"url": f"/{self.token}/key-check?lang={language}",
                           "checking": TEXT[language]["key_checking"]})
        return """<script>
(function () {
  var d = %s, form = document.getElementById("start-form"), problem = document.getElementById("start-problem");
  if (!form || !window.fetch) return;
  var checked = false;
  form.addEventListener("submit", function (event) {
    var cloud = document.getElementById("ai-cloud");
    if (checked || !cloud || !cloud.checked) return;
    event.preventDefault();
    var button = document.getElementById("start-button"), checking = document.getElementById("start-checking");
    button.disabled = true; problem.hidden = true; checking.textContent = d.checking;
    fetch(d.url, {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (answer) {
      button.disabled = false; checking.textContent = "";
      if (answer.ok) { checked = true; form.requestSubmit ? form.requestSubmit(button) : form.submit(); return; }
      problem.textContent = answer.message; problem.hidden = false;
      problem.scrollIntoView({block: "center"});
    }).catch(function () { button.disabled = false; checking.textContent = ""; checked = true; form.submit(); });
  });
})();
</script>""" % data

    def _tools_watch(self, t: dict) -> str:
        """
        While the helper programs download, the start page asks every few seconds how far it is. When they are
        ready, the start button works right away (no reload, so a file chosen meanwhile stays chosen); if the download
        failed, the page reloads and says why. Without JavaScript, the "Progress" link above does the same.
        """
        data = json.dumps({"url": f"/{self.token}/tools", "working": t["tools_working"], "done": t["tools_done"],
                           "now": t["tools_start_now"]})
        return """<script>
(function () {
  var d = %s, $ = function (id) { return document.getElementById(id); };
  function poll() {
    fetch(d.url, {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (s) {
      if (s.state === "running") {
        if (s.text) $("tools-status").textContent = d.working.replace("{text}", s.text);
        setTimeout(poll, 1500);
      } else if (s.state === "done" && s.ready) {
        $("tools-status").textContent = d.done + " " + d.now;   /* announced */
        $("tools-heading").textContent = d.done;
        $("tools-progress").hidden = true;
        document.querySelectorAll(".first-step .help").forEach(function (help) { help.hidden = true; });
        var button = $("start-button"), reason = $("start-reason");
        button.disabled = false; button.removeAttribute("aria-describedby");
        if (reason) reason.remove();
      } else { window.location.reload(); }
    }).catch(function () { setTimeout(poll, 3000); });
  }
  setTimeout(poll, 1500);
})();
</script>""" % data

    def _ai_choices(self, t: dict, ai_choice: str = "") -> str:
        """Section 2: what stays on this computer, and what is sent over the internet. Each box says
        what is set up; an option that is not set up cannot be chosen. The safe choice is preselected.
        Under a box: which model to use, and (online) a field for the key, so nobody has to edit a file. These open
        when their option is chosen (without JavaScript they are always shown). The online AI can be chosen before a
        key is saved, so the key field can be reached; starting without a key asks for it."""
        from pdfaccessguru.LLM.client import local_models, model_reads_pictures, online_key_service

        models, service = local_models(), online_key_service()
        chosen = ai_choice if ai_choice in ("ollama", "none", "cloud") else ""   # set only by the person, never a default
        # the preselected model is the one 1.1.6 preselected: the last choice, else the first in local_models()
        model = remembered("ollama_model") if remembered("ollama_model") in models else (models[0] if models else "")
        if model:
            ollama_state = html.escape(t["ai_ollama_found"].format(model=model))
        else:                                     # no model name here: it was read as "you have this model"
            link = (f'<a href="https://ollama.com" target="_blank" rel="noopener noreferrer">ollama.com '
                    f'({html.escape(t["opens_new_tab"])})</a>')
            ollama_state = html.escape(t["ai_ollama_missing"]).replace("{link}", link)
        key_state, key_part = self._key_part(t, service)
        # 1.1.7: models that read pictures first (by what Ollama says it can do), and marked as such
        reads = {name: model_reads_pictures(name) for name in models}
        shown = sorted(models, key=lambda name: (reads[name] is not True, models.index(name)))
        label = lambda name: name + ("" if reads[name] is None else
                                     f" – {t['model_reads_pictures'] if reads[name] else t['model_text_only']}")
        options = "".join(f'<option value="{html.escape(name)}"{" selected" if name == model else ""}>{html.escape(label(name))}</option>'
                          for name in shown)
        ollama_pick = (f"""  <div class="choice-extra" data-for="ai-ollama"><label for="ollama-model">{t['model_label']}</label>
  <p class="help" id="ollama-model-help">{t['ollama_model_help']}</p>
  <select id="ollama-model" name="ollama_model" aria-describedby="ollama-model-help">{options}</select></div>""" if models else "")
        online_model = self._online_model(service)
        key_url, key_remove_url = f"/{self.token}/key?lang={t['lang_code']}", f"/{self.token}/key-remove?lang={t['lang_code']}"
        suggestions = "".join(f'<option value="{name}"></option>' for name in
                              ("openai/gpt-6-luna", "google/gemma-4-26b-a4b-it", "gpt-6-luna"))
        online_pick = f"""  <div class="choice-extra" data-for="ai-cloud"><div id="key-part">{key_part}</div>
  <label for="online-model">{t['model_label']}</label>
  <p class="help" id="online-model-help">{t['online_model_help']}</p>
  <input type="text" id="online-model" name="online_model" value="{html.escape(online_model)}" list="online-models" autocomplete="off" spellcheck="false" aria-describedby="online-model-help">
  <datalist id="online-models">{suggestions}</datalist></div>"""
        return f"""  <div role="group" aria-labelledby="ai-local"><h3 class="group" id="ai-local">{t['ai_group_local']}</h3>
{choice("radio", "ai", "ollama", "ai-ollama", t['ai_ollama'], [t['ai_ollama_help'], ollama_state], checked=bool(model) and chosen not in ("cloud", "none"), disabled=not model, html_last=True)}
{ollama_pick}
{choice("radio", "ai", "none", "ai-none", t['ai_none'], [t['ai_none_help']], checked=chosen == "none" or (not model and chosen != "cloud"))}
  </div>
  <div role="group" aria-labelledby="ai-online"><h3 class="group" id="ai-online">{t['ai_group_online']}</h3>
{choice("radio", "ai", "cloud", "ai-cloud", t['ai_cloud'], [t['ai_cloud_help'], t['ai_key_promise'], key_state], checked=chosen == "cloud")}
{online_pick}
  </div>

  <div role="radiogroup" id="detail-group" aria-labelledby="detail-head" aria-describedby="detail-note"><h3 class="group" id="detail-head">{t['detail_group']}</h3>
  <p class="help" id="detail-note">{t['detail_note']}</p>
{choice("radio", "detail", "brief", "detail-brief", t['detail_brief'], [t['detail_brief_help']])}
{choice("radio", "detail", "standard", "detail-standard", t['detail_standard'], [t['detail_standard_help']], checked=True)}
{choice("radio", "detail", "detailed", "detail-detailed", t['detail_detailed'], [t['detail_detailed_help']])}
  </div>
<script>
(function () {{
  var radios = document.querySelectorAll('input[name="ai"]');
  function show() {{
    radios.forEach(function (radio) {{
      var extra = document.querySelector('[data-for="' + radio.id + '"]');
      if (extra) extra.hidden = !radio.checked;
    }});
    var none = document.getElementById("ai-none");          /* simple rules have no levels of detail */
    document.getElementById("detail-group").hidden = !!(none && none.checked);
  }}
  radios.forEach(function (radio) {{ radio.addEventListener("change", show); }});
  show();
}})();
(function () {{
  /* 1.1.7: save or remove the API key without reloading the page, so a file chosen meanwhile stays chosen.
     Without JavaScript the two small forms below the page do the same with a reload. */
  var urls = {{"key-form": "{key_url}", "key-remove-form": "{key_remove_url}"}};
  if (!window.fetch) return;
  document.addEventListener("submit", function (event) {{      /* the two forms come later in the page */
    var form = event.target, id = form.id;
    if (!urls.hasOwnProperty(id)) return;
    event.preventDefault();
    var field = document.getElementById("api-key");
    var body = id === "key-form" ? "api_key=" + encodeURIComponent(field ? field.value : "") : "";
    fetch(urls[id], {{method: "POST", body: body, headers: {{"Content-Type": "application/x-www-form-urlencoded",
                                                           "Accept": "application/json"}}}})
      .then(function (r) {{ return r.json(); }}).then(function (answer) {{
        if (!answer.ok) {{
          var error = document.getElementById("key-error");
          error.textContent = answer.message; error.hidden = false;
          if (field) field.focus();
          return;
        }}
        document.querySelector("#ai-cloud-help .state").textContent = answer.state;
        document.getElementById("key-part").innerHTML = answer.part;
        var model = document.getElementById("online-model");
        if (model && model.value === model.defaultValue) {{ model.value = answer.model; model.defaultValue = answer.model; }}
        var said = document.getElementById("key-said");
        said.textContent = answer.message; said.focus();
      }}).catch(function () {{ form.submit(); }});
  }});
}})();
</script>"""

    @staticmethod
    def _online_model(service: str) -> str:
        default_online = "gpt-6-luna" if service == "OpenAI" else "openai/gpt-6-luna"
        return remembered("online_model") or default_online

    @staticmethod
    def _key_part(t: dict, service: str, warning: str = "") -> tuple[str, str]:
        """What section 2 says about the API key, and the field to paste it (or the button to remove it).
        warning (1.1.8): what the service said about a key just saved (credit used up, not reachable)."""
        from pdfaccessguru.utils.environment_variables import api_key_end

        said = '<p class="visually-hidden" id="key-said" tabindex="-1" role="status"></p>'
        if warning:
            said += f'<p class="alert" id="key-warning">{html.escape(warning)}</p>'
        if service:
            return (t["ai_key_found"].format(name=service, end=api_key_end()),
                    f'{said}<p><button type="submit" form="key-remove-form" class="secondary">{t["key_remove"]}</button></p>')
        return t["ai_key_missing"], f"""{said}<label for="api-key">{t['key_label']}</label>
  <p class="help" id="api-key-help">{t['key_help']}</p>
  <input type="password" id="api-key" name="api_key" form="key-form" autocomplete="off" spellcheck="false" aria-describedby="api-key-help">
  <p class="alert" id="key-error" role="alert" hidden></p>
  <p><button type="submit" form="key-form" class="secondary">{t['key_save']}</button></p>"""

    def key_answer(self, language: str, saved: bool, warning: str = "") -> bytes:
        """The answer to "Save API key" / "Remove API key" for the page's script: the new text and field."""
        from pdfaccessguru.LLM.client import online_key_service

        t = TEXT[language]
        service = online_key_service()
        state, part = self._key_part(t, service, warning)
        message = (t["key_saved"] if saved else t["key_removed"]) + (" " + warning if warning else "")
        return json.dumps({"ok": True, "state": state, "part": part, "model": self._online_model(service),
                           "message": message}).encode()

    def check_saved_key(self, language: str) -> str:
        """
        1.1.8: before a run with the online AI, ask the service (free) whether it accepts the saved API key and has
        credit. Returns what to tell the person ("" if it is fine, or if the service could not say).
        """
        from pdfaccessguru.LLM import client
        from pdfaccessguru.LLM.fallback import problem_message

        provider = "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "openai"
        key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        check = client.check_key(provider, key, self._online_model(client.SERVICE_NAMES[provider]))
        return "" if check.ok else problem_message(check, "before", language)

    def job_page(self, job: Job) -> bytes:
        t = TEXT[job.language]
        if job.state == "running":
            percent = round(job.fraction * 100)
            body = f"""
<h1>{html.escape(t['working_title'].format(name=job.name))}</h1>
<p class="lead">{t['working_help']}</p>
<section class="card">
<div class="progress-head"><label for="bar">{t['progress_label']}</label><span id="percent" aria-hidden="true">{percent}%</span></div>
<progress id="bar" max="100" value="{percent}">{percent}%</progress>
<div class="status" role="status" aria-live="polite" id="status">{html.escape(job.text or '…')}</div>
<div class="alert" role="alert" id="ai-problem"{'' if job.ai_problem else ' hidden'}>{html.escape(self._ai_problem_text(job, "during"))}</div>
<form method="post" action="/{self.token}/job/{job.job_id}/cancel"><p><button type="submit" class="secondary">{t['cancel']}</button></p></form>
<noscript><p><a href="">{t['progress_label']}: {percent}%</a></p></noscript>
</section>
"""
            script = f"""<script>
(function () {{
  var last = "";
  function poll() {{
    fetch("/{self.token}/job/{job.job_id}/status").then(function (r) {{ return r.json(); }}).then(function (s) {{
      if (s.state !== "running") {{ window.location.reload(); return; }}
      var percent = Math.round(s.fraction * 100);
      document.getElementById("bar").value = percent;
      document.getElementById("percent").textContent = percent + "%";
      if (s.text && s.text !== last) {{ document.getElementById("status").textContent = s.text; last = s.text; }}
      var problem = document.getElementById("ai-problem");
      if (s.warning && problem.hidden) {{ problem.textContent = s.warning; problem.hidden = false; }}
      setTimeout(poll, 1500);
    }}).catch(function () {{ setTimeout(poll, 3000); }});
  }}
  setTimeout(poll, 1500);
}})();
</script>"""
            return page(job.language, t["working_title"].format(name=job.name), body, script, token=self.token)
        if job.state == "done":
            files = f"/{self.token}/job/{job.job_id}/file/"
            again = f'<div class="actions"><a class="button secondary" href="/{self.token}/?lang={job.language}">{t["again"]}</a></div>'
            if len(job.results) == 1:
                result = job.results[0]
                body = f"""
<h1>{html.escape(t['done_title'].format(name=job.name))}</h1>
<section class="card" aria-label="{t['summary_label']}">
{self._summary(job, result)}
</section>
<section class="card" aria-labelledby="downloads-heading"><h2 id="downloads-heading">{t['downloads']}</h2>
{self._downloads(job, result)}
</section>
<section class="card" aria-labelledby="next-heading"><h2 id="next-heading">{t['next_steps']}</h2>
{self._next_steps(job, result)}
</section>
{again}
<section class="card report" aria-labelledby="report-heading">
<h2 id="report-heading">{t['report']}</h2>
{result.report_html}
</section>
"""
                return page(job.language, t["done_title"].format(name=job.name), body, self._open_once(t), token=self.token)
            parts = [f"<h1>{html.escape(t['done_title'].format(name=job.name))}</h1>"]
            if "PDFAccessGuru.zip" in job.files:
                parts.append(f'<div class="actions"><a class="button" href="{files}PDFAccessGuru.zip" download>'
                             f'{t["download_zip"]}</a></div>')
            for number, result in enumerate(job.results, start=1):
                parts.append(f'<section class="card" aria-labelledby="file-{number}"><h2 id="file-{number}">{html.escape(result.name)}</h2>')
                if result.state == "done":
                    parts.append(self._summary(job, result))
                    parts.append(f"<h3>{t['downloads']}</h3>{self._downloads(job, result)}")
                    parts.append(f"<h3>{t['next_steps']}</h3>{self._next_steps(job, result)}")
                    parts.append(f"<details><summary>{t['show_report']}</summary>{result.report_html}</details>")
                elif result.state == "error":
                    parts.append(f'<p>{t["error_help"]}</p><div class="alert">{html.escape(result.error)}</div>')
                else:
                    parts.append(f"<p>{t['not_done']}</p>")
                parts.append("</section>")
            parts.append(again)
            return page(job.language, t["done_title"].format(name=job.name), "\n".join(parts), self._open_once(t),
                        token=self.token)
        title = t["error_title"] if job.state == "error" else t["stopped"]
        detail = (f'<p>{t["error_help"]}</p><div class="alert" role="alert">{html.escape(job.error)}</div>'
                  if job.state == "error" else f'<div class="status" role="status">{t["stopped"]}</div>')
        body = (f"<h1>{html.escape(title)}</h1><section class=\"card\">{detail}</section>"
                f'<div class="actions"><a class="button secondary" href="/{self.token}/?lang={job.language}">{t["again"]}</a></div>')
        return page(job.language, title, body, token=self.token)

    def _summary(self, job: Job, result: Result) -> str:
        """Pass or not, in words and with a mark (never by colour alone), and the main numbers."""
        t = TEXT[job.language]
        badge = (f'<p class="badge ok"><span class="mark" aria-hidden="true">✓</span>{t["badge_ok"]}</p>' if result.passes
                 else f'<p class="badge warn"><span class="mark" aria-hidden="true">!</span>{t["badge_warn"]}</p>')
        numbers = ((t["n_fixed"], result.fixed), (t["n_open"], result.still_open), (t["n_check"], result.to_check))
        cells = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in numbers)
        if result.new:                     # 1.2: said apart from the fixed ones, in words
            cells_note = f'<p class="help" id="new-problems">{html.escape(t["n_new"].format(n=result.new))}</p>'
        else:
            cells_note = ""
        problem = (f'<div class="alert" role="alert" id="ai-problem">{html.escape(self._ai_problem_text(job, "after"))}</div>'
                   if job.ai_problem else "")
        return f'{badge}<dl class="numbers">{cells}</dl>{cells_note}{problem}'

    @staticmethod
    def _ai_problem_text(job: Job, when: str) -> str:
        """1.1.8: why the online AI could not write the descriptions, and what to do, in the app's language."""
        from pdfaccessguru.LLM.fallback import problem_message

        if job.ai_problem is None:
            return ""
        return problem_message(job.ai_problem, job.ai_problem_when or "during", job.language)

    def _next_steps(self, job: Job, result: Result) -> str:
        """The review (the main next step, where texts can be corrected) and the reading order (view only) look and
        read clearly different (1.1.7: the reading order was opened by mistake). A second click on a link that is
        still opening is not sent again."""
        t = TEXT[job.language]
        number = job.results.index(result) + 1
        base = f"/{self.token}/job/{job.job_id}"
        # 1.1.9: both look the same (the review no longer looks already chosen); a pencil and an eye tell them apart
        return f"""<ul class="links">
  <li><a class="main" href="{base}/check/{number}">{ICONS['edit']}<span class="text">{t['check_link']}<span class="note">{t['check_note']}</span></span></a></li>
  <li><a href="{base}/preview/{number}">{ICONS['view']}<span class="text">{t['preview_link']}<span class="note">{t['preview_note']}</span></span></a></li>
</ul>"""

    @staticmethod
    def _open_once(t: dict) -> str:
        return """<script>
(function () {
  var opening = %s;
  function reset() {                                    /* back to this page, or it did not open: the links work again */
    document.querySelectorAll(".links a[aria-disabled]").forEach(function (link) { link.removeAttribute("aria-disabled"); });
    document.querySelectorAll(".links .opening").forEach(function (note) { note.remove(); });
  }
  document.querySelectorAll(".links a:not([download])").forEach(function (link) {
    link.addEventListener("click", function (event) {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;  /* new tab */
      if (link.getAttribute("aria-disabled") === "true") { event.preventDefault(); return; }
      link.setAttribute("aria-disabled", "true");
      var note = document.createElement("span"); note.className = "note opening"; note.textContent = opening;
      link.appendChild(note);
      setTimeout(reset, 15000);
    });
  });
  window.addEventListener("pageshow", reset);
})();
</script>""" % json.dumps(t["opening"])

    def _downloads(self, job: Job, result: Result) -> str:
        t = TEXT[job.language]
        files = f"/{self.token}/job/{job.job_id}/file/"
        pdf = result.files["pdf"]
        size_bytes = job.files[pdf].stat().st_size
        size = f"{size_bytes / 1e6:.1f} MB" if size_bytes >= 1e6 else f"{max(1, round(size_bytes / 1e3))} KB"
        name = pdf.split("/", 1)[1]
        # 1.1.9: a download symbol on each, so it is clear that a click saves a file
        return f"""<ul class="links">
  <li><a href="{files}{quote(pdf)}" download>{ICONS['download']}<span class="text">{t['download_pdf_short']}<span class="note">{html.escape(name)}, {size}</span></span></a></li>
  <li><a href="{files}{quote(result.files['report_pdf'])}" download>{ICONS['download']}<span class="text">{t['download_report_pdf']}<span class="note">{t['report_pdf_note']}</span></span></a></li>
  <li><a href="{files}{quote(result.files['report_md'])}" download>{ICONS['download']}<span class="text">{t['download_report_md']}<span class="note">{t['report_md_note']}</span></span></a></li>
</ul>"""


    # --- checking the texts and the screen reader preview (Phase 7b) -----------------------------

    def _fixed(self, job: Job, result: Result) -> Path:
        return job.files[result.files["pdf"]]

    # The review page (1.1.7): prepared in the background with a progress page, saved in the background.

    def _start_review(self, job: Job, number: int, fields: dict[str, str] | None = None) -> None:
        """
        Prepare the review page in the background, unless it is ready for this version of the file or is being
        prepared (a second click joins it). With fields: save them first (a second "Save" while saving is ignored;
        the first one goes on and its result is shown).
        """
        from pdfaccessguru.webapp.review import version

        result = job.results[number - 1]
        state = result.review
        with state.guard:
            if fields is None:
                if state.running:
                    return
                current = state.data
                if current is not None and current.version == version(self._fixed(job, result)):
                    return
            elif state.running == "save" or fields == state.saved:
                return                                     # a second click on "Save": the first save goes on
            if fields is not None:
                state.saved = dict(fields)
            state.running, state.done, state.total, state.error = ("save" if fields is not None else "build"), 0, 0, ""
            state.idle.clear()
            state.worker = threading.Thread(target=self._review_work, args=(job, number, result, fields), daemon=True)
            state.worker.start()

    def _review_work(self, job: Job, number: int, result: Result, fields: dict[str, str] | None) -> None:
        from pdfaccessguru.webapp.review import prepare, version

        state, me = result.review, threading.current_thread()

        def progress(done: int, total: int) -> None:
            if state.worker is me and state.running:      # an older build that still runs does not show its numbers
                state.done, state.total = done, total

        try:
            with state.work:                               # a save waits for a build that already runs
                if fields is not None:
                    self._save_review(job, number, result, fields)
                    if state.worker is me:
                        state.running = "build"
                fixed = self._fixed(job, result)
                current = state.data
                if current is None or current.version != version(fixed):
                    data = prepare(fixed, result.source, progress, previous=current)
                    if current is not None:
                        current.close()
                    state.data = data
        except Exception as error:                         # shown on the review page in plain words
            state.error = str(error) or error.__class__.__name__
        finally:
            with state.guard:
                if state.worker is me:
                    state.running = ""
                    state.idle.set()

    def _save_review(self, job: Job, number: int, result: Result, fields: dict[str, str]) -> None:
        """Write the changes into the PDF and the report; the message is shown on the next review page."""
        from pdfaccessguru.webapp.review import GROUPS, EditError, apply, collect, version

        t, state = TEXT[job.language], result.review
        fixed = self._fixed(job, result)
        current = version(fixed)
        if fields.get("version") != current:
            state.message, state.alert = t["changed_meanwhile"], True
            return
        data = state.data
        entries = data.entries if data is not None and data.version == current else collect(fixed, result.source)
        before = {entry.key: entry for entry in entries}
        changes = {key: value for key, value in fields.items()
                   if key not in ("version", "accept") and not key.startswith(("show-", "describe-", "reviewed-"))}
        # 1.2: only the texts the user changed. An empty description the user did not touch stopped the whole save
        # ("A text cannot be empty", user feedback), although only the links had been checked.
        changes = {key: value for key, value in changes.items()
                   if key not in before or " ".join(value.split()) != " ".join(before[key].text.split())}
        # 1.1.9: one save button; a group counts as reviewed when its "I have checked …" box is ticked
        accepted = [key[len("reviewed-"):] for key, value in fields.items() if key.startswith("reviewed-") and value]
        if fields.get("accept"):
            accepted.append(fields["accept"])
        show = {key[len("show-"):]: fields.get("describe-" + key[len("show-"):], "")
                for key, value in fields.items() if key.startswith("show-") and value}
        try:
            apply(fixed, changes, show)
        except EditError as error:
            reason = {"empty": "empty_text", "language": "bad_language", "empty_picture": "empty_picture"}.get(
                str(error), "cannot_show")
            state.message, state.alert = t[reason], True
            state.failed_form, state.failed_field = dict(fields), getattr(error, "key", "")
            return
        # 1.2: also the title and language ("document") and the other things to check ("other-<group>")
        result.checked.update(group for group in accepted if group in GROUPS or group.startswith("other-"))
        result.preview = ""
        if result.report is not None and _remember_review(result.report, before, changes, show, accepted):
            self._write_report(job, number, result)
        if "PDFAccessGuru.zip" in job.files:
            self._zip_all(job)
        state.message, state.alert = t["saved"], False

    def review_page(self, job: Job, number: int) -> bytes:
        """The review page if it is ready (small files: at once), else the page that shows how far it is."""
        result = job.results[number - 1]
        state = result.review
        self._start_review(job, number)
        state.idle.wait(self.review_wait)
        if state.running:
            return self._review_progress_page(job, number)
        if state.error or state.data is None:
            t = TEXT[job.language]
            back = f"/{self.token}/job/{job.job_id}"
            body = (f"<h1>{html.escape(t['check_title'].format(name=result.name))}</h1>"
                    f'<div class="alert" role="alert">{html.escape(t["review_failed"].format(error=state.error or "?"))}</div>'
                    f'<p><a href="{back}/check/{number}">{t["try_again"]}</a></p><p><a href="{back}">{t["back"]}</a></p>')
            return page(job.language, t["check_title"].format(name=result.name), body, token=self.token)
        return self.check_page(job, number)

    def save_review(self, job: Job, number: int, fields: dict[str, str]) -> None:
        self._start_review(job, number, fields)

    def review_status(self, job: Job, number: int) -> dict:
        """How far the review page is (asked by the progress page every second)."""
        state = job.results[number - 1].review
        t = TEXT[job.language]
        if state.running == "save":
            return {"state": "running", "percent": 0, "text": t["review_saving"]}
        if state.running:
            percent = int(100 * state.done / state.total) if state.total else 0
            text = (t["review_step"].format(done=state.done, total=state.total, percent=percent) if state.total
                    else t["review_starting"])
            return {"state": "running", "percent": percent, "text": text}
        return {"state": "error" if state.error else "ready", "percent": 100, "text": t["review_ready"]}

    def _review_progress_page(self, job: Job, number: int) -> bytes:
        """
        Shown while the review page is prepared or saved: the percentage above a bar and the step in words. Every
        second the page asks how far it is; when it is ready, the review page opens in its place. Screen readers
        hear the step in words every 10 seconds (not every second) and when it is ready. Without JavaScript, a link
        shows the page again.
        """
        t = TEXT[job.language]
        result = job.results[number - 1]
        status = self.review_status(job, number)
        url = f"/{self.token}/job/{job.job_id}/check/{number}"
        title = t["check_title"].format(name=result.name)
        percent = status["percent"]
        body = f"""
<h1>{html.escape(title)}</h1>
<p class="lead">{t['review_preparing_intro']}</p>
<section class="card">
<div class="progress-head"><label for="bar">{t['progress_label']}</label><span id="percent" aria-hidden="true">{percent}%</span></div>
<progress id="bar" max="100" value="{percent}">{percent}%</progress>
<p class="status" id="review-text" aria-hidden="true">{html.escape(status['text'])}</p>
<div class="visually-hidden" role="status" aria-live="polite" id="review-said">{html.escape(status['text'])}</div>
<noscript><p><a href="{url}">{t['progress_label']}: {percent}%</a></p></noscript>
</section>
<p><a href="/{self.token}/job/{job.job_id}">{t['back']}</a></p>
"""
        data = json.dumps({"status": url + "/status", "url": url})
        script = """<script>
(function () {
  var d = %s, $ = function (id) { return document.getElementById(id); }, said = Date.now();
  function poll() {
    fetch(d.status, {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (s) {
      $("bar").value = s.percent; $("percent").textContent = s.percent + "%%";
      $("review-text").textContent = s.text;
      if (s.state !== "running") {
        $("review-said").textContent = s.text;
        setTimeout(function () { window.location.replace(d.url); }, 400);
        return;
      }
      if (Date.now() - said >= 10000) { $("review-said").textContent = s.text; said = Date.now(); }
      setTimeout(poll, 1000);
    }).catch(function () { setTimeout(poll, 3000); });
  }
  setTimeout(poll, 1000);
})();
</script>""" % data
        return page(job.language, title, body, script, token=self.token)

    def check_page(self, job: Job, number: int) -> bytes:
        """The review page, from the prepared data (review_page makes sure it is ready). Shows a message once."""
        from pdfaccessguru.webapp.review import GROUPS

        t = TEXT[job.language]
        result = job.results[number - 1]
        state = result.review
        data = state.data
        entries = data.entries
        back = f"/{self.token}/job/{job.job_id}"
        # 1.2: a refused save shows the form as it was sent (nothing typed is lost), the message next to the field
        # it is about, and the page moves to that field; shown once, like the message
        form, failed = state.failed_form, state.failed_field
        state.failed_form, state.failed_field = None, ""
        value = (lambda key, text: form.get(key, text)) if form is not None else (lambda key, text: text)
        parts = [f"<h1>{html.escape(t['check_title'].format(name=result.name))}</h1>",
                 f"<p class=\"lead\">{t['check_intro']}</p>"]
        said = state.message
        if state.message:
            role = "alert" if state.alert else "status"
            go = f' <a href="#{html.escape(failed)}">{t["go_to_field"]}</a>' if failed else ""
            parts.append(f'<div class="{"alert" if state.alert else "status"}" role="{role}">{html.escape(state.message)}{go}</div>')
            state.message, state.alert = "", False
        parts.append(f'<form method="post" action="{back}/check/{number}" id="review-form">'
                     f'<input type="hidden" name="version" value="{data.version}">')

        def error_for(key: str) -> tuple[str, str]:
            """The message next to a field the save was refused for, and the field's extra attributes."""
            if key != failed:
                return "", ""
            return (f'<p class="alert field-error" id="error-{html.escape(key)}">{html.escape(said)}</p>',
                    ' aria-invalid="true"')

        def ticked(group: str) -> str:
            if form is not None:
                return " checked" if form.get("reviewed-" + group) else ""
            return " checked" if group in result.checked else ""            # never ticked before the user does

        for group in GROUPS:
            items = [entry for entry in entries if entry.group == group]
            if not items:
                continue
            done = f" – {t['checked']}" if group in result.checked else ""
            parts.append(f'<fieldset class="card"><legend><h2>{t["group_" + group].format(n=len(items))}{done}</h2></legend>')
            for entry in items:
                label = t["label_" + entry.key] if entry.key in ("title", "lang") else \
                    t["label_" + group].format(page=entry.page or "?")
                help_id = f"help-{entry.key}"
                error, invalid = error_for(entry.key)
                error_id = f" error-{entry.key}" if error else ""
                parts.append('<div class="entry">')
                if group == "document":
                    help_text = entry.context or (t["lang_help"] if entry.key == "lang" else "")
                    ids = (help_id if help_text else "") + error_id
                    described = f' aria-describedby="{ids.strip()}"' if ids.strip() else ""
                    parts.append(f'<label for="{entry.key}">{html.escape(label)}</label>')
                    if help_text:
                        parts.append(f'<p class="help" id="{help_id}">{html.escape(help_text)}</p>')
                    parts.append(error)
                    parts.append(f'<input type="text" id="{entry.key}" name="{entry.key}" '
                                 f'value="{html.escape(value(entry.key, entry.text))}"{described}{invalid}>')
                else:
                    # 1.1.9: the text from the document (caption, nearby text, link text) in its own framed box,
                    # apart from the description, so it is not mistaken for the description or for the tool's words
                    parts.append(f'<h3 class="entry-head" id="head-{entry.key}">{html.escape(label)}</h3>')
                    if entry.has_picture:
                        parts.append(f'<img src="{back}/picture/{number}/{entry.key}.png" alt="" loading="lazy">')
                    ids = (help_id if entry.sources else "") + error_id
                    described = f' aria-describedby="{ids.strip()}"' if ids.strip() else ""
                    if entry.sources:
                        parts.append(self._from_document(t, group, entry.sources, help_id))
                    parts.append(f'<label for="{entry.key}" id="label-{entry.key}">{t["describe_" + group]}</label>')
                    parts.append(error)
                    parts.append(f'<textarea id="{entry.key}" name="{entry.key}" rows="2" '
                                 f'aria-labelledby="head-{entry.key} label-{entry.key}"{described}{invalid}>'
                                 f'{html.escape(value(entry.key, entry.text))}</textarea>')
                parts.append("</div>")
            # 1.2: the title and language have a box too: without it, they stayed "to review" after every box was ticked
            parts.append(f'<div class="choice"><input type="checkbox" id="reviewed-{group}" name="reviewed-{group}" '
                         f'value="1"{ticked(group)}><label for="reviewed-{group}">{t["reviewed_" + group]}</label></div>')
            parts.append("</fieldset>")
        parts.append(self._other_checks(job, result, ticked))
        parts.append(self._hidden_section(job, number, data, form, failed))
        if len(entries) <= 2:
            parts.append(f"<p>{t['nothing_written']}</p>")
        parts.append(f'<div class="actions"><button type="submit" class="big">{t["save"]}</button>'
                     f'<p class="help" id="saving" role="status"></p></div></form>')
        parts.append(f'<p><a href="{back}">{t["back"]}</a></p>')
        script = """<script>
(function () {
  /* Saving prepares the page again, which takes a while for long files: a second click does not send it twice. */
  var form = document.getElementById("review-form"), sent = false, saying = %s, failed = %s;
  form.addEventListener("submit", function (event) {
    if (sent) { event.preventDefault(); return; }
    sent = true;
    form.querySelectorAll("button[type=submit]").forEach(function (button) { button.setAttribute("aria-disabled", "true"); });
    document.getElementById("saving").textContent = saying;
  });
  window.addEventListener("pageshow", function () {
    sent = false;
    form.querySelectorAll("button[type=submit]").forEach(function (button) { button.removeAttribute("aria-disabled"); });
    document.getElementById("saving").textContent = "";
  });
  /* 1.2: a refused save: go to the field it is about (screen readers hear the message with the field) */
  var field = failed && document.getElementById(failed);
  if (field) {
    field.scrollIntoView({block: "center"});
    field.focus();
  }
})();
</script>""" % (json.dumps(t["review_saving"]), json.dumps(failed))
        return page(job.language, t["check_title"].format(name=result.name), "\n".join(parts), script, token=self.token)

    def _other_checks(self, job: Job, result: Result, ticked) -> str:
        """
        1.2: the other things the report asks to check that have no text on this page (e.g. the reading order of
        tags the tool added). Each has its box, so every "text to review" on the result page can be ticked off.
        """
        from pdfaccessguru.reporting.review_list import APP_GROUPS, build_review_groups, group_texts, tag_note_text

        if result.report is None:
            return ""
        t = TEXT[job.language]
        groups = [group for group in build_review_groups(result.report)
                  if group.items and group.key not in APP_GROUPS.values()]
        if not groups:
            return ""
        base = f"/{self.token}/job/{job.job_id}"
        number = job.results.index(result) + 1
        parts = [f'<fieldset class="card"><legend><h2>{t["group_other"]}</h2></legend>']
        for group in groups:
            title, why, how = group_texts(group, job.language)
            key = "other-" + group.key
            parts.append(f'<div class="entry"><h3 class="entry-head">{html.escape(title)}</h3>')
            parts.append(f'<p>{html.escape(why)}</p><p class="help" id="how-{key}">{html.escape(how)}</p>')
            values = [tag_note_text(item.value, job.language) for item in group.items[:5]]
            if group.key != "tags":
                parts.append("<ul>" + "".join(f"<li>{html.escape(text)}</li>" for text in values) + "</ul>")
            else:
                parts.append(f'<p><a href="{base}/preview/{number}">{t["preview_link"]}</a></p>')
            parts.append(f'<div class="choice"><input type="checkbox" id="reviewed-{key}" name="reviewed-{key}" value="1"'
                         f' aria-describedby="how-{key}"{ticked(key)}><label for="reviewed-{key}">{t["reviewed_other"]}'
                         f'</label></div></div>')
        parts.append("</fieldset>")
        return "\n".join(parts)

    @staticmethod
    def _from_document(t: dict, group: str, sources: list, box_id: str) -> str:
        """The framed box with what the document itself says next to a picture, formula, link or field (1.1.9)."""
        rows = []
        for kind, text in sources:
            name = t.get(f"from_{kind}_{group}") or t[f"from_{kind}"]
            if kind == "goes_to":
                shown = t["from_here"] if text == "a place in this document" else html.escape(text)
                rows.append(f'<p><span class="from-doc-kind">{html.escape(name)}:</span> {shown}</p>')
            else:
                rows.append(f'<p><span class="from-doc-kind">{html.escape(name)}:</span> <q>{html.escape(text)}</q></p>')
        return (f'<div class="from-doc" id="{box_id}"><p class="from-doc-head">{html.escape(t["from_doc"])}</p>'
                + "".join(rows) + "</div>")

    def _hidden_section(self, job: Job, number: int, data, form: dict | None = None, failed: str = "") -> str:
        """What the tool hid as decoration: pictures can be shown again with a description; hidden
        text (page headers, footers, numbers) is listed so it can be checked. form, failed (1.2): a refused save."""
        t = TEXT[job.language]
        pictures, lines = data.hidden, data.lines
        back = f"/{self.token}/job/{job.job_id}"
        parts = [f'<fieldset class="card"><legend><h2>{t["hidden_title"]}</h2></legend>',
                 f'<p class="help">{t["hidden_intro"]}</p>']
        if not pictures and not lines:
            parts.append(f"<p>{t['hidden_none']}</p>")
        for picture in pictures:
            pages = ", ".join(str(n) for n in picture.pages[:12]) + (" …" if len(picture.pages) > 12 else "")
            parts.append('<div class="entry">')
            shown = " checked" if form and form.get("show-" + picture.key) else ""
            parts.append(f'<div class="choice"><input type="checkbox" id="show-{picture.key}" name="show-{picture.key}" '
                         f'aria-describedby="where-{picture.key}"{shown}><label for="show-{picture.key}">'
                         f'{t["hidden_show"]}</label></div>')
            parts.append(f'<p class="help" id="where-{picture.key}">{html.escape(t["hidden_where"].format(pages=pages))}</p>')
            parts.append(f'<img src="{back}/picture/{number}/{picture.key}.png" alt="" loading="lazy">')
            parts.append(f'<label for="describe-{picture.key}">{t["hidden_describe"]}</label>')
            field = "describe-" + picture.key
            error = (f'<p class="alert field-error" id="error-{field}">{t["empty_picture"]}</p>' if field == failed else "")
            extra = f' aria-describedby="error-{field}" aria-invalid="true"' if error else ""
            typed = html.escape((form or {}).get(field, ""))
            parts.append(error)
            parts.append(f'<textarea id="{field}" name="{field}" rows="2"{extra}>{typed}</textarea>')
            parts.append("</div>")
        if lines:
            parts.append(f"<h3>{t['hidden_text']}</h3><ul>")
            for text, count in lines:
                parts.append(f"<li>“{html.escape(text)}” – {html.escape(t['hidden_pages'].format(n=count))}</li>")
            parts.append("</ul>")
        parts.append("</fieldset>")
        return "\n".join(parts)

    def picture_png(self, job: Job, number: int, key: str) -> bytes | None:
        """A picture on the review page: from the prepared copy if it has it (fast), else read from the file."""
        from pdfaccessguru.webapp.review import hidden_picture_png, picture

        result = job.results[number - 1]
        data = result.review.data
        if data is not None:                       # the version the page on the screen was made from
            found = data.hidden_picture(key) if key.startswith("img-") else data.picture(key)
            if found:
                return found
        fixed = self._fixed(job, result)
        return hidden_picture_png(fixed, key) if key.startswith("img-") else picture(fixed, key)

    def preview_page(self, job: Job, number: int) -> bytes:
        from pdfaccessguru.webapp.preview import preview_html

        t = TEXT[job.language]
        result = job.results[number - 1]
        if not result.preview:
            result.preview = preview_html(self._fixed(job, result), job.language)
        review = f'<a href="/{self.token}/job/{job.job_id}/check/{number}">{html.escape(t["check_link"])}</a>'
        to_review = html.escape(t["preview_to_review"]).replace("{link}", review)
        body = (f"<h1>{html.escape(t['preview_title'].format(name=result.name))}</h1><p class=\"lead\">{t['preview_intro']}</p>"
                f"<p>{to_review}</p>"
                f"<section class=\"card\">{result.preview}</section>"
                f"<p><a href=\"/{self.token}/job/{job.job_id}\">{t['back']}</a></p>")
        return page(job.language, t["preview_title"].format(name=result.name), body, token=self.token)


def _shown_path(path: Path) -> str:
    """A path as shown on a page: the home folder as ~ on Mac and Linux (shorter, and the user name
    does not end up in screenshots people share)."""
    home = str(Path.home())
    text = str(path)
    if os.name != "nt" and text.startswith(home + os.sep):
        return "~" + text[len(home):]
    return text


def tour_seen() -> bool:
    """True once the guided tour was shown (kept in the app's settings file, not in the browser:
    the app opens at a new address every time, so the browser would forget it)."""
    from pdfaccessguru.updates import settings_file

    try:
        return bool(json.loads(settings_file().read_text(encoding="utf-8")).get("tour_seen"))
    except (OSError, ValueError):
        return False


def remembered(name: str) -> str:
    """A choice kept in the app's settings file (e.g. the model), or "" if there is none."""
    from pdfaccessguru.updates import settings_file

    try:
        value = json.loads(settings_file().read_text(encoding="utf-8")).get(name, "")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if isinstance(value, str) else ""


def remember(name: str, value: str) -> None:
    from pdfaccessguru.updates import settings_file

    path = settings_file()
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    settings[name] = value
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=1), encoding="utf-8")
    except OSError:                                     # then the automatic choice applies next time
        pass


def mark_tour_seen() -> None:
    from pdfaccessguru.updates import settings_file

    path = settings_file()
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    settings["tour_seen"] = True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=1), encoding="utf-8")
    except OSError:                                     # then it shows again next time; nothing breaks
        pass


def _remember_review(report: dict, before: dict, changes: dict[str, str], show: dict[str, str],
                     accept: str | list[str]) -> bool:
    """
    Add what the user changed or reviewed on the review page to report["user_review"], so the
    report can say it (Phase 12c). `before` are the review page's entries before saving. A text
    changed twice keeps the tool's text as "old"; changed back to the tool's text, it is dropped.
    Returns True if anything was added.
    """
    from pdfaccessguru.reporting.review_list import APP_GROUPS

    review = report.setdefault("user_review", {"changes": [], "reviewed": [], "shown": 0})
    added = False
    for key, text in changes.items():
        entry = before.get(key)
        new = " ".join(text.split())
        if entry is None or new == " ".join(entry.text.split()):
            continue
        group = APP_GROUPS[entry.key] if entry.key in ("title", "lang") else APP_GROUPS.get(entry.group, "other")
        earlier = next((change for change in review["changes"]
                        if change["group"] == group and change["new"] == " ".join(entry.text.split())), None)
        if earlier is None:
            review["changes"].append({"group": group, "page": entry.page, "old": entry.text, "new": new})
        elif new == " ".join(earlier["old"].split()):
            review["changes"].remove(earlier)
        else:
            earlier["new"] = new
        added = True
    shown = sum(1 for description in show.values() if description.strip())
    if shown:
        review["shown"] += shown
        added = True
    for group in [accept] if isinstance(accept, str) else accept:     # 1.1.9: several groups in one save
        # 1.2: "document" is the title and the language; "other-<group>" a group of the report's review list that
        # has no texts on the review page (e.g. the reading order of tags the tool added)
        names = (["title", "language"] if group == "document" else [group[len("other-"):]] if group.startswith("other-")
                 else [APP_GROUPS[group]] if group in APP_GROUPS else [])
        for name in names:
            if name not in review["reviewed"]:
                review["reviewed"].append(name)
                added = True
    return added


def _handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:            # no request logging in the terminal
            pass

        def _send(self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8",
                  extra: dict[str, str] | None = None) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; "
                                                            "script-src 'unsafe-inline'; img-src 'self'")
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass          # the browser gave up on this request (e.g. a second click); nothing to show in the terminal

        def _redirect(self, location: str) -> None:
            self._send(303, b"", extra={"Location": location})

        def _route(self) -> list[str] | None:
            app.last_use = time.time()
            parts = urlparse(self.path).path.strip("/").split("/")
            if not parts or not secrets.compare_digest(parts[0], app.token):
                self._send(403, b"Forbidden", "text/plain")
                return None
            return parts[1:]

        def _language(self) -> str:
            query = parse_qs(urlparse(self.path).query)
            if "lang" in query:
                return "de" if query["lang"][0] == "de" else "en"
            accepted = self.headers.get("Accept-Language", "")
            return "de" if accepted.lower().startswith("de") else "en"

        def do_GET(self) -> None:
            parts = self._route()
            if parts is None:
                return
            if parts in ([], [""]):
                query = parse_qs(urlparse(self.path).query)
                chosen = (query.get("ai") or [""])[0]
                self._send(200, app.form(self._language(), ai_choice=chosen, updated=(query.get("updated") or [""])[0]))
                return
            if parts == ["alive"]:                       # a second start asks whether this app runs
                self._send(204, b"")
                return
            if parts == ["version"]:                     # the update page asks which version answers
                from pdfaccessguru import __version__
                self._send(200, json.dumps({"version": __version__}).encode(), "application/json")
                return
            if parts == ["key-check"]:                   # 1.1.8: the start page asks before a run with the online AI
                from pdfaccessguru.LLM.client import online_key_service
                language = self._language()
                message = app.check_saved_key(language) if online_key_service() else TEXT[language]["key_needed"]
                self._send(200, json.dumps({"ok": not message, "message": message}).encode(), "application/json")
                return
            if parts == ["tools"]:                       # the start page asks whether the helper download finished
                state = app.tools_state
                ready = state != "running" and not app.tools_missing() and app.running_job() is None
                data = {"state": state, "text": app.tools_text if state == "running" else "", "ready": ready}
                self._send(200, json.dumps(data).encode(), "application/json")
                return
            if len(parts) == 2 and parts[0] == "static":
                kinds = {".woff2": "font/woff2", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8",
                         ".png": "image/png"}
                path = STATIC / parts[1]
                if parts[1] in STATIC_FILES and path.suffix in kinds:
                    self._send(200, path.read_bytes(), kinds[path.suffix])
                    return
            if len(parts) >= 2 and parts[0] == "job" and parts[1] in app.jobs:
                job = app.jobs[parts[1]]
                if len(parts) == 2:
                    self._send(200, app.job_page(job))
                    return
                number = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
                ready = job.state == "done" and 1 <= number <= len(job.results) and job.results[number - 1].state == "done"
                if len(parts) == 4 and parts[2] == "check" and ready:
                    self._send(200, app.review_page(job, number))
                    return
                if len(parts) == 5 and parts[2] == "check" and parts[4] == "status" and ready:
                    self._send(200, json.dumps(app.review_status(job, number)).encode(), "application/json")
                    return
                if len(parts) == 4 and parts[2] == "preview" and ready:
                    self._send(200, app.preview_page(job, number))
                    return
                if len(parts) == 5 and parts[2] == "picture" and ready and parts[4].endswith(".png"):
                    data = app.picture_png(job, number, parts[4][:-4])
                    if data:
                        self._send(200, data, "image/png")
                        return
                if parts[2:] == ["status"]:
                    data = {"state": job.state, "text": job.text, "fraction": job.fraction,
                            "warning": app._ai_problem_text(job, "during") if job.ai_problem else ""}
                    self._send(200, json.dumps(data).encode(), "application/json")
                    return
                if len(parts) >= 4 and parts[2] == "file":
                    relative = "/".join(parts[3:])
                    from urllib.parse import unquote
                    path = job.files.get(unquote(relative))
                    if path is not None and path.is_file():
                        kind = {"pdf": "application/pdf", "md": "text/markdown; charset=utf-8", "png": "image/png",
                                "zip": "application/zip"}.get(path.suffix.lstrip("."), "application/octet-stream")
                        disposition = {} if kind == "image/png" else {
                            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.name)}"}
                        self._send(200, path.read_bytes(), kind, disposition)
                        return
            self._send(404, b"Not found", "text/plain")

        def do_POST(self) -> None:
            parts = self._route()
            if parts is None:
                return
            if parts == ["quit"]:
                self._send(200, page("en", "PDFAccessGuru", f"<h1>PDFAccessGuru</h1><p>{TEXT['en']['quit_done']}</p>"
                                     f"<p lang=\"de\">{TEXT['de']['quit_done']}</p>", token=app.token))
                threading.Thread(target=app.server.shutdown, daemon=True).start()
                return
            if len(parts) == 3 and parts[0] == "job" and parts[2] == "cancel" and parts[1] in app.jobs:
                app.jobs[parts[1]].cancel.set()
                self._redirect(f"/{app.token}/job/{parts[1]}")
                return
            if parts == ["start"]:
                self._start()
                return
            if parts in (["key"], ["key-remove"]):
                from pdfaccessguru.utils.environment_variables import remove_api_keys, save_api_key

                language = "de" if parse_qs(urlparse(self.path).query).get("lang") == ["de"] else "en"
                script = "application/json" in self.headers.get("Accept", "")     # the page's script: no reload
                if parts == ["key"]:
                    from pdfaccessguru.LLM import client
                    from pdfaccessguru.LLM.fallback import problem_message
                    from pdfaccessguru.utils.environment_variables import looks_like_api_key

                    length = min(int(self.headers.get("Content-Length", 0)), 4096)
                    fields = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
                    key = (fields.get("api_key") or [""])[0].strip()
                    # 1.1.8: the service is asked (free) whether it accepts the key; a key it rejects is not saved
                    check = client.check_key(client.provider_for_key(key), key) if looks_like_api_key(key) else None
                    error = TEXT[language]["key_invalid"] if check is None else \
                        problem_message(check, "before", language) if check.state == "key_rejected" else ""
                    warning = problem_message(check, "before", language) if check is not None and not check.ok \
                        and not error else ""
                    if not error:
                        try:
                            save_api_key(key)
                        except (ValueError, OSError):
                            error = TEXT[language]["key_invalid"]
                    if error:
                        if script:
                            self._send(400, json.dumps({"ok": False, "message": error}).encode(), "application/json")
                        else:
                            self._send(400, app.form(language, error, ai_choice="cloud"))
                        return
                    if script:
                        self._send(200, app.key_answer(language, saved=True, warning=warning), "application/json")
                    elif warning:
                        self._send(200, app.form(language, warning, ai_choice="cloud"))
                    else:
                        self._redirect(f"/{app.token}/?lang={language}&ai=cloud#tour-2")
                    return
                remove_api_keys()
                if script:
                    self._send(200, app.key_answer(language, saved=False), "application/json")
                else:
                    self._redirect(f"/{app.token}/?lang={language}#tour-2")
                return
            if (len(parts) == 4 and parts[0] == "job" and parts[1] in app.jobs and parts[2] == "check"
                    and parts[3].isdigit()):
                job = app.jobs[parts[1]]
                number = int(parts[3])
                if job.state == "done" and 1 <= number <= len(job.results) and job.results[number - 1].state == "done":
                    length = int(self.headers.get("Content-Length", 0))
                    fields = {key: values[0] for key, values in
                              parse_qs(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True).items()}
                    app.save_review(job, number, fields)            # in the background; the page shows how far it is
                    self._redirect(f"/{app.token}/job/{job.job_id}/check/{number}")
                    return
            if parts == ["tour-seen"]:
                mark_tour_seen()
                self._send(204, b"")
                return
            if parts == ["install"]:
                app.install_tools()
                self._redirect(f"/{app.token}/?lang={self._language()}")
                return
            if parts == ["update"]:
                language = self._language()
                from pdfaccessguru.updates import start_update_after_exit
                expected = app.update.latest if app.update else ""
                if app.running_job() is None and start_update_after_exit(
                        reopen_app=True, expected=expected or None, reopen_at=(app.server.server_address[1], app.token)):
                    self._send(200, app.updating_page(language, expected))
                    threading.Thread(target=app.server.shutdown, daemon=True).start()
                else:
                    from pdfaccessguru.updates import install_line
                    self._send(200, app.form(language, TEXT[language]["update_manual"].format(line=install_line())))
                return
            self._send(404, b"Not found", "text/plain")

        def _start(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_UPLOAD:
                self._send(413, b"File too large", "text/plain")
                return
            raw = self.rfile.read(length)
            message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
                b"Content-Type: " + self.headers.get("Content-Type", "").encode() + b"\r\n\r\n" + raw)
            options: dict[str, str] = {}
            uploads: list[tuple[str, bytes]] = []
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if name == "file":
                    data = part.get_payload(decode=True) or b""
                    if data:
                        uploads.append((part.get_filename() or "", data))
                elif name:
                    options[name] = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
            language = "de" if options.get("language_ui") == "de" else "en"
            if not uploads:
                self._send(400, app.form(language, TEXT[language]["no_file"]))
                return
            if options.get("ai") == "cloud":
                from pdfaccessguru.LLM.client import online_key_service
                if not online_key_service():
                    self._send(400, app.form(language, TEXT[language]["key_needed"], ai_choice="cloud"))
                    return
                problem = app.check_saved_key(language)          # 1.1.8: a rejected or used-up key, before the run
                if problem:
                    self._send(400, app.form(language, problem, ai_choice="cloud"))
                    return
            not_pdf = [Path(name).name for name, data in uploads if not data.startswith(b"%PDF")]
            if not_pdf:
                self._send(400, app.form(language, TEXT[language]["not_pdf"].format(names=", ".join(not_pdf))))
                return
            with app.lock:
                if app.running_job() is not None:
                    self._send(409, app.form(language, TEXT[language]["busy"]))
                    return
                job = app.start_job(uploads, options)
            self._redirect(f"/{app.token}/job/{job.job_id}")

    return Handler


def _running_app_file() -> Path:
    """Where a running app leaves its address, so a second start can open it instead (user only)."""
    from platformdirs import user_cache_dir

    return Path(user_cache_dir("pdfaccessguru")) / "running-app.json"


def open_running_app(open_browser: bool = True) -> bool:
    """
    If the app is already running, open it in the browser (a new tab) and return True. Clicking
    the app icon again then always shows the app, instead of starting a second one.
    """
    import urllib.request

    try:
        url = json.loads(_running_app_file().read_text(encoding="utf-8"))["url"]
        with urllib.request.urlopen(url + "alive", timeout=2) as reply:
            if reply.status != 204:
                return False
    except Exception:                      # no file, an old file, or the app has stopped
        return False
    if open_browser:
        webbrowser.open(url)
    return True


def _reopen_request() -> tuple[int, str] | None:
    """After "Update now": the address (port, key) of the page that waits for the new version, or None."""
    value = os.environ.pop("PDFACCESSGURU_REOPEN", "")
    port, _, key = value.partition(":")
    if port.isdigit() and 1024 <= int(port) <= 65535 and re.fullmatch(r"[A-Za-z0-9_-]{16,64}", key):
        return int(port), key
    return None


def serve(open_browser: bool = True, port: int = 0) -> None:
    """Start the app and (by default) open it in the browser. Returns when the app is closed."""
    from pdfaccessguru.pipeline.reporting.console import set_console_output

    set_console_output(False)
    app = App()
    reopen = _reopen_request()
    try:
        if reopen is None:
            raise OSError
        app.server = ThreadingHTTPServer(("127.0.0.1", reopen[0]), _handler(app))
        app.token = reopen[1]               # the waiting page shows this version in the same tab; no new tab
        open_browser = False
    except OSError:
        app.server = ThreadingHTTPServer(("127.0.0.1", port), _handler(app))
    url = f"http://127.0.0.1:{app.server.server_address[1]}/{app.token}/"
    running = _running_app_file()
    try:
        running.parent.mkdir(parents=True, exist_ok=True)
        running.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
        running.chmod(0o600)
    except OSError:
        running = None
    print(f"PDFAccessGuru is open in your browser. If not, open this address: {url}", flush=True)
    print("To close the app, use the button 'Close the app' on the page, or press Ctrl+C here.", flush=True)

    def stop_when_idle() -> None:
        while True:
            time.sleep(60)
            if time.time() - app.last_use > IDLE_SHUTDOWN and app.running_job() is None:
                app.server.shutdown()
                return

    threading.Thread(target=stop_when_idle, daemon=True).start()
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        app.server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.server.server_close()
        shutil.rmtree(app.work, ignore_errors=True)
        try:
            if running is not None and json.loads(running.read_text(encoding="utf-8")).get("pid") == os.getpid():
                running.unlink()
        except (OSError, ValueError):
            pass
