"""Open Code Conversation Logger - captures Open Code conversations via MITM proxy."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from cli_utils import (
    build_launch_command,
    copy_to_clipboard,
    find_free_port,
    get_cert_path,
    get_full_model_id,
    get_platform_info,
    list_traces,
)


def main():
    parser = argparse.ArgumentParser(
        description="Open Code Conversation Logger - captures conversations with latency metrics",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --model claude-4-strudel
  python main.py --model gpt-5.4 -p 8081
  python main.py --list
  python main.py --view logs/abc12345_20260410_claude-4-strudel_opencode_conversation.json
"""
    )
    parser.add_argument("--version", "-v", action="version", version="opencode-conversation-logger v1.1.0")

    parser.add_argument("--model", "-m", help="Model name (e.g., claude-4-strudel, gpt-5.4)")
    parser.add_argument("--port", "-p", type=int, default=8080, help="Proxy port (default: 8080)")
    parser.add_argument("--list", "-l", action="store_true", help="List captured trace files")
    parser.add_argument("--view", metavar="LOG_FILE", help="View a trace file in the browser")
    args = parser.parse_args()

    script_dir = Path(__file__).parent.resolve()

    # --list / --view modes don't need --model or proxy setup
    if args.list:
        list_traces(script_dir / "logs")
        sys.exit(0)

    if args.view:
        from viewer import view_trace
        view_trace(args.view)
        sys.exit(0)

    # Capture mode: --model is required
    if not args.model:
        parser.error("--model is required for capture mode")

    script_path = script_dir / "opencode_proxy_logger.py"
    if not script_path.exists():
        print(f"ERROR: opencode_proxy_logger.py not found in {script_dir}")
        sys.exit(1)

    port = find_free_port(args.port)
    if port is None:
        print(f"ERROR: No free port found in range {args.port}-{args.port + 19}.")
        sys.exit(1)
    if port != args.port:
        print(f"NOTE: Port {args.port} is in use, using {port} instead.")
    args.port = port

    cert_path = get_cert_path()
    if not cert_path.exists():
        print("ERROR: mitmproxy certificate not found.")
        print("Run 'mitmproxy' once to generate certificates, then try again.")
        sys.exit(1)

    log_dir = script_dir / "logs"
    log_dir.mkdir(exist_ok=True)

    system, is_wsl = get_platform_info()
    platform_str = f"{system}" + (" (WSL)" if is_wsl else "")

    full_model_id = get_full_model_id(args.model)
    launch_cmd = build_launch_command(cert_path, args.port, args.model)

    copied = copy_to_clipboard(launch_cmd)
    clipboard_msg = "(copied to clipboard)" if copied else "(copy the command below)"

    sep = "=" * 70
    print(f"""
{sep}
  OPEN CODE CONVERSATION LOGGER
{sep}
  Platform:  {platform_str}
  Model:     {full_model_id}
  Proxy:     http://127.0.0.1:{args.port}
  Logs:      {log_dir}
{sep}

  Run this in your project directory {clipboard_msg}:

  {launch_cmd}

{sep}
  Waiting for Open Code to connect...
  When done: exit CLI first, then Ctrl+C here to save.
{sep}
""")

    mitmdump_cmd = shutil.which("mitmdump")
    if not mitmdump_cmd:
        print("ERROR: mitmdump not found. Install mitmproxy: pip install mitmproxy")
        sys.exit(1)

    proc = subprocess.Popen([
        mitmdump_cmd, "-p", str(args.port),
        "-s", str(script_path),
        "--set", f"latency_log_dir={log_dir}",
        "--set", f"target_model={args.model}",
        "--set", f"proxy_port={args.port}",
        "--ssl-insecure",
    ])

    try:
        proc.wait()
    except KeyboardInterrupt:
        print("\n\nSaving trace (waiting for DB enrichment)...")
        proc.wait()

    print("\nProxy stopped.")


if __name__ == "__main__":
    main()
