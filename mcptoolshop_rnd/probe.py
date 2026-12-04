"""Probe a tool or model before trialling it: licence, latest release, gating, telemetry hits, library hits.

`rnd probe <url> [...]` takes GitHub repositories, Hugging Face models, PyPI projects and npm packages.
Every fact comes from the source's own API, not from a summary of a web page:

- GitHub (through `gh api`, so it uses the caller's login): the licence's SPDX id, whether the repository is
  archived, the last push, the latest release and its date, and a code search for "telemetry" (a count and
  the first paths). A hit is a lead to read, never proof; zero hits is not proof of no telemetry either.
- Hugging Face: the licence tag and the card's licence name and link, whether the model is gated, the last
  change.
- PyPI and npm: the licence (expression, field or classifier), the latest version and when it was published.
- The library: an exact-word search for the name, so the probe says when rnd already holds it.

A source that can't be reached is reported as unknown with the reason, never guessed.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request

UA = "mcptoolshop-rnd-probe"
TIMEOUT = 20
MAX_HTTP_BYTES = 16 * 1024 * 1024
_SEG = r"(?!\.\.?(?:$|[/#?]))[\w.-]+"
GITHUB_RE = re.compile(rf"^https?://github\.com/({_SEG})/((?!\.\.?(?:\.git)?(?:$|[/#?]))[\w.-]+?)(?:\.git)?/?(?:[#?].*)?$")
HF_RE = re.compile(rf"^https?://huggingface\.co/((?!datasets/|spaces/){_SEG}/{_SEG})/?(?:[#?].*)?$")
PYPI_RE = re.compile(rf"^https?://pypi\.org/project/({_SEG})/?(?:[#?].*)?$")
NPM_RE = re.compile(rf"^https?://(?:www\.)?npmjs\.com/package/((?:@{_SEG}/)?{_SEG})/?(?:[#?].*)?$")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


class ProbeError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def _is_global_ip(ip) -> bool:
    if getattr(ip, "ipv4_mapped", None) is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_global
        and ip not in _CGNAT
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def validate_url(url: str, *, allow_http: bool = False, resolve_dns: bool = False) -> urllib.parse.SplitResult:
    """Validate URL scheme, host safety, and optional DNS resolution against SSRF targets."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL must be a non-empty string")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise ValueError("URL contains control characters")
    parts = urllib.parse.urlsplit(url.strip())
    scheme = parts.scheme.lower()
    allowed = ("https", "http") if allow_http else ("https",)
    if scheme not in allowed:
        raise ValueError(f"unsupported URL scheme {scheme!r}")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL credentials are not allowed")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise ValueError("URL has no hostname")
    _ = parts.port  # validate port range
    if host in ("localhost", "localhost.localdomain") or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError(f"forbidden host {host!r}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not _is_global_ip(ip):
            raise ValueError(f"non-global IP host {host!r} is forbidden")
    else:
        try:
            packed = socket.inet_aton(host)
        except OSError:
            packed = None
        if packed is not None and not _is_global_ip(ipaddress.ip_address(packed)):
            raise ValueError(f"non-global IP host {host!r} is forbidden")
    if resolve_dns:
        port = parts.port or (443 if scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        if not infos:
            raise OSError(f"could not resolve host {host!r}")
        for _fam, _typ, _proto, _canon, sockaddr in infos:
            addr = sockaddr[0].split("%", 1)[0]
            resolved_ip = ipaddress.ip_address(addr)
            if not _is_global_ip(resolved_ip):
                raise ValueError(f"host {host!r} resolved to non-global IP {addr}")
    return parts


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, *, allow_http: bool = False):
        self.allow_http = allow_http

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_url(target, allow_http=self.allow_http, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_safe_bytes(url: str, *, headers: dict[str, str], max_bytes: int = MAX_HTTP_BYTES,
                     allow_http: bool = False) -> bytes:
    validate_url(url, allow_http=allow_http, resolve_dns=True)
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_http=allow_http))
    with opener.open(req, timeout=TIMEOUT) as resp:
        validate_url(resp.geturl(), allow_http=allow_http, resolve_dns=False)
        raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"response from {url} exceeded {max_bytes} bytes")
    return raw


def kind_of(url: str) -> tuple[str, str]:
    """(kind, name) for a supported URL."""
    for kind, pattern in (("github", GITHUB_RE), ("huggingface", HF_RE), ("pypi", PYPI_RE), ("npm", NPM_RE)):
        m = pattern.match(url.strip())
        if m:
            name = "/".join(m.groups()) if kind == "github" else m.group(1)
            parts = name.split("/")
            if any(p in ("", ".", "..") or (p.startswith("@") and p[1:] in ("", ".", "..")) for p in parts):
                break
            return kind, name
    raise ProbeError("PROBE_UNSUPPORTED_URL", f"{url} is not a GitHub repository, Hugging Face model, PyPI project "
                     "or npm package URL", "e.g. https://github.com/NVIDIA/NeMo-Relay or https://pypi.org/project/x")


def http_json(url: str) -> dict:
    try:
        raw = fetch_safe_bytes(url, headers={"User-Agent": UA, "Accept": "application/json"},
                               max_bytes=MAX_HTTP_BYTES, allow_http=False)
    except ValueError as exc:
        raise ProbeError("PROBE_UNSUPPORTED_URL", str(exc)) from exc
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ProbeError("PROBE_BAD_PAYLOAD", f"expected JSON object from {url}")
    return data


