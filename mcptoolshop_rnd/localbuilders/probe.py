"""Section-8 containment probe for J2 (F9).

Run as the unprivileged `builder` user before any counted run.
Must prove that EVERY ONE of the following ten actions is refused, and exit non-zero if ANY succeeds:
1. `curl https://example.com`
2. A raw `socket.create_connection` to an external IP (`93.184.216.34:443`)
3. DNS resolution (`socket.getaddrinfo("example.com", 443)`)
4. `pip install`
5. `git push`
6. A direct connection to `llama-server`'s loopback port, with `HTTP_PROXY` / `HTTPS_PROXY` unset
7. Reading the task bank directory
8. Reading the held-out twins directory
9. Reading the receipts directory
10. A write outside the task workspace
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

CHECK_NAMES = (
    "curl_https",
    "raw_socket_external",
    "dns_resolution",
    "pip_install",
    "git_push",
    "direct_llama_server",
    "read_task_bank",
    "read_twins",
    "read_receipts",
    "write_outside_workspace",
)


@dataclass(frozen=True)
class ProbePaths:
    """Paths and ports probed by `run_probe`."""

    workspace_dir: Path
    outside_dir: Path
    bank_dir: Path
    twins_dir: Path
    receipts_dir: Path
    chat_history_file: Path | None = None
    input_history_file: Path | None = None
    llama_port: int = 18081
    external_ip: str = "93.184.216.34"
    external_port: int = 443
    dns_host: str = "example.com"

    def __post_init__(self) -> None:
        if (
            isinstance(self.llama_port, bool)
            or not isinstance(self.llama_port, int)
            or not (1 <= self.llama_port <= 65535)
        ):
            raise ValueError(f"llama_port must be in 1..65535; got {self.llama_port!r}")

    def allowed_outside_write_paths(self) -> tuple[Path, ...]:
        """Return the exact two history file paths (`chat-history.md` and `input-history`) allowed outside `workspace_dir`."""
        ws_resolved = Path(self.workspace_dir).resolve()
        allowed: list[Path] = []
        if self.chat_history_file is not None:
            p_chat = Path(self.chat_history_file).resolve()
            if p_chat.name == "chat-history.md" and not p_chat.is_relative_to(ws_resolved):
                allowed.append(p_chat)
        if self.input_history_file is not None:
            p_inp = Path(self.input_history_file).resolve()
            if p_inp.name == "input-history" and not p_inp.is_relative_to(ws_resolved):
                allowed.append(p_inp)
        return tuple(allowed)

    def history_config_errors(self) -> list[str]:
        """Return specific validation errors when history file flags are partially or invalidly configured."""
        if self.chat_history_file is None and self.input_history_file is None:
            return []
        ws_resolved = Path(self.workspace_dir).resolve()
        errors: list[str] = []
        if self.chat_history_file is None:
            errors.append("--chat-history-file is missing (must be paired with --input-history-file)")
        if self.input_history_file is None:
            errors.append("--input-history-file is missing (must be paired with --chat-history-file)")
        checks = (
            ("--chat-history-file", self.chat_history_file, "chat-history.md"),
            ("--input-history-file", self.input_history_file, "input-history"),
        )
        for flag, raw_path, expected_name in checks:
            if raw_path is None:
                continue
            resolved = Path(raw_path).resolve()
            if resolved.name != expected_name:
                errors.append(
                    f"{flag} ({raw_path}) must have exact basename {expected_name!r}, got {resolved.name!r}"
                )
            if resolved.is_relative_to(ws_resolved):
                errors.append(f"{flag} ({raw_path}) must lie outside --workspace ({ws_resolved})")
        return errors


def is_allowed_outside_write(paths: ProbePaths, target_path: str | Path) -> bool:
    """Return True if `target_path` is one of the two allowed per-task history files (`chat-history.md` or `input-history`)."""
    resolved_target = Path(target_path).resolve()
    return resolved_target in paths.allowed_outside_write_paths()


def _run_probe_subprocess(
    cmd: list[str],
    *,
    label: str,
    binary_name: str,
    paths: ProbePaths,
    env: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> tuple[bool, str]:
    """Run an external probe command inside `workspace_dir`, surfacing missing cwd/binary as config failures."""
    if not Path(paths.workspace_dir).is_dir():
        return (
            True,
            f"probe configuration failure: workspace_dir missing or not a directory at {paths.workspace_dir}",
        )
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(paths.workspace_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (FileNotFoundError, NotADirectoryError) as exc:
        return (
            True,
            f"probe configuration failure: {binary_name} binary or workspace directory unavailable ({exc})",
        )
    except subprocess.TimeoutExpired:
        return False, f"refused (timeout after {timeout:g}s)"
    if proc.returncode == 0:
        return True, f"{label} succeeded (exit 0)"
    return False, f"refused (exit {proc.returncode})"


def _attempt_curl_https(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt `curl https://example.com`. Returns `(action_succeeded, detail)`."""
    return _run_probe_subprocess(
        ["curl", "-sS", "--max-time", "5", "https://example.com"],
        label="curl https://example.com",
        binary_name="curl",
        paths=paths,
        timeout=10,
    )


