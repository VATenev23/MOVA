"""Make a print-ready copy of documentation.md in the regulation's format.

Appendix 1 of the 2026 regulation: A4, Times New Roman 12, line spacing 1.5,
at most 5 A4 sheets ("до пет листа А4"); we keep it to 5 pages so it fits either
reading. Margins aren't set by the regulation; we use 2 cm.

    pip install markdown
    python docs/competition/print_documentation.py ~/Desktop/MOVA-documentation.pdf

A .pdf output is rendered with a headless Chrome, Edge or Brave (or the browser
in $CHROME) and the page count is printed. Any other name writes HTML for you to
print to PDF yourself (A4, no headers and footers).

Write the output outside the repo. The authors' middle names, phones, emails
and classes, and the supervisor's title and contacts, are blank lines: fill them
in by hand on the printed copy, never in Git.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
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


BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome",
    "chromium",
]
MAX_PAGES = 5


def find_browser() -> str:
    for candidate in [os.environ.get("CHROME", "")] + BROWSERS:
        if candidate and (Path(candidate).is_file() or shutil.which(candidate)):
            return candidate
    raise SystemExit("no Chrome, Edge or Brave found: set CHROME, or write .html and print it yourself")


def write_pdf(html: str, out: Path) -> int:
    """Render with a headless browser and return the page count."""
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "documentation.html"
        page.write_text(html, encoding="utf-8")
        subprocess.run(
            [find_browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
             f"--print-to-pdf={out}", page.as_uri()],
            check=True, capture_output=True,
        )
    # one "/Type /Page" object per page ("/Type /Pages" is the page tree)
    return len(re.findall(rb"/Type\s*/Page(?!s)", out.read_bytes()))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    out = Path(sys.argv[1]).expanduser().resolve()
    html = to_html((HERE / "documentation.md").read_text(encoding="utf-8"))
    if out.suffix.lower() == ".pdf":
        pages = write_pdf(html, out)
        print(f"wrote {out}: {pages} A4 pages (limit {MAX_PAGES})")
        if pages > MAX_PAGES:
            raise SystemExit("too long: cut words, not numbers")
    else:
        out.write_text(html, encoding="utf-8")
        print(f"wrote {out}: open it in a browser and print to PDF (A4, no headers and footers)")
