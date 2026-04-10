"""Open Code Conversation Logger - captures conversations with latency metrics."""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

import orjson

SAVE_EVERY_TURNS = 5
SAVE_EVERY_SECS = 5.0

# Supported API hosts for Open Code
OPENCODE_API_HOSTS = ("dataannotation.tech",)

# API path patterns and format constants
ANTHROPIC_PATH = "/v1/messages"
OPENAI_PATH = "/v1/responses"
FMT_ANTHROPIC = "anthropic"
FMT_OPENAI = "openai"


def _detect_api_format(path: str) -> Optional[str]:
    """Detect API format from request path, or None if not a supported endpoint."""
    if ANTHROPIC_PATH in path:
        return FMT_ANTHROPIC
    if OPENAI_PATH in path:
        return FMT_OPENAI
    return None


def _iter_sse_data(text: str) -> Iterator[str]:
    data_parts: list[str] = []
    for line in text.splitlines():
        if line == "":
            if data_parts:
                yield "\n".join(data_parts)
                data_parts = []
            continue
        if line.startswith("data:"):
            data_parts.append(line[5:].lstrip())
    if data_parts:
        yield "\n".join(data_parts)


class TurnMetrics:
    __slots__ = (
        'turn_id', 'timestamp', 'model', 'request_id', 'message_id',
        'messages_count', 'user_message', 'system_prompt', 'request_size_bytes',
        'max_tokens', 'thinking_budget_tokens', 'thinking_type', 'thinking_effort', 'tools_count',
        'request_start', 'first_byte', 'stream_end', 'server_time_ms',
        'input_tokens', 'output_tokens', 'cache_creation_input_tokens',
        'cache_read_input_tokens', 'cache_creation_5m_tokens', 'cache_creation_1h_tokens',
        'ratelimit_input_tokens_limit', 'ratelimit_input_tokens_remaining',
        'ratelimit_requests_limit', 'ratelimit_requests_remaining',
        'thinking_parts', 'text_parts', 'tool_uses', 'stop_reason',
        'http_status', 'response_size_bytes', 'service_tier', 'context_mgmt_edits',
        'total_events', 'first_thinking_idx', 'first_text_idx',
    )

    def __init__(self) -> None:
        self.turn_id = 0
        self.timestamp = ""
        self.model = ""
        self.request_id = ""
        self.message_id = ""

        self.messages_count = 0
        self.user_message = ""
        self.system_prompt = ""
        self.request_size_bytes = 0
        self.max_tokens = 0
        self.thinking_budget_tokens = 0
        self.thinking_type = ""
        self.thinking_effort = ""
        self.tools_count = 0

        self.request_start = 0.0
        self.first_byte: Optional[float] = None
        self.stream_end: Optional[float] = None
        self.server_time_ms = 0

        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_creation_input_tokens = 0
        self.cache_read_input_tokens = 0
        self.cache_creation_5m_tokens = 0
        self.cache_creation_1h_tokens = 0

        self.ratelimit_input_tokens_limit = 0
        self.ratelimit_input_tokens_remaining = 0
        self.ratelimit_requests_limit = 0
        self.ratelimit_requests_remaining = 0

        self.thinking_parts: list[str] = []
        self.text_parts: list[str] = []
        self.tool_uses: list[dict[str, object]] = []
        self.stop_reason = ""
        self.http_status = 0
        self.response_size_bytes = 0
        self.service_tier = ""
        self.context_mgmt_edits: list[dict[str, object]] = []

        self.total_events = 0
        self.first_thinking_idx: Optional[int] = None
        self.first_text_idx: Optional[int] = None

    def to_dict(self) -> dict:
        fb, rs, se = self.first_byte, self.request_start, self.stream_end

        ttfb = round((fb - rs) * 1000, 1) if fb and rs else None
        ttlt = round((se - rs) * 1000, 1) if se and rs else None
        stream_dur = (se - fb) if se and fb else 0

        ttf_thinking = ttf_answer = None
        if self.total_events > 0 and ttfb:
            if self.first_thinking_idx is not None:
                ttf_thinking = round(ttfb + (stream_dur * self.first_thinking_idx / self.total_events * 1000), 1)
            if self.first_text_idx is not None:
                ttf_answer = round(ttfb + (stream_dur * self.first_text_idx / self.total_events * 1000), 1)

        otps = round(self.output_tokens / (ttlt / 1000), 1) if ttlt and ttlt > 0 and self.output_tokens > 0 else None

        return {
            "turn": self.turn_id,
            "timestamp": self.timestamp,
            "request_id": self.request_id,
            "message_id": self.message_id,
            "model": self.model,
            "service_tier": self.service_tier,
            "request": {
                "messages_count": self.messages_count,
                "user_message": self.user_message,
                "system_prompt": self.system_prompt,
                "size_bytes": self.request_size_bytes,
                "max_tokens": self.max_tokens,
                "thinking_budget_tokens": self.thinking_budget_tokens,
                "thinking_type": self.thinking_type,
                "thinking_effort": self.thinking_effort,
                "tools_count": self.tools_count,
            },
            "response": {
                "http_status": self.http_status,
                "thinking": "".join(self.thinking_parts),
                "text": "".join(self.text_parts),
                "tool_uses": self.tool_uses,
                "stop_reason": self.stop_reason,
                "size_bytes": self.response_size_bytes,
                "context_mgmt_edits": self.context_mgmt_edits,
            },
            "tokens": {
                "input": self.input_tokens,
                "output": self.output_tokens,
                "cache_creation": self.cache_creation_input_tokens,
                "cache_read": self.cache_read_input_tokens,
                "cache_creation_5m": self.cache_creation_5m_tokens,
                "cache_creation_1h": self.cache_creation_1h_tokens,
            },
            "latency": {
                "server_time_ms": self.server_time_ms,
                "ttfb_ms": ttfb,
                "ttf_thinking_ms": ttf_thinking,
                "ttf_answer_ms": ttf_answer,
                "ttlt_ms": ttlt,
            },
            "throughput": {"output_tokens_per_sec": otps},
            "rate_limits": {
                "input_tokens_limit": self.ratelimit_input_tokens_limit,
                "input_tokens_remaining": self.ratelimit_input_tokens_remaining,
                "requests_limit": self.ratelimit_requests_limit,
                "requests_remaining": self.ratelimit_requests_remaining,
            },
            "events_count": self.total_events,
        }


