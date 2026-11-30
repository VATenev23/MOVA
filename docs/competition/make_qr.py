"""Make the leaflet's QR code (assets/qr.svg) for a link.

    python docs/competition/make_qr.py https://github.com/VATenev23/MOVA
    python docs/competition/make_qr.py https://mova-app.tech      # the online version -> assets/qr.svg
    python docs/competition/make_qr.py <OneDrive link> qr-docs.svg  # the documentation

Then re-render leaflet.pdf (print leaflet.html to PDF: A4, landscape, no
margins, background graphics on). Needs `pip install segno==1.6.6`.
Error correction "M" survives a smudge or a fold through the code.
"""

import sys
from pathlib import Path

import segno

HERE = Path(__file__).resolve().parent


def main() -> int:
    if len(sys.argv) not in (2, 3) or not sys.argv[1].startswith("https://"):
        print(__doc__)
        return 2
    url = sys.argv[1]
    qr = segno.make(url, error="m", micro=False)
    out = HERE / "assets" / (sys.argv[2] if len(sys.argv) == 3 else "qr.svg")
    # Dark modules on white with a quiet zone of 2: readable on the dark panel.
    qr.save(out, kind="svg", scale=10, border=2, dark="#17233a", light="#ffffff", xmldecl=False, svgns=True)
    print(f"{out.relative_to(HERE.parents[1])}: {url} (version {qr.version}, error {qr.error})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
