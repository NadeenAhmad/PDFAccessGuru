"""
Document titles that say nothing (1.2): a file name, an authoring-tool default ("Microsoft Word - ...",
"Untitled") or a stamp that a preprint server puts on its copy ("arXiv:2505.22983v1 [cs.HC] 29 May 2025").
Such a title is replaced by the real one; see meaning.fix_titles and the title fix (PDF/UA 7.1-9).
"""

from __future__ import annotations

import re

_JUNK_TITLE = re.compile(
    r"^(microsoft (word|powerpoint|excel)\s*-|untitled|unbenannt|document\d*$|dokument\d*$)"
    r"|\.(docx?|pptx?|xlsx?|odt|tex|pdf|indd)$"
    r"|^arxiv:\s*\d{4}\.\d{4,5}(v\d+)?\b"             # arXiv's stamp on its copy of a paper
    r"|^arxiv:\s*[a-z.-]+/\d{7}(v\d+)?\b",            # old arXiv identifiers (math/0601001)
    re.IGNORECASE,
)


def is_junk_title(title: object) -> bool:
    """True if the title is empty, a file name, an authoring-tool default or a preprint stamp."""
    text = " ".join(str(title or "").split())
    return not text or bool(_JUNK_TITLE.search(text))
