"""One version, in three places, or the release is a lie about itself.

The paper, the package metadata and the citation file name the same thing, and the release tag is
named after it. They drifted: at 3.24 the package still said 2.2.0, ``gps.__version__`` said 2.6.0,
``CITATION.cff`` said 2.2.0, and the tags had stopped at 3.19.0 -- because nothing read any of them
against the others. A version that no check reads is a comment.

The convention this pins: the paper's version is the package's major.minor, the package version is
the tag without its ``v``, so one assertion covers the paper, the metadata and the tag.
"""

from __future__ import annotations

import re
from pathlib import Path

import gps

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "docs" / "src" / "Gated_Predicate_Spaces.tex"


def test_one_version_across_paper_package_and_citation():
    declared = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    cited = re.search(r"^version: (\S+)", (ROOT / "CITATION.cff").read_text(encoding="utf-8"), re.M)
    paper = re.search(r"pdfsubject=\{Version (\d+\.\d+)\}", PAPER.read_text(encoding="utf-8"))

    assert declared is not None, "pyproject.toml has no version"
    assert cited is not None, "CITATION.cff has no version"
    assert paper is not None, "the paper's pdfsubject carries no version"

    assert gps.__version__ == declared.group(1), "gps.__version__ disagrees with pyproject.toml"
    assert cited.group(1) == gps.__version__, "CITATION.cff disagrees with gps.__version__"
    assert gps.__version__.rsplit(".", 1)[0] == paper.group(1), (
        f"the paper says {paper.group(1)}, the package says {gps.__version__}"
    )

def test_the_document_title_matches_the_citation():
    """The PDF metadata is what a library shows. It omitted "in Bounded Systems" for six releases."""
    meta = re.search(r"pdftitle=\{([^}]*)\}", (ROOT / "docs" / "src" / "Gated_Predicate_Spaces.tex").read_text(encoding="utf-8"))
    cited = re.search(r'^title: "([^"]+)"', (ROOT / "CITATION.cff").read_text(encoding="utf-8"), re.M)
    assert meta is not None and cited is not None
    assert meta.group(1) == cited.group(1), f"metadata says {meta.group(1)!r}"
