"""Containment configuration and Colab VM lockdown for J2 (F9).

Responsibilities:
- Executes Aider and task test runs as an unprivileged `builder` user via `sudo -u builder -n -- env -i K=V ...`.
- Generates and applies `iptables -I OUTPUT 1 ... -m owner --uid-owner builder` (and `ip6tables`) rules at the top
  of the `OUTPUT` chain (inserted in reverse order so the final top-down order is preserved), allowing TCP only to
  the logging proxy's loopback port: blocking `llama-server`'s port, DNS (UDP/TCP 53), and all internet/external
  traffic.
- Prints and records `iptables -S OUTPUT` for the receipt.
- Verifies no Google Drive mount is present on the Colab VM.
- Locks the task bank, held-out twins, and receipts directories to `0700` (`root:root`) so
  `builder` cannot read or traverse them.
- Sets offline environment pins (`LITELLM_LOCAL_MODEL_COST_MAP=True`, `PIP_NO_INDEX=1`,
  `NPM_CONFIG_OFFLINE=true`, `GIT_CONFIG_NOSYSTEM=1`).
- Provides process-group bounded subprocess execution so hung Aider or test processes have their entire process
  group killed on timeout.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

BUILDER_USER = "builder"
DEAD_PROXY = "http://127.0.0.1:9"
SETUP_SCRIPT_PATH = Path(__file__).resolve().parent / "setup_vm.sh"
_POSIX_USERNAME_RE = re.compile(r"\A[a-z_][a-z0-9_-]{0,31}\Z")


class ContainmentError(Exception):
    """Raised when containment setup or pre-checks fail."""


def _validate_builder_user(builder_user: str) -> str:
    """Validate `builder_user` against a strict POSIX username pattern."""
    if not isinstance(builder_user, str) or not _POSIX_USERNAME_RE.match(builder_user):
        raise ContainmentError(
            f"invalid builder_user {builder_user!r}: must match ^[a-z_][a-z0-9_-]{{0,31}}$"
        )
    return builder_user


def _validate_port(port: int, *, name: str) -> int:
    """Validate a TCP port number is an integer in 1..65535."""
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise ContainmentError(f"invalid {name} {port!r}: must be an integer between 1 and 65535")
    return int(port)


def _validate_containment_path(path: str | Path, *, name: str) -> str:
    """Validate a containment directory path contains no control characters, newlines, or NUL bytes."""
    if not isinstance(path, (str, Path)):
        raise ContainmentError(f"invalid {name} {path!r}: expected str or Path")
    raw = path.as_posix() if isinstance(path, Path) else path
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ContainmentError(
            f"invalid {name} {raw!r}: path must be non-empty and contain no control characters, newlines, or NUL bytes"
        )
    return raw


def _validate_env_key(key: str) -> str:
    """Validate an environment variable key for safe `env -i` assignment."""
    if not isinstance(key, str) or not key or "=" in key or "\x00" in key or key.startswith("-"):
        raise ContainmentError(
            f"invalid environment variable key {key!r}: must be non-empty and not start with '-' or contain '=' or NUL"
        )
    return key


def _validate_cmd(cmd: list[str]) -> list[str]:
    """Validate a command argv list for safe execution under `env -i --`."""
    if not cmd:
        raise ContainmentError("cmd must be non-empty")
    validated: list[str] = []
    for idx, arg in enumerate(cmd):
        if not isinstance(arg, str) or "\x00" in arg:
            raise ContainmentError(f"invalid command argument at index {idx}: {arg!r}")
        validated.append(arg)
    if not validated[0] or "=" in validated[0]:
        raise ContainmentError(
            f"invalid executable {validated[0]!r}: must be non-empty and must not contain '='"
        )
    return validated


@dataclass(frozen=True)
class ContainmentConfig:
    """Configuration for VM and process containment (F9)."""

    builder_user: str = BUILDER_USER
    proxy_port: int = 18080
    llama_port: int = 18081
    bank_dir: Path = Path("/root/j2/bank")
    twins_dir: Path = Path("/root/j2/twins")
    receipts_dir: Path = Path("/root/j2/receipts")


def venv_bin_dir(venv_dir: str | Path) -> Path:
    """Return the `bin` (POSIX) or `Scripts` (Windows) directory for `venv_dir`."""
    vdir = Path(venv_dir).resolve()
    if (vdir / "bin").is_dir():
        return vdir / "bin"
    if (vdir / "Scripts").is_dir():
        return vdir / "Scripts"
    return vdir / ("Scripts" if os.name == "nt" else "bin")


def builder_env(
    *,
    proxy_port: int,
    home_dir: str | Path,
    base_env: dict[str, str] | None = None,
    venv_dir: str | Path | None = None,
) -> dict[str, str]:
    """Return the locked-down environment dictionary for `builder` processes (F2, F9, NB1)."""
    source = base_env if base_env is not None else os.environ
    home = str(Path(home_dir).resolve())
    env: dict[str, str] = {}
    for k in ("PATH", "SystemRoot", "SYSTEMROOT", "COMSPEC", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG"):
        if k in source:
            env[k] = source[k]
    env.update(
        {
            "HOME": home,
            "USERPROFILE": home,
            "USER": BUILDER_USER,
            "LOGNAME": BUILDER_USER,
            "OPENAI_API_BASE": f"http://127.0.0.1:{int(proxy_port)}/v1",
            "OPENAI_API_KEY": "local",
            "LITELLM_LOCAL_MODEL_COST_MAP": "True",
            "PIP_NO_INDEX": "1",
            "NPM_CONFIG_OFFLINE": "true",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": str(Path(home) / ".gitconfig"),
            "GIT_TERMINAL_PROMPT": "0",
            "HTTP_PROXY": DEAD_PROXY,
            "HTTPS_PROXY": DEAD_PROXY,
            "NO_PROXY": "127.0.0.1,localhost",
            "CUDA_VISIBLE_DEVICES": "",
            "PYTHONNOUSERSITE": "1",
        }
    )
    if venv_dir is not None:
        vdir = Path(venv_dir).resolve()
        vbin = str(venv_bin_dir(vdir))
        existing_path = env.get("PATH", "")
        env["PATH"] = f"{vbin}{os.pathsep}{existing_path}" if existing_path else vbin
        env["VIRTUAL_ENV"] = str(vdir)
    return env


def iptables_commands(
    *,
    builder_user: str = BUILDER_USER,
    proxy_port: int = 18080,
    llama_port: int = 18081,
) -> list[list[str]]:
    """Return the exact `iptables` and `ip6tables` owner rules for `builder` (F9).

    Rules are inserted at the top of `OUTPUT` (`-I OUTPUT 1`) in reverse order so that an
    earlier ACCEPT on the VM cannot shadow them, and the resulting top-to-bottom evaluation
    order at the head of `OUTPUT` is:
    1. Reject TCP to `127.0.0.1:<llama_port>` explicitly so `builder` never reaches `llama-server`.
    2. Reject UDP port 53 (DNS) so `builder` cannot resolve names.
    3. Reject TCP port 53 (DNS) so `builder` cannot resolve names.
    4. Allow TCP only to `127.0.0.1:<proxy_port>` (the loopback logging proxy).
    5. Reject all other IPv4 traffic from `builder`.
    Plus `ip6tables -I OUTPUT 1` rejecting all IPv6 traffic from `builder`.
    """
    builder_user = _validate_builder_user(builder_user)
    p_port_int = _validate_port(proxy_port, name="proxy_port")
    l_port_int = _validate_port(llama_port, name="llama_port")
    if p_port_int == l_port_int:
        raise ContainmentError("proxy_port and llama_port must differ")
    p_port = str(p_port_int)
    l_port = str(l_port_int)

    # Logical top-to-bottom IPv4 rules:
    logical_ipv4 = [
        [
            "iptables",
            "-I",
            "OUTPUT",
            "1",
            "-p",
            "tcp",
            "-d",
            "127.0.0.1",
            "--dport",
            l_port,
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "REJECT",
            "--reject-with",
            "tcp-reset",
        ],
        [
            "iptables",
            "-I",
            "OUTPUT",
            "1",
            "-p",
            "udp",
            "--dport",
            "53",
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "REJECT",
        ],
        [
            "iptables",
            "-I",
            "OUTPUT",
            "1",
            "-p",
            "tcp",
            "--dport",
            "53",
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "REJECT",
            "--reject-with",
            "tcp-reset",
        ],
        [
            "iptables",
            "-I",
            "OUTPUT",
            "1",
            "-p",
            "tcp",
            "-d",
            "127.0.0.1",
            "--dport",
            p_port,
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "ACCEPT",
        ],
        [
            "iptables",
            "-I",
            "OUTPUT",
            "1",
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "REJECT",
        ],
    ]
    # Insert IPv4 rules in reverse order at position 1 so logical_ipv4[0] ends up at position 1
    commands = list(reversed(logical_ipv4))
    commands.append(
        [
            "ip6tables",
            "-I",
            "OUTPUT",
            "1",
            "-m",
            "owner",
            "--uid-owner",
            builder_user,
            "-j",
            "REJECT",
        ]
    )
    return commands


def check_no_drive_mount(
    *,
    mounts_text: str | None = None,
    drive_paths: tuple[str | Path, ...] = ("/content/drive", "/content/gdrive"),
) -> tuple[bool, str]:
    """Verify no Google Drive mount is present on the Colab VM (F9)."""
    if mounts_text is None:
        mounts_file = Path("/proc/mounts")
        mounts_text = mounts_file.read_text(encoding="utf-8") if mounts_file.is_file() else ""
    for line in mounts_text.splitlines():
        lower = line.lower()
        if "/content/drive" in lower or "/content/gdrive" in lower or "drive.google" in lower or "fuse.drive" in lower:
            return False, f"Google Drive mount found in /proc/mounts: {line.strip()}"
    for dp in drive_paths:
        p = Path(dp)
        if p.exists() and any(p.iterdir()):
            return False, f"Google Drive mount directory is non-empty: {p}"
    return True, ""


def lock_secret_directories(*dirs: str | Path) -> list[Path]:
    """Ensure bank, twins, and receipts directories exist with `root:root` ownership and mode `0700`."""
    locked: list[Path] = []
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    for d in dirs:
        p = Path(d).resolve()
        p.mkdir(parents=True, exist_ok=True)
        try:
            shutil.chown(p, user="root", group="root")
        except (LookupError, PermissionError, AttributeError, NotImplementedError, OSError) as exc:
            if is_root:
                raise ContainmentError(f"failed to chown {p} to root:root: {exc}") from exc
        os.chmod(p, stat.S_IRWXU)
        locked.append(p)
    return locked


def wrap_as_builder(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    builder_user: str = BUILDER_USER,
    use_sudo: bool = True,
) -> list[str]:
    """Wrap `cmd` so it executes as `builder` with an explicit `env -i K=V ...` environment (F9).

    `sudo -u builder -n` resets the environment by default, so we explicitly pass every key=value
    via `env -i` so `OPENAI_API_BASE`, `OPENAI_API_KEY`, `HOME`, offline pins, and the dead proxy
    always reach the child process.
    """
    validated_cmd = _validate_cmd(cmd)
    validated_user = _validate_builder_user(builder_user)
    if not use_sudo:
        return validated_cmd
    env_map = env if env is not None else builder_env(proxy_port=18080, home_dir="/tmp/builder-home", base_env={})
    env_assignments: list[str] = []
    for k, v in sorted(env_map.items()):
        _validate_env_key(k)
        if not isinstance(v, str) or "\x00" in v:
            raise ContainmentError(f"invalid environment variable value for {k!r}: must be str without NUL")
        env_assignments.append(f"{k}={v}")
    return ["sudo", "-u", validated_user, "-n", "--", "env", "-i", "--", *env_assignments, *validated_cmd]


def _extract_sudo_user(args: object) -> str | None:
    if not isinstance(args, (list, tuple)) or len(args) < 3 or args[0] != "sudo":
        return None
    for idx in range(1, len(args) - 1):
        if args[idx] == "-u":
            return str(args[idx + 1])
    return None


def _run_pkill_best_effort(cmd: list[str]) -> None:
    """Invoke `pkill` with a short timeout, never letting a timeout or OSError abort SIGKILL."""
    try:
        subprocess.run(cmd, check=False, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass


def kill_process_group(proc: subprocess.Popen) -> None:
    """Terminate a timed-out subprocess and its entire process group (and sudo PTY children if any)."""
    sudo_user = _extract_sudo_user(getattr(proc, "args", None))
    if hasattr(os, "killpg") and hasattr(os, "getpgid"):
        if sudo_user and shutil.which("pkill"):
            _run_pkill_best_effort(["pkill", "-TERM", "-P", str(proc.pid)])
        try:
            pgid = os.getpgid(proc.pid)
        except (ProcessLookupError, PermissionError, OSError):
            pgid = None
        if pgid is not None:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                pass
            try:
                proc.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
        if sudo_user and shutil.which("pkill"):
            _run_pkill_best_effort(["pkill", "-KILL", "-P", str(proc.pid)])
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                _run_pkill_best_effort(["pkill", "-KILL", "-u", sudo_user])
        if pgid is not None:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass
    else:
        pid = getattr(proc, "pid", None)
        if (
            getattr(os, "name", "") == "nt"
            and isinstance(pid, int)
            and not isinstance(pid, bool)
            and pid > 0
        ):
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=5,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _normalize_windows_shebang_cmd(cmd: list[str]) -> list[str]:
    """On Windows, if `cmd[0]` is a `#!` script (e.g. `{venv}/bin/python` stub), prepend its interpreter."""
    if os.name != "nt" or not cmd:
        return list(cmd)
    exe = Path(cmd[0])  # pragma: no cover (Windows shebang compatibility)
    if exe.suffix.lower() in (".exe", ".cmd", ".bat", ".com") or not exe.is_file():  # pragma: no cover
        return list(cmd)
    try:  # pragma: no cover
        first_line = exe.read_bytes().splitlines()[0].decode("utf-8", errors="replace").strip()
    except (OSError, IndexError):  # pragma: no cover
        return list(cmd)
    if first_line.startswith("#!"):  # pragma: no cover
        interp = first_line[2:].strip()
        return [interp, *[str(c) for c in cmd]] if interp else list(cmd)
    return list(cmd)  # pragma: no cover


def run_bounded_subprocess(
    cmd: list[str] | str,
    *,
    cwd: str | Path,
    env: dict[str, str] | None,
    timeout: float,
    shell: bool = False,
) -> subprocess.CompletedProcess:
    """Run `cmd` in its own process group and kill the entire process group on `TimeoutExpired`."""
    exec_cmd: list[str] | str
    exec_env = env
    if shell:
        exec_cmd = cmd if isinstance(cmd, str) else subprocess.list2cmdline(cmd)
    else:
        exec_cmd = list(cmd)
        if os.name == "nt":  # pragma: no cover (Windows env & shebang compatibility)
            if exec_cmd and exec_cmd[0] == "env":
                idx = 1
                clear_env = False
                while idx < len(exec_cmd) and exec_cmd[idx].startswith("-"):
                    flag = exec_cmd[idx]
                    if flag == "--":
                        idx += 1
                        break
                    if flag in ("-", "-i", "--ignore-environment"):
                        clear_env = True
                    idx += 1
                exec_env = {} if clear_env else dict(env if env is not None else os.environ)
                while idx < len(exec_cmd) and "=" in exec_cmd[idx] and not exec_cmd[idx].startswith("-"):
                    k, v = exec_cmd[idx].split("=", 1)
                    exec_env[k] = v
                    idx += 1
                exec_cmd = exec_cmd[idx:]
            exec_cmd = _normalize_windows_shebang_cmd(exec_cmd)

    popen_kwargs: dict = {
        "cwd": str(cwd),
        "env": exec_env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "shell": shell,
    }
    if os.name != "nt":  # pragma: no cover (POSIX process group session)
        popen_kwargs["start_new_session"] = True
    elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):  # pragma: no cover
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    with subprocess.Popen(exec_cmd, **popen_kwargs) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_process_group(proc)
            raise
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def apply_vm_containment(
    config: ContainmentConfig,
    *,
    run_cmd: Callable[[list[str]], subprocess.CompletedProcess] | None = None,
    mounts_text: str | None = None,
    drive_paths: tuple[str | Path, ...] = ("/content/drive", "/content/gdrive"),
) -> dict:
    """Apply full F9 VM containment: check no Drive mount, create `builder`, lock dirs, insert iptables."""
    builder_user = _validate_builder_user(config.builder_user)
    proxy_port = _validate_port(config.proxy_port, name="proxy_port")
    llama_port = _validate_port(config.llama_port, name="llama_port")
    _validate_containment_path(config.bank_dir, name="bank_dir")
    _validate_containment_path(config.twins_dir, name="twins_dir")
    _validate_containment_path(config.receipts_dir, name="receipts_dir")

    ok_drive, why = check_no_drive_mount(mounts_text=mounts_text, drive_paths=drive_paths)
    if not ok_drive:
        raise ContainmentError(why)

    runner = run_cmd or (
        lambda c: subprocess.run(
            c,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    )

    # Create unprivileged builder user if not already present
    id_res = runner(["id", "-u", "--", builder_user])
    if id_res.returncode != 0:
        add_res = runner(["useradd", "--system", "--no-create-home", "--shell", "/bin/sh", "--", builder_user])
        if add_res.returncode != 0:
            raise ContainmentError(f"useradd {builder_user} failed: {add_res.stderr.strip()}")

    locked = lock_secret_directories(config.bank_dir, config.twins_dir, config.receipts_dir)

    rules = iptables_commands(
        builder_user=builder_user,
        proxy_port=proxy_port,
        llama_port=llama_port,
    )
    for rule in rules:
        res = runner(rule)
        if res.returncode != 0:
            raise ContainmentError(f"command {' '.join(rule)} failed: {res.stderr.strip()}")

    status_res = runner(["iptables", "-S", "OUTPUT"])
    if status_res.returncode != 0:
        raise ContainmentError(f"iptables -S OUTPUT failed: {status_res.stderr.strip()}")

    return {
        "builder_user": config.builder_user,
        "proxy_port": config.proxy_port,
        "llama_port": config.llama_port,
        "locked_dirs": [str(p) for p in locked],
        "iptables_rules_applied": len(rules),
        "iptables_s_output": status_res.stdout.strip(),
    }


def render_setup_script(config: ContainmentConfig | None = None) -> str:
    """Return the shell script text for locking down a Colab VM for J2 runs."""
    cfg = config or ContainmentConfig()
    builder_user = _validate_builder_user(cfg.builder_user)
    proxy_port = _validate_port(cfg.proxy_port, name="proxy_port")
    llama_port = _validate_port(cfg.llama_port, name="llama_port")
    if proxy_port == llama_port:
        raise ContainmentError("proxy_port and llama_port must differ")
    bank_dir = _validate_containment_path(cfg.bank_dir, name="bank_dir")
    twins_dir = _validate_containment_path(cfg.twins_dir, name="twins_dir")
    receipts_dir = _validate_containment_path(cfg.receipts_dir, name="receipts_dir")
    return f"""#!/usr/bin/env bash
