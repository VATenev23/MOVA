"""Make a print-ready HTML of documentation.md in the regulation's format.

Appendix 1 of the regulation: A4, Times New Roman 12, line spacing 1.5, at most
5 A4 pages. Open the output in a browser, print to PDF (A4, no headers and
footers) and check the page count before printing on paper.

    pip install markdown
    python docs/competition/print_documentation.py <out.html>

Write <out.html> outside the repo (e.g. your Desktop). Fill in the personal data
(ЕГН, address, phone) on the printed copy or in that local file, never in Git.
"""

import re
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
CSS = """
@page { size: A4; margin: 2cm }
body { font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.5 }
h1 { font-size: 16pt; margin: 0 }
h2 { font-size: 13pt; margin: .4em 0 .1em }
h3 { font-size: 12pt; margin: .4em 0 .1em }
p, ul, ol { margin: .15em 0 }
pre { font-size: 9pt; line-height: 1.2; margin: .2em 0 }
img { width: 55%; display: block; margin: .3em auto }
"""
LIST_ITEM = re.compile(r"\s*([-*]|\d+\.) ")


def to_html(md: str) -> str:
    # python-markdown needs a blank line before a list that follows a paragraph; GitHub doesn't.
    lines: list[str] = []
    for line in md.splitlines():
        starts_list = LIST_ITEM.match(line) and not line.startswith(" ")
        if starts_list and lines and lines[-1].strip() and not LIST_ITEM.match(lines[-1]):
            lines.append("")
        lines.append(line)
    body = markdown.markdown("\n".join(lines), extensions=["tables", "fenced_code", "sane_lists"])
    # the image path is relative to this folder, so the output works from anywhere
    body = body.replace('src="assets/', f'src="{(HERE / "assets").as_uri()}/')
    return f"<!doctype html><meta charset=utf-8><title>MOVA</title><style>{CSS}</style>{body}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    out = Path(sys.argv[1])
    out.write_text(to_html((HERE / "documentation.md").read_text(encoding="utf-8")), encoding="utf-8")
    print(f"wrote {out}: open it in a browser and print to PDF (A4, no headers and footers)")
