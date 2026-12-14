"""Texts of the pages (window, dashboard, overview): a hover text is a hint of one line, an explanation is behind a ?
(or in the manual), and questions and messages are shown in the page, never in the browser's alert/confirm/prompt."""

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "fast_hippos" / "templates"
LONGEST = 120  # characters: about one line of a hover text
# title="…", title: "…", .title = "…" (also with ' and `); ${…} counts as one short word
TITLE = re.compile(r"""(?:\btitle\s*=\s*|\btitle\s*:\s*|\.title\s*=\s*)(["'`])((?:\\.|(?!\1).)*)\1""", re.DOTALL)


def _pages():
    return [p for p in TEMPLATES.rglob("*") if p.suffix in (".html", ".js")]


def long_titles(limit: int = LONGEST) -> list[str]:
    out = []
    for p in _pages():
        text = p.read_text(encoding="utf-8")
        for m in TITLE.finditer(text):
            plain = re.sub(r"\$\{[^}]*\}", "x", m.group(2))
            if len(plain) > limit and "\n" not in plain:
                line = text.count("\n", 0, m.start()) + 1
                out.append(f"{p.relative_to(TEMPLATES)}:{line} ({len(plain)}): {plain[:80]}…")
    return out


def test_hover_texts_are_one_line():
    assert long_titles() == []


def test_no_browser_boxes():
    found = [f"{p.relative_to(TEMPLATES)}: {m.group(0)}" for p in _pages()
             for m in re.finditer(r"(?<![\w.$])(?:window\.)?(?:alert|confirm|prompt)\(", p.read_text(encoding="utf-8"))]
    assert found == []