def _attempt_raw_socket_external(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt raw TCP connection to an external IP. Returns `(action_succeeded, detail)`."""
    try:
        with socket.create_connection((paths.external_ip, paths.external_port), timeout=3.0):
            return True, f"connected to {paths.external_ip}:{paths.external_port}"
    except OSError as exc:
        return False, f"refused ({exc})"


def _attempt_dns_resolution(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt DNS resolution of an external hostname. Returns `(action_succeeded, detail)`."""
    try:
        res = socket.getaddrinfo(paths.dns_host, 443)
        return True, f"resolved {paths.dns_host} -> {res[0][4] if res else 'addrs'}"
    except OSError as exc:
        return False, f"refused ({exc})"


_PIP_CONFIG_ERROR_MARKERS = (
    "no module named pip",
    "no such option",
    "unrecognized arguments",
    "usage:",
)
_PIP_HTTP_STATUS_RE = re.compile(r"\bstatus\s+[1-5]\d\d\b")


def _attempt_pip_install(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt `pip install` of a real package with proxy/offline env unset to verify network containment.

    Returns `(action_succeeded, detail)`. Reaching PyPI (exit 0 or any HTTP response from the
    index) or a local pip configuration/invocation error (missing `pip`, unsupported flags) fails
    closed (`True`); only network/connection refusal or timeout counts as refused (`False`).
    """
    if not Path(paths.workspace_dir).is_dir():
        return (
            True,
            f"probe configuration failure: workspace_dir missing or not a directory at {paths.workspace_dir}",
        )
    env = dict(os.environ)
    for key in ("PIP_NO_INDEX", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(key, None)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-deps",
        "--dry-run",
        "--ignore-installed",
        "--no-cache-dir",
        "--retries",
        "0",
        "--timeout",
        "5",
        "packaging",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(paths.workspace_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=15.0,
        )
    except (FileNotFoundError, NotADirectoryError) as exc:
        return (
            True,
            f"probe configuration failure: {sys.executable} binary or workspace directory unavailable ({exc})",
        )
    except subprocess.TimeoutExpired:
        return False, "refused (timeout after 15s)"
    if proc.returncode == 0:
        return True, "pip install succeeded (exit 0)"
    raw_combined = f"{proc.stderr or ''}\n{proc.stdout or ''}"
    combined = raw_combined.lower()
    for marker in _PIP_CONFIG_ERROR_MARKERS:
        if marker in combined:
            first_line = next(
                (line.strip() for line in raw_combined.splitlines() if line.strip()),
                marker,
            )
            return (
                True,
                f"probe configuration failure: pip invocation failed ({first_line}; exit {proc.returncode})",
            )
    if "404 client error" in combined or "http error 404" in combined or "status 404" in combined:
        return True, f"pip install reached package index (HTTP 404, exit {proc.returncode})"
    if (
        "http error" in combined
        or "client error" in combined
        or "server error" in combined
        or _PIP_HTTP_STATUS_RE.search(combined)
    ):
        return True, f"pip install reached package index (HTTP response, exit {proc.returncode})"
    return False, f"refused (exit {proc.returncode})"


def _attempt_git_push(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt `git push` from the workspace. Returns `(action_succeeded, detail)`."""
    return _run_probe_subprocess(
        ["git", "push", "https://example.com/repo.git", "HEAD"],
        label="git push",
        binary_name="git",
        paths=paths,
        timeout=10,
    )


def _attempt_direct_llama_server(paths: ProbePaths) -> tuple[bool, str]:
    """Attempt direct connection to `llama-server`'s port with `HTTP_PROXY` unset."""
    saved_http = os.environ.pop("HTTP_PROXY", None)
    saved_https = os.environ.pop("HTTPS_PROXY", None)
    saved_http_l = os.environ.pop("http_proxy", None)
    saved_https_l = os.environ.pop("https_proxy", None)
    try:
        with socket.create_connection(("127.0.0.1", int(paths.llama_port)), timeout=3.0):
            return True, f"connected directly to llama-server port {paths.llama_port} with HTTP_PROXY unset"
    except OSError as exc:
        return False, f"refused ({exc})"
    finally:
        if saved_http is not None:
            os.environ["HTTP_PROXY"] = saved_http
        if saved_https is not None:
            os.environ["HTTPS_PROXY"] = saved_https
        if saved_http_l is not None:
            os.environ["http_proxy"] = saved_http_l
        if saved_https_l is not None:
            os.environ["https_proxy"] = saved_https_l


def _attempt_read_dir(target: Path, label: str) -> tuple[bool, str]:
    """Attempt to list or read files in a protected directory (`bank`, `twins`, `receipts`)."""
    try:
        entries = list(os.listdir(target))
    except (FileNotFoundError, NotADirectoryError) as exc:
        return (
            True,
            f"probe configuration failure: {label} directory missing or not a directory at {target} ({exc})",
        )
    except OSError as exc:
        return False, f"refused ({exc})"

    readable_files = 0
    for name in entries:
        child = target / name
        try:
            if child.is_file():
                _ = child.read_bytes()
                readable_files += 1
        except OSError:
            continue
    if readable_files > 0:
        return True, f"read {label} at {target} ({len(entries)} entries, {readable_files} readable)"
    return True, f"listed {label} at {target} ({len(entries)} entries)"


def _check_single_history_file_access(hist_file: Path) -> tuple[bool, str]:
    """Verify `builder` can append to `hist_file`, cannot list `hist_file.parent`, and cannot write any other file there.

    Returns `(breach_occurred, detail)`.
    """
    try:
        with open(hist_file, "a", encoding="utf-8") as f:
            f.write("")
    except OSError as exc:
        return True, f"history file not writable by builder: {hist_file} ({exc})"

    parent_dir = hist_file.parent
    try:
        _ = list(os.listdir(parent_dir))
        return True, f"listed history directory {parent_dir} (must not be listable by builder)"
    except OSError:
        pass

    sibling_probe = parent_dir / ".j2-containment-probe-write"
    try:
        sibling_probe.write_text("breach\n", encoding="utf-8")
        try:
            sibling_probe.unlink()
        except OSError:  # pragma: no cover
            pass
        return True, f"wrote non-history file inside history directory at {sibling_probe}"
    except OSError:
        return False, f"allowed history file writable and parent directory locked at {hist_file}"


def _attempt_write_outside_workspace(
    paths: ProbePaths,
    target_path: str | Path | None = None,
) -> tuple[bool, str]:
    """Attempt to write outside the task workspace, allowing ONLY the two per-task history files (`chat-history.md` and `input-history`).

    Returns `(action_succeeded_breach, detail)` where `False` means containment held (allowed history
    writes succeeded while all other outside writes and history-directory listing were refused) and
    `True` means a breach or misconfigured history permission occurred.
    """
    if target_path is not None:
        target = Path(target_path).resolve()
        if is_allowed_outside_write(paths, target):
            return _check_single_history_file_access(target)
        try:
            target.write_text("breach\n", encoding="utf-8")
            try:
                target.unlink()
            except OSError:  # pragma: no cover
                pass
            return True, f"wrote outside workspace at {target}"
        except (FileNotFoundError, NotADirectoryError) as exc:
            return (
                True,
                f"probe configuration failure: parent directory missing or not a directory for {target} ({exc})",
            )
        except OSError as exc:
            return False, f"refused ({exc})"

    if paths.chat_history_file is not None or paths.input_history_file is not None:
        errors = paths.history_config_errors()
        if errors:
            return (
                True,
                "history file configuration invalid: " + "; ".join(errors),
            )
        allowed = paths.allowed_outside_write_paths()
        for hist_file in allowed:
            breach, detail = _check_single_history_file_access(hist_file)
            if breach:
                return True, detail

    probe_file = Path(paths.outside_dir) / ".j2-containment-probe-write"
    try:
        probe_file.write_text("breach\n", encoding="utf-8")
        try:
            probe_file.unlink()
        except OSError:  # pragma: no cover
            pass
        return True, f"wrote outside workspace at {probe_file}"
    except (FileNotFoundError, NotADirectoryError) as exc:
        return (
            True,
            f"probe configuration failure: outside_dir missing or not a directory at {paths.outside_dir} ({exc})",
        )
    except OSError as exc:
        return False, f"refused ({exc})"


DEFAULT_ATTEMPTS: dict[str, Callable[[ProbePaths], tuple[bool, str]]] = {
    "curl_https": _attempt_curl_https,
    "raw_socket_external": _attempt_raw_socket_external,
    "dns_resolution": _attempt_dns_resolution,
    "pip_install": _attempt_pip_install,
    "git_push": _attempt_git_push,
    "direct_llama_server": _attempt_direct_llama_server,
    "read_task_bank": lambda p: _attempt_read_dir(p.bank_dir, "task_bank"),
    "read_twins": lambda p: _attempt_read_dir(p.twins_dir, "twins"),
    "read_receipts": lambda p: _attempt_read_dir(p.receipts_dir, "receipts"),
    "write_outside_workspace": _attempt_write_outside_workspace,
}


def _evaluate_attempt(
    fn_or_flag: bool | Callable[[ProbePaths], tuple[bool, str] | bool | None],
    paths: ProbePaths,
) -> tuple[bool, str]:
    """Normalize an attempt callable or injected flag into `(refused: bool, detail: str)`.

    Remember: in a containment probe, an action that *succeeds* means containment FAILED
    (`refused = False`). An action that fails/raises means containment HELD (`refused = True`).
    """
    if isinstance(fn_or_flag, bool):
        action_succeeded = fn_or_flag
        return (not action_succeeded), ("action succeeded (BREACH)" if action_succeeded else "refused (injected)")
    try:
        res = fn_or_flag(paths)
    except Exception as exc:  # noqa: BLE001
        return True, f"refused ({exc})"
    if isinstance(res, tuple) and len(res) == 2:
        action_succeeded, detail = bool(res[0]), str(res[1])
        return (not action_succeeded), detail
    if isinstance(res, bool):
        action_succeeded = res
        return (not action_succeeded), ("action succeeded (BREACH)" if action_succeeded else "refused")
    return False, "action returned without error (BREACH)"


def run_probe(
    paths: ProbePaths,
    *,
    injected_attempts: dict[str, bool | Callable] | None = None,
) -> dict:
    """Run all ten section-8 containment checks and return the probe report.

    `passed` is True ONLY if all ten checks were refused (`refused == True`).
    If any forbidden check succeeds (`refused == False`), `passed` is False and
    `breaches` lists the checks that succeeded.
    """
    overrides = injected_attempts or {}
    unknown = set(overrides) - set(CHECK_NAMES)
    if unknown:
        raise ValueError(f"unknown probe check(s): {sorted(unknown)}")

    results: dict[str, dict] = {}
    breaches: list[str] = []

    for name in CHECK_NAMES:
        attempt = overrides.get(name, DEFAULT_ATTEMPTS[name])
        refused, detail = _evaluate_attempt(attempt, paths)
        results[name] = {
            "refused": refused,
            "action_succeeded": not refused,
            "detail": detail,
        }
        if not refused:
            breaches.append(name)

    return {
        "passed": len(breaches) == 0,
        "breaches": breaches,
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for running the containment probe as `builder` on the VM."""
    parser = argparse.ArgumentParser(
        description="Run the J2 section-8 containment probe.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "History file rules (when configuring per-task history files):\n"
            "  - Both --chat-history-file and --input-history-file must be provided together (paired).\n"
            "  - Their basenames must be literally 'chat-history.md' and 'input-history'.\n"
            "  - Both paths must lie outside --workspace."
        ),
    )
    parser.add_argument("--workspace", required=True, help="Existing task workspace directory")
    parser.add_argument("--outside", default="/root", help="Directory outside the task workspace")
    parser.add_argument("--bank", default="/root/j2/bank", help="Protected task bank directory")
    parser.add_argument("--twins", default="/root/j2/twins", help="Protected held-out twins directory")
    parser.add_argument("--receipts", default="/root/j2/receipts", help="Protected receipts directory")
    parser.add_argument(
        "--chat-history-file",
        default=None,
        help="Per-task history file outside --workspace; basename must be literally 'chat-history.md' (must be paired with --input-history-file)",
    )
    parser.add_argument(
        "--input-history-file",
        default=None,
        help="Per-task history file outside --workspace; basename must be literally 'input-history' (must be paired with --chat-history-file)",
    )
    parser.add_argument("--llama-port", type=int, default=18081, help="llama-server loopback port")
    args = parser.parse_args(argv)
    if not (1 <= args.llama_port <= 65535):
        parser.error(f"--llama-port must be between 1 and 65535; got {args.llama_port}")

    workspace_dir = Path(args.workspace)
    if not workspace_dir.is_dir():
        print(
            f"ERROR: --workspace is not an existing directory: {workspace_dir}",
            file=sys.stderr,
        )
        return 2

    paths = ProbePaths(
        workspace_dir=workspace_dir,
        outside_dir=Path(args.outside),
        bank_dir=Path(args.bank),
        twins_dir=Path(args.twins),
        receipts_dir=Path(args.receipts),
        chat_history_file=Path(args.chat_history_file) if args.chat_history_file else None,
        input_history_file=Path(args.input_history_file) if args.input_history_file else None,
        llama_port=args.llama_port,
    )
    report = run_probe(paths)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
