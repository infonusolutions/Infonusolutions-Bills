"""
PDF rendering for the mandatory GST Tax Invoice layout.

Primary engine : WeasyPrint (exact HTML/CSS -> PDF, as specified).
Fallback engine : headless Chrome / Microsoft Edge `--print-to-pdf`, used
automatically on machines where the GTK/Pango runtime required by WeasyPrint
is not installed. Both engines render the very same `invoice_pdf.html`, so the
output layout is identical.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings

CHROME_CANDIDATES = [
    os.environ.get("CHROME_PATH", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium-browser",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if candidate and Path(candidate).exists():
            return candidate
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def weasyprint_available() -> bool:
    try:
        import weasyprint  # noqa: F401

        return True
    except Exception:
        return False


def engine_name() -> str:
    return "WeasyPrint" if weasyprint_available() else "Headless Chrome"


def _absolute_file_url(path: Path) -> str:
    return path.resolve().as_uri()


def prepare_for_print(html: str) -> str:
    """
    Rewrite Django's `/static/...` and `/media/...` URLs to absolute file://
    URIs so the renderer can resolve the stylesheet, scripts and logo while
    loading the document from a temp file.
    """
    static_root = Path(settings.STATIC_ROOT if not settings.DEBUG else settings.STATICFILES_DIRS[0])
    media_root = Path(settings.MEDIA_ROOT)

    def repl(match: re.Match) -> str:
        kind, rest = match.group(1), match.group(2)
        base = static_root if kind == "static" else media_root
        target = base / rest.lstrip("/")
        if target.exists():
            return _absolute_file_url(target)
        return match.group(0)

    html = re.sub(r'(/static/|/media/)([^"\'\s\)]+)', repl, html)
    return html


def render_with_weasyprint(html: str, output_path: Path) -> bool:
    try:
        from weasyprint import HTML
    except Exception:
        return False
    try:
        HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf(str(output_path))
        return output_path.exists() and output_path.stat().st_size > 0
    except Exception:
        return False


def render_with_chrome(html: str, output_path: Path) -> bool:
    chrome = find_chrome()
    if not chrome:
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="infonus-pdf-") as tmp:
        html_path = Path(tmp) / "invoice.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            "--disable-extensions",
            "--hide-scrollbars",
            f"--print-to-pdf={output_path}",
            _absolute_file_url(html_path),
        ]
        try:
            subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=90,
                check=False,
            )
        except Exception:
            return False
    return output_path.exists() and output_path.stat().st_size > 0


def render_pdf(html: str, output_path: str | Path) -> Path:
    """Render an HTML string to `output_path`. Raises RuntimeError on failure."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    printable = prepare_for_print(html)

    if render_with_weasyprint(printable, output_path):
        return output_path
    if render_with_chrome(printable, output_path):
        return output_path
    raise RuntimeError(
        "PDF rendering failed: install the WeasyPrint GTK/Pango runtime "
        "(https://doc.courtbouillon.org/weasyprint/stable/first_steps.html) "
        "or install Google Chrome / Microsoft Edge."
    )
