"""Render a PNG beside each chart SVG, for the newsletter's RSS feed.

The feed points at a PNG copy of each chart, which every feed reader shows; the web pages keep the SVG. Each PNG is
1200 px wide. Rendering uses headless Edge or Chrome, so the text is drawn the way a browser draws it.

charts/png-manifest.json records the SVG's sha256 and the PNG's size; scripts/verify-site.mjs fails the build when an
SVG has changed since its PNG was made. Re-run this after adding or editing a chart:

    python scripts/render_chart_pngs.py            # from site/; renders only what is missing or stale
    python scripts/render_chart_pngs.py --all      # re-render everything
"""

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

CHARTS = Path(__file__).resolve().parent.parent / "public" / "charts"
MANIFEST = CHARTS / "png-manifest.json"
WIDTH = 1200
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def find_browser() -> str | None:
    env = os.environ.get("CHART_BROWSER", "").strip()
    if env:
        if Path(env).is_file():
            return env
        found = shutil.which(env)
        if found:
            return found
    for candidate in BROWSERS:
        if Path(candidate).is_file():
            return candidate
    for cmd in ("msedge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def svg_sha256(path: Path) -> str:
    # CRLF read as LF: an SVG saved on Windows hashes the same as CI's LF checkout (.gitattributes keeps text LF).
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def svg_size(path: Path) -> tuple[float, float]:
    head = re.search(r"<svg\b[^>]*>", path.read_text(encoding="utf-8"))
    box = head and re.search(
        r"""\bviewBox\s*=\s*(?P<q>["'])\s*[-\d.]+[\s,]+[-\d.]+[\s,]+(?P<w>[\d.]+)[\s,]+(?P<h>[\d.]+)\s*(?P=q)""",
        head.group(0),
    )
    if not box:
        sys.exit(f"render_chart_pngs: {path.name} has no viewBox")
    try:
        w, h = float(box.group("w")), float(box.group("h"))
    except ValueError:
        sys.exit(f"render_chart_pngs: {path.name} has invalid viewBox dimensions")
    if w <= 0 or h <= 0:
        sys.exit(f"render_chart_pngs: {path.name} has non-positive viewBox size ({w}x{h})")
    return w, h


def _format_output(stdout: str | bytes | None, stderr: str | bytes | None) -> str:
    for stream in (stderr, stdout):
        if isinstance(stream, bytes):
            text = stream.decode("utf-8", errors="replace").strip()
        elif isinstance(stream, str):
            text = stream.strip()
        else:
            text = ""
        if text:
            return text
    return ""


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        sys.exit(f"render_chart_pngs: {path.name} is not a PNG")
    return struct.unpack(">II", data[16:24])


def render(browser: str, svg: Path, png: Path) -> tuple[int, int]:
    w, h = svg_size(svg)
    scale = WIDTH / w
    css_h = round(h)
    src = html.escape(svg.as_uri(), quote=True)
    # A wrapper page pins the SVG to its viewBox width, so SVGs with and without width/height render the same.
    page = (
        "<!doctype html><meta charset='utf-8'><style>html,body{margin:0;background:#fff}"
        f'img{{display:block;width:{w}px;height:{h}px}}</style><img src="{src}">'
    )
    tmp_png = png.with_name(f".{png.stem}.tmp.png")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "chart.html"
            wrapper.write_text(page, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [
                        browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
                        f"--force-device-scale-factor={scale}", f"--window-size={round(w)},{css_h}",
                        f"--screenshot={tmp_png}", wrapper.as_uri(),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                )
            except subprocess.CalledProcessError as exc:
                detail = _format_output(exc.stdout, exc.stderr)
                msg = f"render_chart_pngs: browser exited {exc.returncode} rendering {svg.name}"
                if detail:
                    msg = f"{msg}: {detail}"
                sys.exit(msg)
            except subprocess.TimeoutExpired as exc:
                detail = _format_output(exc.stdout, exc.stderr)
                msg = f"render_chart_pngs: browser timed out after {exc.timeout}s rendering {svg.name}"
                if detail:
                    msg = f"{msg}: {detail}"
                sys.exit(msg)
            except OSError as exc:
                sys.exit(f"render_chart_pngs: failed to launch browser rendering {svg.name}: {exc}")
        if not tmp_png.is_file():
            detail = _format_output(proc.stdout, proc.stderr)
            msg = f"render_chart_pngs: browser produced no output for {svg.name}"
            if detail:
                msg = f"{msg}: {detail}"
            sys.exit(msg)
        pw, ph = png_size(tmp_png)
        if pw != WIDTH or ph > WIDTH:
            sys.exit(f"render_chart_pngs: {png.name} came out {pw}x{ph}, expected {WIDTH} wide and at most {WIDTH} tall")
        os.replace(tmp_png, png)
        return pw, ph
    finally:
        tmp_png.unlink(missing_ok=True)


def write_manifest(manifest: dict[str, object]) -> None:
    payload = json.dumps(dict(sorted(manifest.items())), indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=MANIFEST.parent, prefix=f".{MANIFEST.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        os.replace(tmp_path, MANIFEST)
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="re-render every chart, not only missing or stale ones")
    args = parser.parse_args()
    browser = find_browser()
    if not browser:
        sys.exit("render_chart_pngs: no Edge or Chrome found; set CHART_BROWSER to its path")
    if MANIFEST.exists():
        try:
            raw_manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            sys.exit(f"render_chart_pngs: invalid manifest {MANIFEST.name}: {exc}")
        if not isinstance(raw_manifest, dict):
            sys.exit(f"render_chart_pngs: invalid manifest {MANIFEST.name}: expected JSON object")
        manifest: dict[str, object] = raw_manifest
    else:
        manifest = {}
    svgs = sorted(CHARTS.glob("*.svg"))
    rendered = 0
    dirty = False
    try:
        for svg in svgs:
            png = svg.with_suffix(".png")
            digest = svg_sha256(svg)
            entry = manifest.get(svg.name)
            current = (
                isinstance(entry, dict)
                and png.exists()
                and entry.get("svg_sha256") == digest
                and entry.get("png_sha256") == sha256(png)
            )
            if not args.all and current:
                continue
            pw, ph = render(browser, svg, png)
            manifest[svg.name] = {"png": png.name, "png_sha256": sha256(png), "svg_sha256": digest, "width": pw, "height": ph}
            dirty = True
            rendered += 1
            print(f"rendered {png.name} {pw}x{ph}")
        for name in [n for n in manifest if not (CHARTS / n).exists()]:
            del manifest[name]
            dirty = True
    finally:
        if dirty:
            write_manifest(manifest)
    print(f"render_chart_pngs: {rendered} rendered, {len(svgs)} charts in the manifest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