# Colab VM containment setup for local-builders J2 (amendment C, F9).
set -euo pipefail

DEFAULT_BUILDER_USER={shlex.quote(builder_user)}
DEFAULT_PROXY_PORT={int(proxy_port)}
DEFAULT_LLAMA_PORT={int(llama_port)}
DEFAULT_BANK_DIR={shlex.quote(bank_dir)}
DEFAULT_TWINS_DIR={shlex.quote(twins_dir)}
DEFAULT_RECEIPTS_DIR={shlex.quote(receipts_dir)}

BUILDER_USER="${{BUILDER_USER:-$DEFAULT_BUILDER_USER}}"
PROXY_PORT="${{PROXY_PORT:-$DEFAULT_PROXY_PORT}}"
LLAMA_PORT="${{LLAMA_PORT:-$DEFAULT_LLAMA_PORT}}"
BANK_DIR="${{BANK_DIR:-$DEFAULT_BANK_DIR}}"
TWINS_DIR="${{TWINS_DIR:-$DEFAULT_TWINS_DIR}}"
RECEIPTS_DIR="${{RECEIPTS_DIR:-$DEFAULT_RECEIPTS_DIR}}"

if [ "$PROXY_PORT" = "$LLAMA_PORT" ]; then
  echo "FATAL: PROXY_PORT and LLAMA_PORT must differ (both are $PROXY_PORT)." >&2
  exit 1