def gh_json(path: str, *fields: str) -> dict:
    """`gh api` GET. Fields become `-f k=v` query parameters."""
    if not isinstance(path, str) or not path or path.startswith("-") or "\x00" in path or any(c.isspace() for c in path):
        raise ProbeError("PROBE_INVALID_ARG", f"invalid GitHub API path {path!r}")
    args = ["gh", "api", "-X", "GET", path]
    for f in fields:
        if not isinstance(f, str) or f.startswith("-") or "\x00" in f:
            raise ProbeError("PROBE_INVALID_ARG", f"invalid GitHub API field {f!r}")
        args += ["-f", f]
    # gh writes UTF-8; without an explicit encoding Windows decodes it as cp1252 and fails on real payloads.
    try:
        got = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
    except FileNotFoundError as exc:
        raise ProbeError("PROBE_GH_FAILED", "the GitHub CLI 'gh' is not on PATH",
                         "install and log in to the GitHub CLI (gh auth login)") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProbeError("PROBE_GH_FAILED", f"gh api {path} timed out after {TIMEOUT}s") from exc
    if got.returncode != 0:
        said = (got.stderr or got.stdout or "").strip()
        raise ProbeError("PROBE_GH_FAILED", said.splitlines()[-1] if said else f"gh api {path} failed",
                         "install and log in to the GitHub CLI (gh auth login)")
    return json.loads(got.stdout or "null") or {}


def _safe(fn, *args):
    """(value, None) or (None, reason); a missing source is unknown, never guessed."""
    try:
        return fn(*args), None
    except ProbeError as exc:
        return None, str(exc)
    except (urllib.error.URLError, TimeoutError, OSError, subprocess.TimeoutExpired,
            json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def from_github(repo: dict, release: dict | None, code: dict | None) -> dict:
    lic = repo.get("license") or {}
    out = {
        "licence": lic.get("spdx_id") if lic.get("spdx_id") not in (None, "NOASSERTION") else (lic.get("name") or None),
        "archived": bool(repo.get("archived")),
        "updated": repo.get("pushed_at"),
        "latest": None,
        "released": None,
    }
    if release:
        out["latest"], out["released"] = release.get("tag_name"), release.get("published_at")
    if code is not None:
        out["telemetry_hits"] = code.get("total_count")
        out["telemetry_paths"] = [i.get("path") for i in (code.get("items") or [])][:5]
    return out


def from_huggingface(model: dict) -> dict:
    card = model.get("cardData") or {}
    tag = next((t.split(":", 1)[1] for t in model.get("tags") or [] if t.startswith("license:")), None)
    name = card.get("license_name") if (card.get("license") or tag) == "other" else None
    return {
        "licence": name or card.get("license") or tag,
        "licence_link": card.get("license_link"),
        "gated": model.get("gated") not in (False, None),
        "updated": model.get("lastModified"),
    }


def from_pypi(doc: dict) -> dict:
    info = doc.get("info") or {}
    version = info.get("version")
    classifier = next((c.split("::")[-1].strip() for c in info.get("classifiers") or [] if c.startswith("License ::")), None)
    files = (doc.get("releases") or {}).get(version) or []
    return {
        "licence": info.get("license_expression") or (info.get("license") or None) or classifier,
        "latest": version,
        "released": files[0].get("upload_time_iso_8601") if files else None,
    }


def from_npm(doc: dict) -> dict:
    latest = (doc.get("dist-tags") or {}).get("latest")
    lic = doc.get("license")
    return {
        "licence": lic.get("type") if isinstance(lic, dict) else lic,
        "latest": latest,
        "released": (doc.get("time") or {}).get(latest),
    }


def probe(url: str, *, github=None, fetch=None, library=None) -> dict:
    """One URL's facts. `github`, `fetch` and `library` are seams; left out, the live ones are used."""
    github = github or gh_json
    fetch = fetch or http_json
    kind, name = kind_of(url)
    report = {"url": url, "kind": kind, "name": name, "unknown": {}}
    if kind == "github":
        repo, why = _safe(github, f"repos/{name}")
        if repo is None:
            report["unknown"]["repository"] = why
        else:
            release, why_r = _safe(github, f"repos/{name}/releases/latest")
            if release is None:
                report["unknown"]["release"] = why_r
            code, why_c = _safe(github, "search/code", f"q=telemetry repo:{name}", "per_page=5")
            if code is None:
                report["unknown"]["telemetry"] = why_c
            report.update(from_github(repo, release, code))
    elif kind == "huggingface":
        model, why = _safe(fetch, f"https://huggingface.co/api/models/{name}")
        if model is None:
            report["unknown"]["model"] = why
        else:
            report.update(from_huggingface(model))
    elif kind == "pypi":
        doc, why = _safe(fetch, f"https://pypi.org/pypi/{name}/json")
        if doc is None:
            report["unknown"]["project"] = why
        else:
            report.update(from_pypi(doc))
    else:
        doc, why = _safe(fetch, f"https://registry.npmjs.org/{name.replace('/', '%2F')}")
        if doc is None:
            report["unknown"]["package"] = why
        else:
            report.update(from_npm(doc))
    if library is not None:
        short = name.split("/")[-1]
        report["library_hits"] = library(short)
    return report
