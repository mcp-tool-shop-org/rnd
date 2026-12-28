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

import http.client
import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "mcptoolshop-rnd-probe"
TIMEOUT = 20
MAX_HTTP_BYTES = 16 * 1024 * 1024
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_PAGE_BYTES = 8 * 1024 * 1024
HTTP_CHUNK_BYTES = 64 * 1024
MAX_REDIRECTS = 5
_SEG = r"(?!\.\.?(?:$|[/#?]))[\w.-]+"
GITHUB_RE = re.compile(rf"^https?://github\.com/({_SEG})/((?!\.\.?(?:\.git)?(?:$|[/#?]))[\w.-]+?)(?:\.git)?/?(?:[#?].*)?$")
HF_RE = re.compile(rf"^https?://huggingface\.co/((?!datasets/|spaces/){_SEG}/{_SEG})/?(?:[#?].*)?$")
PYPI_RE = re.compile(rf"^https?://pypi\.org/project/({_SEG})/?(?:[#?].*)?$")
NPM_RE = re.compile(rf"^https?://(?:www\.)?npmjs\.com/package/((?:@{_SEG}/)?{_SEG})/?(?:[#?].*)?$")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


class ProbeError(Exception):
    """Structured error raised when probing an external repository or package."""

    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


class FetchResponseError(ValueError):
    """HTTP response limit, header, or redirect-count failure (distinct from URL validation)."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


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


def _validate_host(host: str) -> str:
    norm = (host or "").rstrip(".").lower()
    if not norm:
        raise ValueError("URL has no hostname")
    if norm in ("localhost", "localhost.localdomain") or norm.endswith((".localhost", ".local", ".internal")):
        raise ValueError(f"forbidden host {norm!r}")
    try:
        ip = ipaddress.ip_address(norm)
    except ValueError:
        ip = None
    if ip is not None:
        if not _is_global_ip(ip):
            raise ValueError(f"non-global IP host {norm!r} is forbidden")
    else:
        try:
            packed = socket.inet_aton(norm)
        except OSError:
            packed = None
        if packed is not None and not _is_global_ip(ipaddress.ip_address(packed)):
            raise ValueError(f"non-global IP host {norm!r} is forbidden")
    return norm


def _resolve_global_addrs(host: str, port: int) -> list:
    norm = _validate_host(host)
    infos = socket.getaddrinfo(norm, port, type=socket.SOCK_STREAM)
    if not infos:
        raise OSError(f"could not resolve host {norm!r}")
    for _fam, _typ, _proto, _canon, sockaddr in infos:
        addr = str(sockaddr[0]).split("%", 1)[0]
        resolved_ip = ipaddress.ip_address(addr)
        if not _is_global_ip(resolved_ip):
            raise ValueError(f"host {norm!r} resolved to non-global IP {addr}")
    return infos


def _connect_pinned(
    host: str,
    port: int,
    timeout,
    source_address=None,
    pinned_addrs: dict | None = None,
) -> tuple[socket.socket, str]:
    norm = _validate_host(host)
    key = (norm, int(port))
    infos = pinned_addrs.pop(key, None) if pinned_addrs is not None else None
    if infos is None:
        infos = _resolve_global_addrs(norm, int(port))
    last_err: OSError | None = None
    for af, socktype, proto, _canon, sockaddr in infos:
        addr = str(sockaddr[0]).split("%", 1)[0]
        resolved_ip = ipaddress.ip_address(addr)
        if not _is_global_ip(resolved_ip):
            raise ValueError(f"host {norm!r} resolved to non-global IP {addr}")
        sock = socket.socket(af, socktype, proto)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT and timeout is not None:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            try:
                peer = sock.getpeername()
            except OSError as exc:
                raise ValueError(f"could not verify peer IP for {norm!r}: {exc}") from exc
            if not isinstance(peer, tuple) or not peer:
                raise ValueError(f"could not verify peer IP for {norm!r}: invalid peer address")
            peer_addr = str(peer[0]).split("%", 1)[0]
            peer_ip = ipaddress.ip_address(peer_addr)
            if not _is_global_ip(peer_ip):
                raise ValueError(f"connected peer {peer_addr} for {norm!r} is not a global IP")
            return sock, peer_addr
        except ValueError:
            sock.close()
            raise
        except OSError as exc:
            sock.close()
            last_err = exc
    raise last_err or OSError(f"could not connect to {norm!r}:{port}")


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
    host = _validate_host(parts.hostname or "")
    _ = parts.port  # validate port range
    if resolve_dns:
        port = parts.port or (443 if scheme == "https" else 80)
        _resolve_global_addrs(host, port)
    return parts


class _SafeHTTPConnection(http.client.HTTPConnection):
    _pinned_addrs: dict | None = None
    _verified_peer_ip: str | None = None

    def connect(self):
        if self._tunnel_host:
            raise ValueError("HTTP proxy tunneling is not allowed")
        self.sock, self._verified_peer_ip = _connect_pinned(
            self.host, self.port, self.timeout, self.source_address, self._pinned_addrs
        )

    def getresponse(self):
        resp = super().getresponse()
        resp._verified_peer_ip = self._verified_peer_ip
        return resp


class _SafeHTTPSConnection(http.client.HTTPSConnection):
    _pinned_addrs: dict | None = None
    _verified_peer_ip: str | None = None

    def connect(self):
        if self._tunnel_host:
            raise ValueError("HTTPS proxy tunneling is not allowed")
        raw_sock, self._verified_peer_ip = _connect_pinned(
            self.host, self.port, self.timeout, self.source_address, self._pinned_addrs
        )
        try:
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=self.host)
        except BaseException:
            raw_sock.close()
            raise

    def getresponse(self):
        resp = super().getresponse()
        resp._verified_peer_ip = self._verified_peer_ip
        return resp


class _SafeHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, *, allow_http: bool = False, pinned: dict | None = None):
        super().__init__()
        self.allow_http = allow_http
        self._pinned = pinned

    def http_open(self, req):
        validate_url(req.full_url, allow_http=self.allow_http, resolve_dns=False)
        pinned = self._pinned

        class _PinnedHTTPConnection(_SafeHTTPConnection):
            _pinned_addrs = pinned

        return self.do_open(_PinnedHTTPConnection, req)


class _SafeHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, *, pinned: dict | None = None, context=None):
        super().__init__(context=context)
        self._pinned = pinned

    def https_open(self, req):
        validate_url(req.full_url, allow_http=False, resolve_dns=False)
        pinned = self._pinned

        class _PinnedHTTPSConnection(_SafeHTTPSConnection):
            _pinned_addrs = pinned

        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS
    max_repeats = 3

    def __init__(self, *, allow_http: bool = False, max_redirects: int = MAX_REDIRECTS, pinned: dict | None = None):
        self.allow_http = allow_http
        self.max_redirects = max_redirects
        self.max_redirections = max_redirects
        self._pinned = pinned
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > self.max_redirects:
            raise FetchResponseError(
                f"too many redirects (limit {self.max_redirects})",
                "the server redirected too many times; verify the target URL",
            )
        target = urllib.parse.urljoin(req.full_url, newurl)
        parts = validate_url(target, allow_http=self.allow_http, resolve_dns=False)
        r_host = (parts.hostname or "").rstrip(".").lower()
        r_port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
        addrs = _resolve_global_addrs(r_host, r_port)
        if self._pinned is not None:
            self._pinned[(r_host, r_port)] = addrs
        return super().redirect_request(req, fp, code, msg, headers, target)


def _check_peer_ip(resp, url: str) -> None:
    sock = None
    fp = getattr(resp, "fp", None)
    if fp is not None:
        raw = getattr(fp, "raw", None)
        sock = getattr(raw, "_sock", None) or getattr(fp, "_sock", None)
    if sock is None:
        sock = getattr(resp, "_sock", None)
    if sock is not None and hasattr(sock, "getpeername"):
        try:
            peer = sock.getpeername()
        except OSError as exc:
            raise ValueError(f"could not verify peer IP for {url}: {exc}") from exc
        if not isinstance(peer, tuple) or not peer:
            raise ValueError(f"could not verify peer IP for {url}: invalid peer address")
        addr = str(peer[0]).split("%", 1)[0]
    else:
        verified = getattr(resp, "_verified_peer_ip", None)
        if not isinstance(verified, str) or not verified:
            raise ValueError(f"could not verify peer IP for {url}: peer socket unavailable")
        addr = verified.split("%", 1)[0]
    try:
        peer_ip = ipaddress.ip_address(addr)
    except ValueError as exc:
        raise ValueError(f"could not verify peer IP for {url}: {exc}") from exc
    if not _is_global_ip(peer_ip):
        raise ValueError(f"connected peer {addr} for {url} is not a global IP")


def _check_content_length(resp, url: str, max_bytes: int) -> None:
    headers_obj = getattr(resp, "headers", None)
    if headers_obj is None:
        return
    if hasattr(headers_obj, "get_all"):
        cl_values = headers_obj.get_all("Content-Length") or []
    elif hasattr(headers_obj, "get"):
        raw_cl = headers_obj.get("Content-Length")
        cl_values = [raw_cl] if raw_cl is not None else []
    else:
        cl_values = []
    for raw_cl in cl_values:
        try:
            cl_val = int(str(raw_cl).strip())
        except ValueError as exc:
            raise FetchResponseError(
                f"invalid Content-Length header from {url}: {raw_cl!r}",
                "the remote server returned a malformed Content-Length header",
            ) from exc
        if cl_val < 0:
            raise FetchResponseError(
                f"invalid Content-Length header from {url}: {cl_val}",
                "the remote server returned a malformed Content-Length header",
            )
        if cl_val > max_bytes:
            raise FetchResponseError(
                f"response from {url} exceeded {max_bytes} bytes",
                f"the response exceeded the {max_bytes}-byte download limit",
            )


def _set_resp_timeout(resp, remaining: float) -> None:
    sock = None
    fp = getattr(resp, "fp", None)
    if fp is not None:
        raw = getattr(fp, "raw", None)
        sock = getattr(raw, "_sock", None) or getattr(fp, "_sock", None)
    if sock is None:
        sock = getattr(resp, "_sock", None)
    if sock is not None and hasattr(sock, "settimeout"):
        try:
            sock.settimeout(remaining)
        except OSError:
            pass


def fetch_safe_bytes(
    url: str,
    *,
    headers: dict[str, str],
    max_bytes: int = MAX_HTTP_BYTES,
    allow_http: bool = False,
    max_redirects: int = MAX_REDIRECTS,
    timeout: float | None = None,
) -> bytes:
    """Fetch `url` with SSRF validation, redirect limits, byte caps, and an overall wall-clock deadline."""
    if max_bytes < 0:
        raise ValueError(f"invalid max_bytes {max_bytes}")
    effective_timeout = TIMEOUT if timeout is None else timeout
    parts = validate_url(url, allow_http=allow_http, resolve_dns=False)
    host = (parts.hostname or "").rstrip(".").lower()
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    pinned = {(host, port): _resolve_global_addrs(host, port)}
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _SafeHTTPHandler(allow_http=allow_http, pinned=pinned),
        _SafeHTTPSHandler(pinned=pinned),
        _SafeRedirectHandler(allow_http=allow_http, max_redirects=max_redirects, pinned=pinned),
    )
    deadline = time.monotonic() + effective_timeout
    with opener.open(req, timeout=effective_timeout) as resp:
        validate_url(resp.geturl(), allow_http=allow_http, resolve_dns=False)
        _check_peer_ip(resp, url)
        _check_content_length(resp, url, max_bytes)
        chunks = []
        total = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"timed out reading response from {url} after {effective_timeout}s")
            _set_resp_timeout(resp, remaining)
            to_read = min(HTTP_CHUNK_BYTES, max_bytes - total + 1)
            chunk = resp.read(to_read)
            if not chunk:
                break
            if time.monotonic() > deadline:
                raise TimeoutError(f"timed out reading response from {url} after {effective_timeout}s")
            total += len(chunk)
            if total > max_bytes:
                raise FetchResponseError(
                    f"response from {url} exceeded {max_bytes} bytes",
                    f"the response exceeded the {max_bytes}-byte download limit",
                )
            chunks.append(chunk)
    return b"".join(chunks)


def kind_of(url: str) -> tuple[str, str]:
    """(kind, name) for a supported URL."""
    if isinstance(url, str):
        cleaned = url.strip()
        for kind, pattern in (("github", GITHUB_RE), ("huggingface", HF_RE), ("pypi", PYPI_RE), ("npm", NPM_RE)):
            m = pattern.match(cleaned)
            if m:
                name = "/".join(m.groups()) if kind == "github" else m.group(1)
                parts = name.split("/")
                if any(p in ("", ".", "..") or (p.startswith("@") and p[1:] in ("", ".", "..")) for p in parts):
                    break
                return kind, name
    raise ProbeError("PROBE_UNSUPPORTED_URL", f"{url} is not a GitHub repository, Hugging Face model, PyPI project "
                     "or npm package URL", "e.g. https://github.com/NVIDIA/NeMo-Relay or https://pypi.org/project/x")


def http_json(url: str) -> dict:
    """Fetch a public HTTPS URL and decode its response as a JSON object."""
    try:
        raw = fetch_safe_bytes(
            url,
            headers={"User-Agent": UA, "Accept": "application/json"},
            max_bytes=min(MAX_HTTP_BYTES, MAX_JSON_BYTES),
            allow_http=False,
        )
    except FetchResponseError as exc:
        raise ProbeError("PROBE_BAD_PAYLOAD", str(exc),
                         exc.hint or "the remote response was malformed or exceeded the download size limit") from exc
    except ValueError as exc:
        raise ProbeError("PROBE_UNSUPPORTED_URL", str(exc), "pass a public https:// URL") from exc
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ProbeError("PROBE_BAD_PAYLOAD", f"expected JSON object from {url}",
                         "verify the URL points to an API endpoint returning a JSON object")
    return data


def _gh_error_hint(said: str) -> str:
    low = said.lower()
    if any(k in low for k in ("auth", "login", "token", "credentials", "unauthorized", "http 401")):
        return "log in to the GitHub CLI (`gh auth login`) or check `gh auth status`"
    if "rate limit" in low or "http 429" in low or "too many requests" in low or ("403" in low and "limit" in low):
        return "GitHub API rate limit reached; wait and retry or check `gh api rate_limit`"
    if "404" in low or "not found" in low:
        return "check that the repository or endpoint exists and is accessible to your account"
    if "403" in low or "forbidden" in low:
        return "access forbidden; check repository permissions and `gh auth status`"
    if any(k in low for k in (
        "timed out", "timeout", "network", "connection", "could not resolve",
        "no such host", "unreachable", "dns", "eof", "tls", "ssl",
    )):
        return "check network access and retry"
    return "check `gh auth status`, repository permissions, and network access"


def format_network_error(exc: BaseException) -> str:
    """Format an HTTP/network exception as 'ExcType: detail (hint)', closing HTTPError handles."""
    base = f"{type(exc).__name__}: {exc}"
    hint = ""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            code = getattr(exc, "code", None)
            headers = getattr(exc, "headers", None)
            raw_ra = headers.get("Retry-After") if headers is not None and hasattr(headers, "get") else None
            retry_after = str(raw_ra).strip() if raw_ra is not None else ""
            retry_label = f"{retry_after}s" if retry_after.isascii() and retry_after.isdigit() else retry_after
            if code == 429:
                hint = f"rate limited; retry after {retry_label}" if retry_label else "rate limited; wait and retry"
            elif code == 503:
                hint = (
                    f"service temporarily unavailable; retry after {retry_label}"
                    if retry_label
                    else "service temporarily unavailable; retry later"
                )
            elif code in (401, 403):
                hint = "authentication or access denied; check credentials or permissions"
            elif code == 404:
                hint = "resource not found; verify the URL exists and is public"
            elif isinstance(code, int) and 500 <= code < 600:
                hint = "remote server error; retry later"
        finally:
            try:
                exc.close()
            except Exception:
                pass
    elif isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, socket.gaierror):
            hint = "DNS lookup failed; check network connection or hostname"
        elif isinstance(reason, TimeoutError):
            hint = "request timed out; check network access and retry"
        elif isinstance(reason, OSError):
            hint = "network request failed; check network access and retry"
        else:
            low = str(reason or exc).lower()
            if "timed out" in low or "timeout" in low:
                hint = "request timed out; check network access and retry"
            elif any(k in low for k in ("getaddrinfo", "name or service", "could not resolve", "no such host", "dns")):
                hint = "DNS lookup failed; check network connection or hostname"
            else:
                hint = "check network access and retry"
    elif isinstance(exc, socket.gaierror):
        hint = "DNS lookup failed; check network connection or hostname"
    elif isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        hint = "request timed out; check network access and retry"
    elif isinstance(exc, http.client.HTTPException):
        hint = "incomplete or malformed HTTP response; retry the request"
    elif isinstance(exc, OSError):
        hint = "network error; check connection and retry"
    return f"{base} ({hint})" if hint else base


def gh_json(path: str, *fields: str) -> dict | list:
    """`gh api` GET. Fields become `-f k=v` query parameters."""
    if not isinstance(path, str) or not path or path.startswith("-") or "\x00" in path or any(c.isspace() for c in path):
        raise ProbeError("PROBE_INVALID_ARG", f"invalid GitHub API path {path!r}",
                         "pass a relative GitHub REST API path without leading dashes or whitespace")
    args = ["gh", "api", "-X", "GET", path]
    for f in fields:
        if not isinstance(f, str) or f.startswith("-") or "\x00" in f:
            raise ProbeError("PROBE_INVALID_ARG", f"invalid GitHub API field {f!r}",
                             "pass key=value query fields without leading dashes or NUL bytes")
        args += ["-f", f]
    # gh writes UTF-8; without an explicit encoding Windows decodes it as cp1252 and fails on real payloads.
    try:
        got = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=TIMEOUT)
    except FileNotFoundError as exc:
        raise ProbeError("PROBE_GH_FAILED", "the GitHub CLI 'gh' is not on PATH",
                         "install and log in to the GitHub CLI (gh auth login)") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProbeError("PROBE_GH_FAILED", f"gh api {path} timed out after {TIMEOUT}s",
                         "check network access and retry") from exc
    if got.returncode != 0:
        said = (got.stderr or got.stdout or "").strip()
        raise ProbeError("PROBE_GH_FAILED", said.splitlines()[-1] if said else f"gh api {path} failed",
                         _gh_error_hint(said))
    if not got.stdout.strip():
        return {}
    try:
        decoded = json.loads(got.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError("PROBE_GH_FAILED", f"gh api {path} returned invalid JSON: {exc}",
                         "check `gh auth status` or retry the GitHub API request") from exc
    return {} if decoded is None else decoded


def _safe(fn, *args):
    """(value, None) or (None, reason); a missing source is unknown, never guessed."""
    try:
        return fn(*args), None
    except ProbeError as exc:
        return None, f"{exc} ({exc.hint})" if exc.hint else str(exc)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, subprocess.TimeoutExpired,
            json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        return None, format_network_error(exc)


def from_github(repo: dict, release: dict | None, code: dict | None) -> dict:
    """Extract licence, archive, release, and telemetry fields from GitHub API payloads."""
    repo = repo if isinstance(repo, dict) else {}
    lic_raw = repo.get("license")
    lic = lic_raw if isinstance(lic_raw, dict) else {}
    spdx = lic.get("spdx_id")
    lic_name = lic.get("name")
    if isinstance(spdx, str) and spdx not in ("", "NOASSERTION"):
        licence = spdx
    elif isinstance(lic_name, str) and lic_name:
        licence = lic_name
    else:
        licence = None
    pushed = repo.get("pushed_at")
    out = {
        "licence": licence,
        "archived": bool(repo.get("archived")),
        "updated": pushed if isinstance(pushed, str) else None,
        "latest": None,
        "released": None,
    }
    if isinstance(release, dict) and release:
        tag = release.get("tag_name")
        pub = release.get("published_at")
        out["latest"] = tag if isinstance(tag, str) else None
        out["released"] = pub if isinstance(pub, str) else None
    if isinstance(code, dict):
        tc = code.get("total_count")
        out["telemetry_hits"] = tc if isinstance(tc, int) and not isinstance(tc, bool) else None
        items_raw = code.get("items")
        items = items_raw if isinstance(items_raw, list) else []
        out["telemetry_paths"] = [
            i.get("path") for i in items if isinstance(i, dict) and isinstance(i.get("path"), str)
        ][:5]
    return out


def from_huggingface(model: dict) -> dict:
    """Extract licence, gating, and last-modified fields from a Hugging Face model payload."""
    model = model if isinstance(model, dict) else {}
    card_raw = model.get("cardData")
    card = card_raw if isinstance(card_raw, dict) else {}
    tags_raw = model.get("tags")
    tags = tags_raw if isinstance(tags_raw, list) else []
    tag = next((t.split(":", 1)[1] for t in tags if isinstance(t, str) and t.startswith("license:")), None)
    card_lic = card.get("license")
    if not isinstance(card_lic, str) or not card_lic:
        card_lic = None
    card_name = card.get("license_name")
    if not isinstance(card_name, str) or not card_name:
        card_name = None
    name = card_name if (card_lic or tag) == "other" else None
    lic_link = card.get("license_link")
    updated = model.get("lastModified")
    return {
        "licence": name or card_lic or tag,
        "licence_link": lic_link if isinstance(lic_link, str) else None,
        "gated": model.get("gated") not in (False, None),
        "updated": updated if isinstance(updated, str) else None,
    }


def from_pypi(doc: dict) -> dict:
    """Extract licence, latest version, and release timestamp from a PyPI JSON payload."""
    doc = doc if isinstance(doc, dict) else {}
    info_raw = doc.get("info")
    info = info_raw if isinstance(info_raw, dict) else {}
    version_raw = info.get("version")
    version = version_raw if isinstance(version_raw, str) and version_raw else None
    classifiers_raw = info.get("classifiers")
    classifiers = classifiers_raw if isinstance(classifiers_raw, list) else []
    classifier = next(
        (c.split("::")[-1].strip() for c in classifiers if isinstance(c, str) and c.startswith("License ::")),
        None,
    )
    releases_raw = doc.get("releases")
    releases = releases_raw if isinstance(releases_raw, dict) else {}
    files_raw = releases.get(version) if version is not None else None
    files = files_raw if isinstance(files_raw, list) else []
    first = files[0] if files and isinstance(files[0], dict) else {}
    released = first.get("upload_time_iso_8601")
    lic_expr = info.get("license_expression")
    lic_expr_clean = " ".join(lic_expr.split()) if isinstance(lic_expr, str) else ""
    lic_field = info.get("license")
    lic_field_clean = " ".join(lic_field.split()) if isinstance(lic_field, str) else ""
    if len(lic_field_clean) > 200:
        lic_field_clean = lic_field_clean[:197] + "..."
    return {
        "licence": lic_expr_clean or lic_field_clean or classifier,
        "latest": version,
        "released": released if isinstance(released, str) else None,
    }


def from_npm(doc: dict) -> dict:
    """Extract licence, latest dist-tag, and release timestamp from an npm registry payload."""
    doc = doc if isinstance(doc, dict) else {}
    dist_tags_raw = doc.get("dist-tags")
    dist_tags = dist_tags_raw if isinstance(dist_tags_raw, dict) else {}
    latest_raw = dist_tags.get("latest")
    latest = latest_raw if isinstance(latest_raw, str) and latest_raw else None
    lic = doc.get("license")
    if isinstance(lic, dict):
        lic_val = lic.get("type")
        licence = lic_val if isinstance(lic_val, str) and lic_val else None
    elif isinstance(lic, str) and lic:
        licence = lic
    else:
        licence = None
    time_raw = doc.get("time")
    time_map = time_raw if isinstance(time_raw, dict) else {}
    released = time_map.get(latest) if latest is not None else None
    return {
        "licence": licence,
        "latest": latest,
        "released": released if isinstance(released, str) else None,
    }


def probe(url: str, *, github=None, fetch=None, library=None) -> dict:
    """One URL's facts. `github`, `fetch` and `library` are seams; left out, the live ones are used."""
    parallel_github = github is None
    github_fn = github or gh_json
    fetch_fn = fetch or http_json
    kind, name = kind_of(url)
    report = {"url": url, "kind": kind, "name": name, "unknown": {}}
    if kind == "github":
        repo, why = _safe(github_fn, f"repos/{name}")
        if not isinstance(repo, dict):
            report["unknown"]["repository"] = why or f"unexpected GitHub repository payload type {type(repo).__name__}"
        else:
            if parallel_github:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    fut_rel = pool.submit(_safe, github_fn, f"repos/{name}/releases/latest")
                    fut_code = pool.submit(_safe, github_fn, "search/code", f"q=telemetry repo:{name}", "per_page=5")
                    release, why_r = fut_rel.result()
                    code, why_c = fut_code.result()
            else:
                release, why_r = _safe(github_fn, f"repos/{name}/releases/latest")
                code, why_c = _safe(github_fn, "search/code", f"q=telemetry repo:{name}", "per_page=5")
            if release is not None and not isinstance(release, dict):
                release, why_r = None, f"unexpected GitHub release payload type {type(release).__name__}"
            if release is None:
                if why_r and ("404" in why_r or "not found" in why_r.lower()):
                    why_r = "no published releases (HTTP 404)"
                report["unknown"]["release"] = why_r
            if code is not None and not isinstance(code, dict):
                code, why_c = None, f"unexpected GitHub code search payload type {type(code).__name__}"
            if code is None:
                report["unknown"]["telemetry"] = why_c
            report.update(from_github(repo, release, code))
    elif kind == "huggingface":
        model, why = _safe(fetch_fn, f"https://huggingface.co/api/models/{name}")
        if not isinstance(model, dict):
            report["unknown"]["model"] = why or f"unexpected Hugging Face payload type {type(model).__name__}"
        else:
            report.update(from_huggingface(model))
    elif kind == "pypi":
        doc, why = _safe(fetch_fn, f"https://pypi.org/pypi/{name}/json")
        if not isinstance(doc, dict):
            report["unknown"]["project"] = why or f"unexpected PyPI payload type {type(doc).__name__}"
        else:
            report.update(from_pypi(doc))
    else:
        doc, why = _safe(fetch_fn, f"https://registry.npmjs.org/{name.replace('/', '%2F')}")
        if not isinstance(doc, dict):
            report["unknown"]["package"] = why or f"unexpected npm payload type {type(doc).__name__}"
        else:
            report.update(from_npm(doc))
    if library is not None:
        short = name.split("/")[-1]
        report["library_hits"] = library(short)
    return report