def _finalize_tool_use(
    tool_input_parts: list[str],
    current_tool_use: dict[str, object],
    metrics: TurnMetrics,
) -> None:
    """Finalize a tool use block: join input parts, parse JSON, append to metrics."""
    input_str = "".join(tool_input_parts)
    try:
        current_tool_use["input"] = orjson.loads(input_str)
    except Exception:
        current_tool_use["input"] = input_str
    metrics.tool_uses.append(current_tool_use)


class ConversationLog:
    __slots__ = ('log_dir', 'session_id', 'session_start', 'log_file', 'turns', 'turn_counter',
                 'total_input_tokens', 'total_output_tokens', 'total_cache_read',
                 'total_cache_creation', 'total_latency_ms', 'models_used',
                 '_sum_server', '_sum_ttfb', '_sum_ttlt', '_sum_otps',
                 '_sum_ttf_thinking', '_sum_ttf_answer',
                 '_cnt_server', '_cnt_ttfb', '_cnt_ttlt', '_cnt_otps',
                 '_cnt_ttf_thinking', '_cnt_ttf_answer',
                 '_last_save_ts', '_last_save_turn', '_target_model', '_proxy_port',
                 '_db_enricher')

    def __init__(self, log_dir: Path, target_model: str = "", proxy_port: int = 0) -> None:
        self.log_dir = log_dir
        self._target_model = target_model
        self._proxy_port = proxy_port
        self._db_enricher: object = None  # Lazy-loaded module
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.session_id: Optional[str] = None
        self.session_start: Optional[str] = None
        self.log_file: Optional[Path] = None
        self.turns: list[dict] = []
        self.turn_counter = 0

        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cache_read = 0
        self.total_cache_creation = 0
        self.total_latency_ms = 0.0
        self.models_used: set = set()

        self._sum_server = self._sum_ttfb = self._sum_ttlt = self._sum_otps = 0.0
        self._sum_ttf_thinking = self._sum_ttf_answer = 0.0
        self._cnt_server = self._cnt_ttfb = self._cnt_ttlt = self._cnt_otps = 0
        self._cnt_ttf_thinking = self._cnt_ttf_answer = 0
        self._last_save_ts = float('-inf')
        self._last_save_turn = 0

    def update_settings(self, *, target_model: Optional[str] = None, proxy_port: Optional[int] = None) -> None:
        if target_model is not None:
            self._target_model = target_model
        if proxy_port is not None:
            self._proxy_port = proxy_port

    def _init_session(self, request_id: str) -> None:
        if self.session_id:
            return
        self.session_id = request_id[4:12] if request_id.startswith("req_") else (request_id[:8] or "unknown")
        self.session_start = datetime.now().strftime("%Y%m%d_%H%M%S")
        model_tag = f"_{self._target_model}" if self._target_model else ""
        self.log_file = self.log_dir / f"{self.session_id}_{self.session_start}{model_tag}_opencode_conversation.json"

    def add_turn(self, metrics: TurnMetrics) -> tuple[bool, str]:
        self._init_session(metrics.request_id)
        self.turn_counter += 1
        metrics.turn_id = self.turn_counter

        turn_data = metrics.to_dict()
        self.turns.append(turn_data)

        tokens = turn_data["tokens"]
        latency = turn_data["latency"]
        throughput = turn_data["throughput"]

        self.total_input_tokens += tokens["input"]
        self.total_output_tokens += tokens["output"]
        self.total_cache_read += tokens["cache_read"]
        self.total_cache_creation += tokens["cache_creation"]
        self.models_used.add(turn_data["model"])

        if latency["server_time_ms"]:
            self._sum_server += latency["server_time_ms"]
            self._cnt_server += 1
        if latency["ttfb_ms"]:
            self._sum_ttfb += latency["ttfb_ms"]
            self._cnt_ttfb += 1
        if latency["ttf_thinking_ms"]:
            self._sum_ttf_thinking += latency["ttf_thinking_ms"]
            self._cnt_ttf_thinking += 1
        if latency["ttf_answer_ms"]:
            self._sum_ttf_answer += latency["ttf_answer_ms"]
            self._cnt_ttf_answer += 1
        if latency["ttlt_ms"]:
            self._sum_ttlt += latency["ttlt_ms"]
            self._cnt_ttlt += 1
            self.total_latency_ms += latency["ttlt_ms"]
        if throughput["output_tokens_per_sec"]:
            self._sum_otps += throughput["output_tokens_per_sec"]
            self._cnt_otps += 1

        return self._maybe_save()

    def _compute_summary(self) -> dict:
        last_rl = self.turns[-1]["rate_limits"] if self.turns else {}

        return {
            "total_turns": len(self.turns),
            "models_used": sorted(self.models_used),
            "tokens": {
                "total_input": self.total_input_tokens,
                "total_output": self.total_output_tokens,
                "total_cache_read": self.total_cache_read,
                "total_cache_creation": self.total_cache_creation,
            },
            "latency": {
                "avg_server_time_ms": round(self._sum_server / self._cnt_server, 1) if self._cnt_server else 0.0,
                "avg_ttfb_ms": round(self._sum_ttfb / self._cnt_ttfb, 1) if self._cnt_ttfb else 0.0,
                "avg_ttf_thinking_ms": round(self._sum_ttf_thinking / self._cnt_ttf_thinking, 1) if self._cnt_ttf_thinking else 0.0,
                "avg_ttf_answer_ms": round(self._sum_ttf_answer / self._cnt_ttf_answer, 1) if self._cnt_ttf_answer else 0.0,
                "avg_ttlt_ms": round(self._sum_ttlt / self._cnt_ttlt, 1) if self._cnt_ttlt else 0.0,
                "total_ms": round(self.total_latency_ms, 1),
            },
            "throughput": {
                "avg_output_tokens_per_sec": round(self._sum_otps / self._cnt_otps, 1) if self._cnt_otps else 0.0,
            },
            "rate_limits": last_rl,
        }

    def _build_log_data(self) -> dict:
        summary = self._compute_summary()
        proxy_url = f"http://127.0.0.1:{self._proxy_port}" if self._proxy_port else None
        return {
            "session": {
                "id": self.session_id,
                "started_at": self.session_start,
                "exported_at": datetime.now().isoformat(),
            },
            "proxy": {
                "source": "mitmproxy",
                "tool": "mitmdump",
                "target_model": self._target_model,
                "url": proxy_url,
                "api_hosts": list(OPENCODE_API_HOSTS),
                "log_dir": str(self.log_dir),
                "log_file": self.log_file.name if self.log_file else None,
                "save_policy": {
                    "every_turns": SAVE_EVERY_TURNS,
                    "every_seconds": SAVE_EVERY_SECS,
                },
            },
            "summary": summary,
            "turns": self.turns,
        }

    def _load_db_enricher(self) -> object:
        """Lazy-load db_enricher module once."""
        if self._db_enricher is None:
            import importlib
            script_dir = str(self.log_dir.parent)
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            self._db_enricher = importlib.import_module("db_enricher")
        return self._db_enricher

    def _save(self) -> bool:
        if not self.log_file:
            return False
        try:
            data = self._build_log_data()
            if self._target_model:
                try:
                    db_enricher = self._load_db_enricher()
                    data = db_enricher.enrich_proxy_log(data, model=self._target_model)  # type: ignore[attr-defined]
                except Exception as e:
                    data["database"] = {
                        "source": "opencode_sqlite",
                        "status": "error",
                        "error": str(e),
                    }
            self.log_file.write_bytes(orjson.dumps(data, option=orjson.OPT_INDENT_2))
        except Exception as e:
            print(f"[LOG] Save failed: {e}", file=sys.stderr)
            return False
        return True

    def _save_result(self) -> tuple[bool, str]:
        """Run _save and return (success, filename)."""
        if self._save():
            return True, self.log_file.name if self.log_file else ""
        return False, ""

    def _maybe_save(self) -> tuple[bool, str]:
        now = time.monotonic()
        if (
            self.turn_counter - self._last_save_turn >= SAVE_EVERY_TURNS
            or now - self._last_save_ts >= SAVE_EVERY_SECS
        ):
            result = self._save_result()
            if result[0]:
                self._last_save_ts = now
                self._last_save_turn = self.turn_counter
            return result
        return False, ""

    def save(self) -> tuple[bool, str]:
        return self._save_result()

    def get_final_summary(self) -> str:
        if not self.turns:
            return "No conversation data captured."

        summary = self._compute_summary()
        tok = summary["tokens"]
        lat = summary["latency"]

        return "\n".join([
            f"Session: {self.session_id}",
            f"  Turns: {summary['total_turns']}",
            f"  Models: {', '.join(summary['models_used'])}",
            f"  Tokens: {tok['total_input']:,} in / {tok['total_output']:,} out",
            f"  Avg TTFB: {lat['avg_ttfb_ms']:.0f}ms",
            f"  Total time: {lat['total_ms']/1000:.1f}s",
        ])


