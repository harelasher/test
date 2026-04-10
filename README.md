# OpenCode Conversation Logger

MITM proxy that captures OpenCode conversations with latency metrics, token tracking, and throughput data. Supports both **Anthropic Messages API** (Claude models) and **OpenAI Responses API** (GPT models).

**Follow the project instructions for setup and usage.** This README is a quick reference only.

## Quick Reference

```bash
# Start the trace extractor (from this directory)
uv run python main.py --model claude-4-strudel
uv run python main.py --model gpt-5.4

# List captured traces
uv run python main.py --list

# View a trace in the browser
uv run python main.py --view logs/<trace-file>.json

# Options
--model, -m    Model name (required for capture mode)
--port, -p     Proxy port (default: 8080, auto-finds next free port)
--list, -l     List captured trace files
--view FILE    View a trace file in the browser
--version, -v  Show version
```

The `--model` flag takes the bare model name. The provider prefix (`dat-a/` for GPT, `dat-b/` for Claude) is added automatically.

## Output

Each session produces a JSON file in `logs/` containing:

- **summary** — aggregated token counts, average latencies, throughput
- **turns** — per-turn detail:
  - Request: user message, system prompt, message count, tools available
  - Response: text, thinking/reasoning, tool uses (with parsed inputs), stop reason
  - Tokens: input, output, cache read, cache creation
  - Latency: TTFB, time-to-first-thinking, time-to-first-answer, total latency
  - Throughput: output tokens/sec
  - Rate limits
- **database_capture** — OpenCode's SQLite session data appended alongside the proxy capture

## Files

| File | Purpose |
|------|---------|
| `main.py` | CLI entrypoint — validates environment, starts mitmdump |
| `cli_utils.py` | Model prefix routing, launch command builder, clipboard, platform detection |
| `opencode_proxy_logger.py` | mitmproxy addon — SSE parsing for Anthropic + OpenAI, metrics, conversation log |
| `viewer.py` | Trace viewer — renders conversation JSON as a self-contained HTML page in the browser |
| `db_enricher.py` | Extracts session data from OpenCode's SQLite DB |
| `pyproject.toml` | Dependencies: mitmproxy, orjson |