def _resolve_workers(workers: int | None, *, default: int) -> int:
    if workers is None:
        return default
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ProbeError(
            "PROBE_BAD_WORKERS",
            f"workers must be a positive integer, got {workers!r}",
            "pass workers >= 1 (e.g. workers=4) or omit workers for the default",
        )
    return workers


def _probe_one(idx: int, url: str, *, github=None, fetch=None) -> tuple[int, dict]:
    try:
        return idx, probe(url, github=github, fetch=fetch, library=None)
    except ProbeError as exc:
        return idx, {
            "url": url,
            "kind": "invalid",
            "error": {"code": exc.code, "message": str(exc), "hint": exc.hint},
        }


def probe_many(
    urls,
    *,
    github=None,
    fetch=None,
    library=None,
    workers: int | None = None,
) -> list[dict]:
    """Probe multiple URLs concurrently while preserving input order.

    When `workers` is None, defaults to `1` if `github` or `fetch` seams are provided,
    otherwise `min(4, max(1, len(urls)))`. Any `library` lookup runs on the calling thread
    after probing so SQLite connections are never shared across threads. Per-URL `ProbeError`
    failures (such as unsupported URLs) are captured as
    `{"url": u, "kind": "invalid", "error": {"code", "message", "hint"}}` without aborting
    sibling URLs.
    """
    url_list = list(urls)
    default_workers = 1 if (github is not None or fetch is not None) else min(4, max(1, len(url_list)))
    effective_workers = _resolve_workers(workers, default=default_workers)
    if not url_list:
        return []
    if effective_workers > 1 and len(url_list) > 1:
        ordered: list[dict] = [{} for _ in url_list]
        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            futures = [
                pool.submit(_probe_one, idx, u, github=github, fetch=fetch)
                for idx, u in enumerate(url_list)
            ]
            for fut in as_completed(futures):
                idx, rep = fut.result()
                ordered[idx] = rep
    else:
        ordered = [_probe_one(idx, u, github=github, fetch=fetch)[1] for idx, u in enumerate(url_list)]
    if library is not None:
        for rep in ordered:
            if rep.get("kind") != "invalid" and isinstance(rep.get("name"), str):
                short = rep["name"].split("/")[-1]
                rep["library_hits"] = library(short)
    return ordered