try:
    from mitmproxy import http, ctx
    from mitmproxy.addonmanager import Loader

    class OpenCodeLatencyAddon:
        __slots__ = ('active_requests', 'conversation_log', '_session_started',
                     '_shutdown_flag', '_target_model', '_proxy_port')

        def __init__(self) -> None:
            self.active_requests: dict[str, TurnMetrics] = {}
            self.conversation_log: Optional[ConversationLog] = None
            self._session_started: bool = False
            self._shutdown_flag: bool = False
            self._target_model: str = ""
            self._proxy_port: int = 0

        def load(self, loader: Loader) -> None:
            loader.add_option(name="latency_log_dir", typespec=str, default="",
                              help="Directory for logging conversations")
            loader.add_option(name="target_model", typespec=str, default="",
                              help="Only capture turns for this model")
            loader.add_option(name="proxy_port", typespec=int, default=0,
                              help="Proxy port for saved metadata")

        def configure(self, updates: set[str]) -> None:
            if "target_model" in updates:
                self._target_model = ctx.options.target_model
                if self.conversation_log:
                    self.conversation_log.update_settings(target_model=self._target_model)
            if "proxy_port" in updates:
                self._proxy_port = ctx.options.proxy_port
                if self.conversation_log:
                    self.conversation_log.update_settings(proxy_port=self._proxy_port)
            if "latency_log_dir" in updates:
                log_dir = ctx.options.latency_log_dir
                if log_dir and not self.conversation_log:
                    self.conversation_log = ConversationLog(
                        Path(log_dir),
                        target_model=self._target_model,
                        proxy_port=self._proxy_port,
                    )

        def done(self) -> None:
            """Called when proxy shuts down (Ctrl+C)."""
            if self._shutdown_flag:
                return
            self._shutdown_flag = True

            if self.conversation_log:
                self.conversation_log.save()
                ctx.log.info(f"[LOG] Final save → {self.conversation_log.log_file}")

            print()
            if self.conversation_log and self.conversation_log.log_file and self.conversation_log.turns:
                print(f"Trace saved to: {self.conversation_log.log_file}")
            else:
                print("No conversation data captured.")

        def error(self, flow: http.HTTPFlow) -> None:
            """Clean up tracking state for failed flows."""
            self.active_requests.pop(flow.id, None)

        def request(self, flow: http.HTTPFlow) -> None:
            req = flow.request
            if not any(host in req.host for host in OPENCODE_API_HOSTS):
                return

            if req.method != "POST":
                return
            if "batch" in req.path or "count" in req.path:
                return

            api_format = _detect_api_format(req.path)
            if not api_format:
                return

            try:
                body = orjson.loads(req.content or b"")
                if not body.get("stream"):
                    return

                # Inject display: "summarized" for adaptive thinking
                thinking = body.get("thinking")
                if isinstance(thinking, dict) and thinking.get("type") == "adaptive" and "display" not in thinking:
                    thinking["display"] = "summarized"
                    flow.request.content = orjson.dumps(body)

                # Filter to target model only
                req_model = body.get("model", "")
                if self._target_model and self._target_model not in req_model:
                    return

                # Responses API uses "input", Messages API uses "messages"
                messages = body.get("messages")
                if messages is None:
                    messages = body.get("input")
                if not messages:
                    return

                # Find the last user message
                last_user = None
                if isinstance(messages, list):
                    for msg in reversed(messages):
                        if isinstance(msg, dict) and msg.get("role") == "user":
                            last_user = msg
                            break
                    if not last_user:
                        return
                elif isinstance(messages, str):
                    # Responses API allows plain string input
                    last_user = {"role": "user", "content": messages}
                else:
                    return

                if not self._session_started:
                    self._session_started = True
                    ctx.log.info(f"Open Code session detected (model: {req_model}, format: {api_format})")

                tools = body.get("tools", [])

                metrics = TurnMetrics()
                metrics.timestamp = datetime.now().isoformat()
                metrics.model = body.get("model", "unknown")
                metrics.request_start = time.perf_counter()
                metrics.messages_count = len(messages) if isinstance(messages, list) else 1
                metrics.request_size_bytes = len(req.content) if req.content else 0
                metrics.tools_count = len(tools)

                if api_format == FMT_ANTHROPIC:
                    thinking = body.get("thinking", {})
                    metrics.max_tokens = body.get("max_tokens", 0)
                    if isinstance(thinking, dict):
                        metrics.thinking_type = thinking.get("type", "")
                        if thinking.get("type") == "adaptive":
                            metrics.thinking_effort = body.get("output_config", {}).get("effort", "")
                            metrics.thinking_budget_tokens = -1  # sentinel: adaptive
                        else:
                            metrics.thinking_budget_tokens = thinking.get("budget_tokens", 0)
                    else:
                        metrics.thinking_budget_tokens = 0
                    system = body.get("system", "")
                    if isinstance(system, list):
                        system = " ".join(b.get("text", "") for b in system if b.get("type") == "text")
                    metrics.system_prompt = str(system)
                else:  # openai responses api
                    metrics.max_tokens = body.get("max_output_tokens", body.get("max_tokens", 0))
                    reasoning = body.get("reasoning", {})
                    if isinstance(reasoning, dict):
                        metrics.thinking_budget_tokens = reasoning.get("budget_tokens", 0)
                    # System/developer instructions in the messages/input array
                    if isinstance(messages, list):
                        sys_msgs = [m.get("content", "") for m in messages
                                    if isinstance(m, dict) and m.get("role") in ("system", "developer")]
                        if sys_msgs:
                            metrics.system_prompt = sys_msgs[0] if isinstance(sys_msgs[0], str) else str(sys_msgs[0])
                    instructions = body.get("instructions", "")
                    if instructions and not metrics.system_prompt:
                        metrics.system_prompt = str(instructions)

                user_content = last_user.get("content", "") if isinstance(last_user, dict) else str(last_user)
                if isinstance(user_content, list):
                    text_parts = []
                    for b in user_content:
                        if isinstance(b, dict):
                            # Handles both Anthropic ("text" type) and OpenAI ("input_text" type)
                            if b.get("type") in ("text", "input_text"):
                                text_parts.append(b.get("text", ""))
                    user_content = " ".join(text_parts)
                metrics.user_message = str(user_content)

                self.active_requests[flow.id] = metrics
                ctx.log.info(f"[TURN] Started: {metrics.model} ({api_format})")

            except Exception as e:
                ctx.log.warn(f"[TURN] Parse error: {e}")

        def responseheaders(self, flow: http.HTTPFlow) -> None:
            metrics = self.active_requests.get(flow.id)
            if not metrics or not flow.response:
                return

            metrics.first_byte = time.perf_counter()
            metrics.http_status = flow.response.status_code
            h = flow.response.headers

            # Direct API uses request-id; proxies may use x-request-id
            metrics.request_id = h.get("request-id", h.get("x-request-id", ""))
            metrics.server_time_ms = int(h.get("x-envoy-upstream-service-time", 0) or 0)

            api_format = _detect_api_format(flow.request.path)
            if api_format == FMT_ANTHROPIC:
                metrics.ratelimit_input_tokens_limit = int(h.get("anthropic-ratelimit-input-tokens-limit", 0) or 0)
                metrics.ratelimit_input_tokens_remaining = int(h.get("anthropic-ratelimit-input-tokens-remaining", 0) or 0)
                metrics.ratelimit_requests_limit = int(h.get("anthropic-ratelimit-requests-limit", 0) or 0)
                metrics.ratelimit_requests_remaining = int(h.get("anthropic-ratelimit-requests-remaining", 0) or 0)
            elif api_format == FMT_OPENAI:
                metrics.ratelimit_input_tokens_limit = int(h.get("x-ratelimit-limit-tokens", 0) or 0)
                metrics.ratelimit_input_tokens_remaining = int(h.get("x-ratelimit-remaining-tokens", 0) or 0)
                metrics.ratelimit_requests_limit = int(h.get("x-ratelimit-limit-requests", 0) or 0)
                metrics.ratelimit_requests_remaining = int(h.get("x-ratelimit-remaining-requests", 0) or 0)

        def response(self, flow: http.HTTPFlow) -> None:
            metrics = self.active_requests.pop(flow.id, None)
            if not metrics or not flow.response or self._shutdown_flag:
                return

            api_format = _detect_api_format(flow.request.path)
            metrics.stream_end = time.perf_counter()
            content = flow.response.content
            if content:
                metrics.response_size_bytes = len(content)
                if api_format == FMT_OPENAI:
                    self._parse_openai_sse(content, metrics)
                else:
                    self._parse_sse(content, metrics)

            if self.conversation_log and (
                metrics.total_events > 0 or metrics.response_size_bytes > 0 or metrics.output_tokens > 0
            ):
                saved, filename = self.conversation_log.add_turn(metrics)
                if saved:
                    ctx.log.info(f"[LOG] Checkpoint saved → {filename}")

        def _parse_sse(self, content: bytes, m: TurnMetrics) -> None:
            try:
                text = content.decode("utf-8", errors="ignore")
            except Exception:
                return

            current_tool_use: Optional[dict[str, object]] = None
            tool_input_parts: list[str] = []

            for data_str in _iter_sse_data(text):
                if not data_str or data_str == "[DONE]":
                    continue

                m.total_events += 1

                try:
                    data = orjson.loads(data_str)
                    etype = data.get("type", "")

                    if etype == "message_start":
                        msg = data.get("message", {})
                        m.message_id = msg.get("id", "")
                        usage = msg.get("usage", {})
                        m.input_tokens = usage.get("input_tokens", 0)
                        m.cache_creation_input_tokens = usage.get("cache_creation_input_tokens", 0)
                        m.cache_read_input_tokens = usage.get("cache_read_input_tokens", 0)
                        m.service_tier = usage.get("service_tier", "")
                        cc = usage.get("cache_creation", {})
                        if isinstance(cc, dict):
                            m.cache_creation_5m_tokens = cc.get("ephemeral_5m_input_tokens", 0)
                            m.cache_creation_1h_tokens = cc.get("ephemeral_1h_input_tokens", 0)

                    elif etype == "content_block_start":
                        cb = data.get("content_block", {})
                        cb_type = cb.get("type", "")
                        if cb_type == "thinking" and m.first_thinking_idx is None:
                            m.first_thinking_idx = m.total_events - 1
                        elif cb_type == "tool_use":
                            current_tool_use = {"name": cb.get("name", ""), "id": cb.get("id", ""), "input": ""}
                            tool_input_parts = []

                    elif etype == "content_block_delta":
                        delta = data.get("delta", {})
                        dtype = delta.get("type", "")
                        if dtype == "thinking_delta":
                            if m.first_thinking_idx is None:
                                m.first_thinking_idx = m.total_events - 1
                            m.thinking_parts.append(delta.get("thinking", ""))
                        elif dtype == "signature_delta":
                            # Adaptive thinking: content is redacted, only signature sent
                            if m.first_thinking_idx is None:
                                m.first_thinking_idx = m.total_events - 1
                        elif dtype == "text_delta":
                            if m.first_text_idx is None:
                                m.first_text_idx = m.total_events - 1
                            m.text_parts.append(delta.get("text", ""))
                        elif dtype == "input_json_delta" and current_tool_use is not None:
                            tool_input_parts.append(delta.get("partial_json", ""))

                    elif etype == "content_block_stop":
                        if current_tool_use is not None:
                            _finalize_tool_use(tool_input_parts, current_tool_use, m)
                            current_tool_use = None
                            tool_input_parts = []

                    elif etype == "message_delta":
                        delta = data.get("delta", {})
                        if "stop_reason" in delta:
                            m.stop_reason = delta["stop_reason"]
                        # Final token counts (proxies may send real values here; overrides message_start if present)
                        usage = data.get("usage", {})
                        if "output_tokens" in usage:
                            m.output_tokens = usage["output_tokens"]
                        if "input_tokens" in usage:
                            m.input_tokens = usage["input_tokens"]
                        if "cache_creation_input_tokens" in usage:
                            m.cache_creation_input_tokens = usage["cache_creation_input_tokens"]
                        if "cache_read_input_tokens" in usage:
                            m.cache_read_input_tokens = usage["cache_read_input_tokens"]
                        ctx_mgmt = data.get("context_management", {})
                        if ctx_mgmt.get("applied_edits"):
                            m.context_mgmt_edits = ctx_mgmt["applied_edits"]

                except Exception:
                    pass

        def _parse_openai_sse(self, content: bytes, m: TurnMetrics) -> None:
            """Parse OpenAI Responses API SSE stream."""
            try:
                text = content.decode("utf-8", errors="ignore")
            except Exception:
                return

            current_tool_use: Optional[dict[str, object]] = None
            tool_input_parts: list[str] = []

            for data_str in _iter_sse_data(text):
                if not data_str or data_str == "[DONE]":
                    continue

                m.total_events += 1

                try:
                    data = orjson.loads(data_str)
                    etype = data.get("type", "")

                    if etype == "response.created":
                        resp = data.get("response", data)
                        m.message_id = resp.get("id", "")

                    elif etype == "response.output_text.delta":
                        if m.first_text_idx is None:
                            m.first_text_idx = m.total_events - 1
                        m.text_parts.append(data.get("delta", ""))

                    elif etype == "response.reasoning_summary_text.delta":
                        if m.first_thinking_idx is None:
                            m.first_thinking_idx = m.total_events - 1
                        m.thinking_parts.append(data.get("delta", ""))

                    elif etype == "response.function_call_arguments.delta":
                        tool_input_parts.append(data.get("delta", ""))

                    elif etype == "response.output_item.added":
                        item = data.get("item", {})
                        if item.get("type") == "function_call":
                            current_tool_use = {
                                "name": item.get("name", ""),
                                "id": item.get("call_id", item.get("id", "")),
                                "input": "",
                            }
                            tool_input_parts = []

                    elif etype == "response.output_item.done":
                        item = data.get("item", {})
                        if item.get("type") == "function_call" and current_tool_use is not None:
                            _finalize_tool_use(tool_input_parts, current_tool_use, m)
                            current_tool_use = None
                            tool_input_parts = []

                    elif etype == "response.completed":
                        resp = data.get("response", data)
                        m.stop_reason = resp.get("status", "")
                        m.service_tier = resp.get("service_tier", "")
                        usage = resp.get("usage", {})
                        if "input_tokens" in usage:
                            m.input_tokens = usage["input_tokens"]
                        if "output_tokens" in usage:
                            m.output_tokens = usage["output_tokens"]
                        # OpenAI-specific token breakdown
                        input_detail = usage.get("input_tokens_details", {})
                        if isinstance(input_detail, dict):
                            m.cache_read_input_tokens = input_detail.get("cached_tokens", 0)
                        # reasoning_tokens in output_tokens_details is already included
                        # in output_tokens — don't overwrite thinking_budget_tokens with it

                except Exception:
                    pass

    addons = [OpenCodeLatencyAddon()]

except ImportError:
    addons = []
