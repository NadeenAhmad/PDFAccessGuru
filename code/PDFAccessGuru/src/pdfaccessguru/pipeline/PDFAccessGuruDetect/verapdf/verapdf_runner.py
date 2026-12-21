from collections import Counter
from pathlib import Path
import shutil
import subprocess
from threading import Event
import xml.etree.ElementTree as ET

from pdfaccessguru.exceptions.verapdf_exceptions.verapdf_not_installed_exception import VeraPdfNotInstalledException
from pdfaccessguru.exceptions.verapdf_exceptions.verapdf_produced_no_output_exception import VeraPDFProducedNoOutputException
from pdfaccessguru.model.verapdf_violation import VeraPdfViolation
from pdfaccessguru.exceptions.verapdf_exceptions.verapdf_parse_error_exception import VeraPdfParseErrorException
from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.oscli.platform_prompt import PlatformPrompt
from pdfaccessguru.utils import verify_pdf_path
from pdfaccessguru.external_tools import find_verapdf, verapdf_environment


VERAPDF_FLAVOUR = "ua1"
# 1.2: veraPDF lists at most about 10,000 failed checks in its report; after that it only counts them (and
# lists the first one of each further rule). A file with more problems then looked as if it had about 10,000,
# and a fix that removed many listed problems let others take their place in the list ("untagged content
# doubled", user feedback). The real number of each rule is in the report's summary (failedChecks).
_LISTED_AT_MOST = 9000              # what a second check may list, safely below veraPDF's limit


class VeraPdfFindings(list):
    """
    1.2: the failed checks veraPDF listed, and how many there really are of each rule (failed_by_rule). The two
    differ only for files with more problems than veraPDF lists.
    """

    def __init__(self, findings=(), failed_by_rule: dict[str, int] | None = None) -> None:
        super().__init__(findings)
        self.failed_by_rule = dict(failed_by_rule or {})

    @property
    def cut_short(self) -> bool:
        return sum(rule_counts(self).values()) > len(self)


def rule_counts(findings) -> Counter:
    """
    1.2: how many problems of each rule a check found: the listed ones, or veraPDF's own count of the rule if it
    listed fewer (see VeraPdfFindings).
    """
    counts = Counter(finding.rule_id for finding in findings)
    for rule_id, failed in (getattr(findings, "failed_by_rule", None) or {}).items():
        if failed > counts[rule_id]:
            counts[rule_id] = failed
    return counts


def total_count(findings) -> int:
    """1.2: the number of problems a check found (all of them, also those veraPDF did not list)."""
    return sum(rule_counts(findings).values())


def run_verapdf(
    pdf_path: str, cancel_event: Event | None = None
) -> list[VeraPdfViolation]:
    """
    Runs veraPDF on the given PDF file and returns all detected PDF/UA violations.

    This is the public entry point for veraPDF validation. It executes the
    veraPDF command-line tool with the configured PDF/UA flavour, reads the
    generated XML report, and converts all failed checks into VeraPdfViolation
    objects.

    Arguments:
        pdf_path: Path to the PDF file that should be validated.

    Returns:
        A list of VeraPdfViolation objects. The list is empty if veraPDF
        does not report any failed checks.

    Raises:
        VeraPdfNotInstalledException: If the veraPDF CLI is not installed
            or not available on the system PATH.
        VeraPdfWrongVersionException: If the installed veraPDF CLI version 
            is not version veraPDF 1.31 or higher
        VeraPDFProducedNoOutputException: If veraPDF runs but does not
            produce an XML report.
        VeraPdfParseErrorException: If the veraPDF XML report cannot be
            parsed into a valid XML tree.    
        TypeError: If the given pdf_path is not a string.
        InvalidPdfPathException: If the given pdf_path is invalid.
    """
    verify_pdf_path(pdf_path)

    flavour = flavour_for(pdf_path)
    xml_text: str = _run_verapdf(pdf_path, flavour, cancel_event)
    verapdf_violations: list[VeraPdfViolation] = parse_report(xml_text)
    if getattr(verapdf_violations, "cut_short", False):
        # 1.2: veraPDF stopped listing: check again with a limit per rule, so that every rule with fewer
        # problems than the limit is listed in full (e.g. all pictures without a description), and keep for
        # each rule the longer of the two lists.
        limit = per_rule_limit(verapdf_violations.failed_by_rule)
        if limit:
            second = parse_report(_run_verapdf(pdf_path, flavour, cancel_event, per_rule=limit))
            verapdf_violations = merge_findings(verapdf_violations, second)
    if flavour == "ua2":                       # 1.2.4: PDF/UA-2 rules under the numbers of the fixes
        from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.pdfua2_rules import translate
        verapdf_violations = translate(verapdf_violations)
    return verapdf_violations


