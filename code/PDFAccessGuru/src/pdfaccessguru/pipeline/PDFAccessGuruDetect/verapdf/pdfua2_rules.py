"""
1.2.4: PDF 2.0 files are checked against PDF/UA-2, whose rules have other numbers than the PDF/UA-1 rules the
fixes are made for. A PDF/UA-2 rule that asks for the same thing as a PDF/UA-1 rule, on the same kind of object
(veraPDF 1.30 profiles PDFUA-2-ISO32005.xml and PDFUA-1.xml), is given the PDF/UA-1 number, so its fix runs (an
untagged PDF 2.0 file is tagged, links get their tags, fonts are repaired, ...). Every other PDF/UA-2 rule keeps
its number with "UA2:" in front: it is reported, and no fix for another rule of the same number runs on it.
"""

from __future__ import annotations

# PDF/UA-2 rule -> PDF/UA-1 rule (same requirement, same veraPDF object)
UA2_TO_UA1 = {
    "5-1": "5-1", "5-2": "5-2", "5-3": "5-3", "5-4": "5-4", "5-5": "5-5",   # PDF/UA identification in the
    #   metadata: all five are fixed by writing it anew (part 2 and rev 2024 for a PDF 2.0 file)
    "6.2-1": "6.2-1",               # MarkInfo with Marked true
    "8.2.1-1": "7.1-11",            # a structure tree (StructTreeRoot)
    "8.2.1-2": "7.1-12",            # a structure element has its parent (P)
    "8.2.2-1": "7.1-3",             # content is tagged or an artifact
    "8.2.4-2": "7.1-6",             # no circular role mapping
    "8.2.5.20-1": "7.18.5-1",       # a link is inside a Link tag
    "8.2.5.28.2-1": "7.3-1",        # a figure has alternative text
    "8.4.4-2": "7.2-29",            # a Lang value is a language identifier
    "8.4.5.3.1-1": "7.21.3.1-1",    # fonts: CIDSystemInfo
    "8.4.5.3.2-1": "7.21.3.2-1",    # fonts: CIDToGIDMap
    "8.4.5.5.1-1": "7.21.4.1-1",    # fonts: embedded
    "8.4.5.6-1": "7.21.5-1",        # fonts: glyph widths
    "8.4.5.7-1": "7.21.6-1",        # fonts: TrueType cmap (non-symbolic)
    "8.4.5.7-2": "7.21.6-2",        # fonts: TrueType encoding
    "8.4.5.7-4": "7.21.6-4",        # fonts: TrueType cmap (symbolic)
    "8.4.5.8-1": "7.21.7-1",        # fonts: map to Unicode
    "8.4.5.8-2": "7.21.7-2",        # fonts: valid Unicode values
    "8.4.5.9-1": "7.21.8-1",        # fonts: no .notdef glyph
    "8.7-2": "7.10-2",              # optional content: no AS key
    "8.9.2.4.14-1": "7.18.8-1",     # a printer's mark is an artifact
    "8.9.2.4.15-1": "7.18.2-1",     # no TrapNet annotations
    "8.9.3.3-1": "7.18.3-1",        # pages with annotations have Tabs
    "8.10.1-1": "7.18.4-1",         # a widget is inside a Form tag
    "8.10.1-3": "7.15-1",           # no XFA forms
    "8.11.1-1": "7.1-9",            # dc:title in the metadata
    "8.11.1-2": "7.1-8",            # a metadata stream
    "8.11.2-1": "7.1-10",           # DisplayDocTitle
}

PREFIX = "UA2:"


def ua1_rule(rule_id: str) -> str:
    """The rule number the fixes know a PDF/UA-2 rule by."""
    return UA2_TO_UA1.get(rule_id, PREFIX + rule_id)


def translate(findings):
    """The findings of a PDF/UA-2 check with the rule numbers of the fixes (the list, changed in place)."""
    for finding in findings:
        finding.rule_id = ua1_rule(finding.rule_id)
    failed = getattr(findings, "failed_by_rule", None)
    if isinstance(failed, dict):
        renamed: dict[str, int] = {}
        for rule_id, count in failed.items():
            key = ua1_rule(rule_id)
            renamed[key] = renamed.get(key, 0) + count
        findings.failed_by_rule = renamed
    return findings
