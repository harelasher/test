from __future__ import annotations

import os
import platform
import socket
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import orjson

# Provider prefix mapping: GPT models → dat-a/, Claude models → dat-b/
_MODEL_PREFIXES = {
    "gpt": "dat-a",
    "claude": "dat-b",
}


def get_model_prefix(model: str) -> str:
    """Return the opencode provider prefix for a model name."""
    model_lower = model.lower()
    for key, prefix in _MODEL_PREFIXES.items():
        if model_lower.startswith(key):
            return prefix
    print(f"WARNING: Unknown model prefix for '{model}', defaulting to dat-b (Claude)", file=sys.stderr)
    return "dat-b"


def get_full_model_id(model: str) -> str:
    """Return the full provider/model ID (e.g. 'dat-b/claude-4-strudel')."""
    return f"{get_model_prefix(model)}/{model}"


@lru_cache(maxsize=1)
def get_platform_info() -> tuple[str, bool]:
    system = platform.system()
    is_wsl = False
    if system == "Linux":
        try:
            with open("/proc/version", "r") as f:
                is_wsl = "microsoft" in f.read().lower()
        except Exception:
            pass
    return system, is_wsl


def get_cert_path() -> Path:
    return Path.home() / ".mitmproxy" / "mitmproxy-ca-cert.pem"


def get_shell_name() -> str:
    shell = os.environ.get("SHELL", "")
    if shell:
        return Path(shell).name
    system, _ = get_platform_info()
    return "cmd" if system == "Windows" else "bash"


def build_launch_command(cert_path: Path, port: int, model: str) -> str:
    system, _ = get_platform_info()
    proxy_url = f"http://127.0.0.1:{port}"
    cmd = f"opencode -m {get_full_model_id(model)}"

    if system == "Windows":
        return f'$env:NODE_EXTRA_CA_CERTS="{cert_path}"; $env:HTTPS_PROXY="{proxy_url}"; $env:OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX="128000"; {cmd}'

    env_vars = f'NODE_EXTRA_CA_CERTS="{cert_path}" HTTPS_PROXY="{proxy_url}" OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX=128000'
    if get_shell_name() == "fish":
        return f"env {env_vars} {cmd}"
    return f"{env_vars} {cmd}"


def is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def find_free_port(start: int, max_attempts: int = 20) -> int | None:
    """Scan from *start* upward for a free port. Returns port or None."""
    for offset in range(max_attempts):
        if is_port_free(start + offset):
            return start + offset
    return None


def copy_to_clipboard(text: str) -> bool:
    """Copy text to clipboard. Returns True if successful."""
    system, _ = get_platform_info()
    try:
        if system == "Darwin":
            subprocess.run(["pbcopy"], input=text.encode(), check=True)
            return True
        if system == "Linux":
            try:
                subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(), check=True)
                return True
            except FileNotFoundError:
                try:
                    subprocess.run(["xsel", "--clipboard", "--input"], input=text.encode(), check=True)
                    return True
                except FileNotFoundError:
                    return False
        if system == "Windows":
            subprocess.run(["clip"], input=text.encode(), check=True, shell=True)
            return True
    except Exception:
        pass
    return False


def list_traces(log_dir: Path) -> None:
    """Print a table of captured trace files."""
    files = sorted(log_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        print("No trace files found in logs/")
        return

    rows: list[tuple[str, ...]] = []
    for f in files:
        try:
            data = orjson.loads(f.read_bytes())
            session = data.get("session", {})
            summary = data.get("summary", {})
            tokens = summary.get("tokens", {})
            date = session.get("started_at", "?")
            model = data.get("proxy", {}).get("target_model", "?")
            turns = str(summary.get("total_turns", 0))
            tok = f"{tokens.get('total_input', 0) + tokens.get('total_output', 0):,}"
            rows.append((date, model, turns, tok, f.name))
        except Exception:
            rows.append(("?", "?", "?", "?", f.name))

    headers = ("Date", "Model", "Turns", "Tokens", "File")
    widths = [max(len(h), max(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)

    print(fmt.format(*headers))
    print(fmt.format(*("-" * w for w in widths)))
    for row in rows:
        print(fmt.format(*row))
