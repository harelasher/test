"""Trace viewer — renders a conversation JSON log in the browser."""

from __future__ import annotations

import sys
import tempfile
import webbrowser
from pathlib import Path

import orjson

_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trace Viewer</title>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}

:root{
  --bg-primary:#f5f6f8;--bg-surface:#ffffff;--bg-surface-hover:#f0f1f4;--bg-inset:#ecedf2;
  --border-default:#d8dae2;--border-muted:#e4e6ec;
  --text-primary:#181b24;--text-secondary:#555b6e;--text-muted:#878ea0;
  --accent-blue:#2563eb;--accent-purple:#7c3aed;--accent-amber:#d97706;--accent-green:#059669;
  --user-bg:#eef2ff;--assistant-bg:#faf9ff;--thinking-bg:#f5f3ff;--tool-bg:#fffbf0;
  --code-bg:#1e1e2e;--code-text:#cdd6f4;
  --shadow-sm:0 1px 2px rgba(0,0,0,.05);--shadow-md:0 2px 8px rgba(0,0,0,.08);
  --radius-sm:4px;--radius-md:6px;--radius-lg:8px;
  --font-sans:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif;
  --font-mono:"JetBrains Mono","SF Mono","Fira Code",Menlo,Consolas,monospace;
  color-scheme:light;
}

@media(prefers-color-scheme:dark){:root{
  --bg-primary:#0d0d12;--bg-surface:#16161e;--bg-surface-hover:#1f1f2a;--bg-inset:#111116;
  --border-default:#2b2b38;--border-muted:#232330;
  --text-primary:#e4e6eb;--text-secondary:#9ea5b4;--text-muted:#6c7385;
  --accent-blue:#60a5fa;--accent-purple:#a78bfa;--accent-amber:#fbbf24;--accent-green:#34d399;
  --user-bg:#111827;--assistant-bg:#141220;--thinking-bg:#1a1530;--tool-bg:#1a1508;
  --code-bg:#0d0d14;--code-text:#cdd6f4;
  --shadow-sm:0 1px 2px rgba(0,0,0,.25);--shadow-md:0 2px 8px rgba(0,0,0,.35);
  color-scheme:dark;
}}

html,body{height:100%;font-family:var(--font-sans);font-size:13px;line-height:1.5;
  color:var(--text-primary);background:var(--bg-primary);
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}

::-webkit-scrollbar{width:6px;height:6px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--border-default);border-radius:3px}
::-webkit-scrollbar-thumb:hover{background:var(--text-muted)}
::selection{background:var(--accent-blue);color:white}
code,pre{font-family:var(--font-mono);font-size:12px}
pre{white-space:pre-wrap;word-wrap:break-word}
button{font:inherit;color:inherit;background:none;border:none;cursor:pointer}

/* Layout */
.container{max-width:820px;margin:0 auto;padding:20px 24px 60px}

/* Header */
.page-header{margin-bottom:24px}
.page-title{font-size:15px;font-weight:600;color:var(--text-primary);margin-bottom:2px}
.page-meta{font-size:12px;color:var(--text-muted);display:flex;gap:12px;flex-wrap:wrap}
.page-meta span{white-space:nowrap}

/* Summary cards */
.summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-bottom:28px}
.card{background:var(--bg-surface);border:1px solid var(--border-muted);border-radius:var(--radius-md);
  padding:10px 12px;box-shadow:var(--shadow-sm)}
.card-label{font-size:10px;font-weight:500;color:var(--text-muted);text-transform:uppercase;letter-spacing:.5px}
.card-value{font-size:16px;font-weight:600;color:var(--text-primary);margin-top:1px;font-variant-numeric:tabular-nums}

/* Turn divider */
.turn-divider{display:flex;align-items:center;gap:10px;margin:20px 0 12px;font-size:11px;
  font-weight:600;color:var(--text-muted);text-transform:uppercase;letter-spacing:.5px}
.turn-divider::after{content:'';flex:1;height:1px;background:var(--border-muted)}
.turn-stats{font-weight:400;font-family:var(--font-mono);font-size:10px;letter-spacing:0;
  text-transform:none;color:var(--text-muted);display:flex;gap:10px}

/* Messages */
.message{border-left:3px solid;padding:12px 18px;border-radius:0 var(--radius-md) var(--radius-md) 0;margin-bottom:2px}
.message-user{border-left-color:var(--accent-blue);background:var(--user-bg)}
.message-assistant{border-left-color:var(--accent-purple);background:var(--assistant-bg)}