def per_rule_limit(failed_by_rule: dict[str, int], listed_at_most: int = _LISTED_AT_MOST) -> int:
    """1.2: the largest number of problems per rule for which all rules together stay below listed_at_most."""
    counts = [count for count in failed_by_rule.values() if count > 0]
    if not counts:
        return 0
    low, high = 1, max(counts)
    if sum(min(high, count) for count in counts) <= listed_at_most:
        return high
    while low < high:
        middle = (low + high + 1) // 2
        if sum(min(middle, count) for count in counts) <= listed_at_most:
            low = middle
        else:
            high = middle - 1
    return low


def merge_findings(first, second) -> "VeraPdfFindings":
    """1.2: two checks of the same file: for each rule the longer list, with veraPDF's count of each rule."""
    by_rule: dict[str, list] = {}
    for findings in (first, second):
        grouped: dict[str, list] = {}
        for finding in findings:
            grouped.setdefault(finding.rule_id, []).append(finding)
        for rule_id, listed in grouped.items():
            if len(listed) > len(by_rule.get(rule_id, [])):
                by_rule[rule_id] = listed
    failed = dict(getattr(first, "failed_by_rule", {}) or {})
    for rule_id, count in (getattr(second, "failed_by_rule", {}) or {}).items():
        failed[rule_id] = max(failed.get(rule_id, 0), count)
    return VeraPdfFindings([finding for listed in by_rule.values() for finding in listed], failed)
    

def flavour_for(pdf_path: str) -> str:
    """
    PDF/UA-1 applies to PDF 1.x files. A PDF 2.0 file is checked against PDF/UA-2 instead
    (rule 6.1-1 used to "fix" such files by relabelling them as PDF 1.7).
    """
    try:
        with open(pdf_path, "rb") as file:
            header = file.read(16)
    except OSError:
        return VERAPDF_FLAVOUR
    return "ua2" if header.startswith(b"%PDF-2.") else VERAPDF_FLAVOUR


def _run_verapdf(
    pdf_path: str, flavour: str = "ua1", cancel_event: Event | None = None, per_rule: int = -1
) -> str:
    """Run the verapdf CLI and return the raw XML report as a string. per_rule (1.2): how many failed checks of
    each rule veraPDF lists (-1: all, up to veraPDF's own limit for the whole report)."""
    verapdf = find_verapdf()
    if verapdf is None:
        raise VeraPdfNotInstalledException()

    absolut_path = Path.absolute(Path(pdf_path))
    command = [str(verapdf), "--flavour", flavour, "--format", "xml", "--maxfailuresdisplayed", str(per_rule), str(absolut_path)]
    platform_prompt = PlatformPrompt()
    output = platform_prompt.execute(command, cancel_event=cancel_event, env=verapdf_environment())
    
    if not output:
        raise VeraPDFProducedNoOutputException()
    return output



def parse_report(xml_text: str) -> list[VeraPdfViolation]:
    """Extract every failed check from a veraPDF XML report."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise VeraPdfParseErrorException(error) from error

    violations = VeraPdfFindings()

    # Structure: report/jobs/job/validationReport/details/rule/check
    for rule in root.iter("rule"):
        if rule.attrib.get("status") != "failed":
            continue
        clause = rule.attrib.get("clause", "")
        test_no = rule.attrib.get("testNumber", "")
        try:                                       # 1.2: veraPDF's own count, also of checks it did not list
            failed = int(rule.attrib.get("failedChecks", "0"))
        except ValueError:
            failed = 0
        rule_id = f"{clause}-{test_no}"
        violations.failed_by_rule[rule_id] = violations.failed_by_rule.get(rule_id, 0) + failed
        description = (rule.findtext("description") or "").strip()

        for check in rule.findall("check"):
            if check.attrib.get("status") != "failed":
                continue
            context = (check.findtext("context") or "").strip()
            message = (check.findtext("errorMessage")
                       or check.findtext("message")
                       or "").strip()
            violations.append(VeraPdfViolation(
                rule_id=rule_id,
                clause=clause,
                test_number=test_no,
                description=description,
                context=context,
                message=message,
            ))
    return violations