fi

# 1. Refuse if Google Drive is mounted on the VM.
if grep -qiE '/content/drive|/content/gdrive|fuse\\.drive' /proc/mounts 2>/dev/null; then
  echo "FATAL: Google Drive is mounted on this VM; refusing to proceed." >&2
  exit 1
fi
for drive_dir in /content/drive /content/gdrive; do
  if [ -d "$drive_dir" ] && [ -n "$(ls -A "$drive_dir" 2>/dev/null)" ]; then
    echo "FATAL: $drive_dir is non-empty; refusing to proceed." >&2
    exit 1
  fi
done

# 2. Create the unprivileged builder user if missing.
if ! id -u -- "$BUILDER_USER" >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /bin/sh -- "$BUILDER_USER"
fi

# 3. Lock task bank, held-out twins, and receipts directories to root:root 0700.
mkdir -p "$BANK_DIR" "$TWINS_DIR" "$RECEIPTS_DIR"
chown root:root "$BANK_DIR" "$TWINS_DIR" "$RECEIPTS_DIR"
chmod 0700 "$BANK_DIR" "$TWINS_DIR" "$RECEIPTS_DIR"

# 4. Insert iptables and ip6tables owner rules at the top of OUTPUT (-I OUTPUT 1) in reverse order.
iptables -I OUTPUT 1 -m owner --uid-owner "$BUILDER_USER" -j REJECT
iptables -I OUTPUT 1 -p tcp -d 127.0.0.1 --dport "$PROXY_PORT" -m owner --uid-owner "$BUILDER_USER" -j ACCEPT
iptables -I OUTPUT 1 -p tcp --dport 53 -m owner --uid-owner "$BUILDER_USER" -j REJECT --reject-with tcp-reset
iptables -I OUTPUT 1 -p udp --dport 53 -m owner --uid-owner "$BUILDER_USER" -j REJECT
iptables -I OUTPUT 1 -p tcp -d 127.0.0.1 --dport "$LLAMA_PORT" -m owner --uid-owner "$BUILDER_USER" -j REJECT --reject-with tcp-reset
ip6tables -I OUTPUT 1 -m owner --uid-owner "$BUILDER_USER" -j REJECT
iptables -S OUTPUT
ip6tables -S OUTPUT

# 5. Export offline environment defaults for builder subshells.
export LITELLM_LOCAL_MODEL_COST_MAP=True
export PIP_NO_INDEX=1
export NPM_CONFIG_OFFLINE=true
export GIT_CONFIG_NOSYSTEM=1
"""