.msg-header{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.role-icon{width:20px;height:20px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  font-size:10px;font-weight:700;color:white;flex-shrink:0;line-height:1}
.role-icon-user{background:var(--accent-blue)}
.role-icon-asst{background:var(--accent-purple)}
.role-label{font-size:12px;font-weight:600;letter-spacing:.01em}
.role-label-user{color:var(--accent-blue)}
.role-label-asst{color:var(--accent-purple)}
.msg-meta{margin-left:auto;display:flex;gap:8px;align-items:center}
.msg-tokens{font-size:10px;color:var(--text-muted);font-family:var(--font-mono);white-space:nowrap}

.msg-body{font-size:13px;line-height:1.7;color:var(--text-primary);word-wrap:break-word;white-space:pre-wrap}

/* Thinking block */
.thinking-block{border-left:2px solid var(--accent-purple);background:var(--thinking-bg);
  border-radius:0 var(--radius-sm) var(--radius-sm) 0;margin:6px 0 6px 0}
.thinking-header{display:flex;align-items:center;gap:6px;padding:5px 10px;width:100%;
  text-align:left;font-size:11px;font-weight:600;color:var(--accent-purple);
  border-radius:0 var(--radius-sm) var(--radius-sm) 0;transition:background .1s}
.thinking-header:hover{background:var(--bg-surface-hover)}
.thinking-chars{font-weight:400;color:var(--text-muted);font-family:var(--font-mono);font-size:10px}
.thinking-content{padding:8px 14px 10px;font-size:12px;font-style:italic;color:var(--text-secondary);
  white-space:pre-wrap;word-wrap:break-word;line-height:1.65;border-top:1px solid var(--border-muted);
  display:none;max-height:500px;overflow-y:auto}
.thinking-content.open{display:block}

/* Tool block */
.tool-block{border-left:2px solid var(--accent-amber);background:var(--tool-bg);
  border-radius:0 var(--radius-sm) var(--radius-sm) 0;margin:4px 0}
.tool-header{display:flex;align-items:center;gap:6px;padding:5px 10px;width:100%;
  text-align:left;font-size:11px;color:var(--text-secondary);min-width:0;
  border-radius:0 var(--radius-sm) var(--radius-sm) 0;transition:background .1s}
.tool-header:hover{background:var(--bg-surface-hover);color:var(--text-primary)}
.tool-label{font-family:var(--font-mono);font-weight:500;font-size:11px;color:var(--accent-amber);
  white-space:nowrap;flex-shrink:0}
.tool-content{padding:8px 14px 10px;font-family:var(--font-mono);font-size:11px;color:var(--text-secondary);
  line-height:1.5;overflow-x:auto;border-top:1px solid var(--border-muted);
  display:none;max-height:400px;overflow-y:auto}
.tool-content.open{display:block}

/* Chevron */
.chev{display:inline-block;font-size:9px;transition:transform .15s;color:var(--text-muted);flex-shrink:0}
.chev.open{transform:rotate(90deg)}

/* Empty state */
.empty{padding:12px 18px;color:var(--text-muted);font-style:italic;font-size:12px}
</style>
</head>
<body>
<div class="container" id="app"></div>
<script>
var DATA = JSON.parse(__TRACE_DATA__);

function esc(s){
  if(!s)return'';
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function fmt(n){return n==null?'\u2013':Number(n).toLocaleString()}
function toggle(id){
  var el=document.getElementById(id);if(!el)return;
  el.classList.toggle('open');
  var c=document.getElementById(id+'-chev');if(c)c.classList.toggle('open');
}

function render(){
  var s=DATA.session||{}, sm=DATA.summary||{}, tok=sm.tokens||{}, lat=sm.latency||{},
      tp=sm.throughput||{}, px=DATA.proxy||{}, turns=DATA.turns||[];

  var h='<div class="page-header">';
  h+='<div class="page-title">'+esc(px.target_model||'Trace Viewer')+'</div>';
  h+='<div class="page-meta">';
  h+='<span>Session '+esc(s.id||'')+'</span>';
  h+='<span>'+esc(s.started_at||'')+'</span>';
  h+='<span>'+turns.length+' turns</span>';
  h+='</div></div>';

  h+='<div class="summary">';
  h+=card('Input Tokens',fmt(tok.total_input));
  h+=card('Output Tokens',fmt(tok.total_output));
  h+=card('Cache Read',fmt(tok.total_cache_read));
  h+=card('Avg TTFB',(lat.avg_ttfb_ms||0)+' ms');
  h+=card('Avg Throughput',(tp.avg_output_tokens_per_sec||0)+' tok/s');
  h+=card('Total Time',((lat.total_ms||0)/1000).toFixed(1)+' s');
  h+='</div>';

  for(var i=0;i<turns.length;i++) h+=renderTurn(turns[i],i);

  document.getElementById('app').innerHTML=h;
}

function card(l,v){
  return'<div class="card"><div class="card-label">'+esc(l)+'</div><div class="card-value">'+esc(String(v))+'</div></div>';
}

function renderTurn(t,i){
  var lat=t.latency||{}, tok=t.tokens||{}, tp=t.throughput||{}, req=t.request||{}, res=t.response||{};

  // Turn divider
  var h='<div class="turn-divider">Turn '+t.turn;
  h+='<span class="turn-stats">';
  if(tok.input) h+='<span>'+fmt(tok.input)+' in</span>';
  if(tok.output) h+='<span>'+fmt(tok.output)+' out</span>';
  if(lat.ttfb_ms) h+='<span>TTFB '+lat.ttfb_ms+'ms</span>';
  if(lat.ttlt_ms) h+='<span>TTLT '+lat.ttlt_ms+'ms</span>';
  if(tp.output_tokens_per_sec) h+='<span>'+tp.output_tokens_per_sec+' tok/s</span>';
  h+='</span></div>';

  // User message
  var um=req.user_message||'';
  if(um){
    h+='<div class="message message-user"><div class="msg-header">';
    h+='<span class="role-icon role-icon-user">U</span>';
    h+='<span class="role-label role-label-user">User</span>';
    if(req.tools_count) h+='<span class="msg-tokens">'+req.tools_count+' tools</span>';
    h+='</div><div class="msg-body">'+esc(um)+'</div></div>';
  }

  // Assistant message
  var thinking=res.thinking||'', text=res.text||'', tools=res.tool_uses||[];
  if(thinking||text||tools.length){
    h+='<div class="message message-assistant"><div class="msg-header">';
    h+='<span class="role-icon role-icon-asst">A</span>';
    h+='<span class="role-label role-label-asst">Assistant</span>';
    h+='<div class="msg-meta">';
    if(tok.output) h+='<span class="msg-tokens">'+fmt(tok.output)+' tokens</span>';
    h+='</div></div>';

    // Thinking
    if(thinking){
      var tid='t'+i;
      h+='<div class="thinking-block">';
      h+='<button class="thinking-header" onclick="toggle(\''+tid+'\')">';
      h+='<span class="chev" id="'+tid+'-chev">&#9656;</span> Thinking';
      h+=' <span class="thinking-chars">'+thinking.length.toLocaleString()+' chars</span>';
      h+='</button>';
      h+='<div class="thinking-content" id="'+tid+'">'+esc(thinking)+'</div>';
      h+='</div>';
    }

    // Text
    if(text) h+='<div class="msg-body">'+esc(text)+'</div>';

    // Tool uses
    for(var j=0;j<tools.length;j++){
      var tu=tools[j], uid='u'+i+'_'+j;
      h+='<div class="tool-block">';
      h+='<button class="tool-header" onclick="toggle(\''+uid+'\')">';
      h+='<span class="chev" id="'+uid+'-chev">&#9656;</span>';
      h+='<span class="tool-label">'+esc(tu.name||'tool')+'</span>';
      h+='</button>';
      h+='<pre class="tool-content" id="'+uid+'">'+esc(JSON.stringify(tu.input,null,2))+'</pre>';
      h+='</div>';
    }

    h+='</div>';
  } else {
    h+='<div class="empty">No response content</div>';
  }

  return h;
}

render();
</script>
</body>
</html>"""


def view_trace(json_path: str) -> None:
    """Open a trace JSON file in the browser."""
    path = Path(json_path)
    if not path.exists():
        print(f"ERROR: File not found: {json_path}")
        sys.exit(1)

    raw = path.read_bytes()
    try:
        orjson.loads(raw)
    except orjson.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON in {json_path}: {e}")
        sys.exit(1)

    # Escape for embedding inside JS template literal within a <script> block
    json_str = (
        raw.decode("utf-8")
        .replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("${", "\\${")
        .replace("</script>", "<\\/script>")
    )
    html = _HTML_TEMPLATE.replace("__TRACE_DATA__", "`" + json_str + "`")

    tmp_dir = Path(tempfile.mkdtemp(prefix="trace-viewer-"))
    tmp_file = tmp_dir / f"{path.stem}.html"
    tmp_file.write_text(html, encoding="utf-8")

    print(f"Opening: {tmp_file}")
    webbrowser.open(tmp_file.as_uri())
