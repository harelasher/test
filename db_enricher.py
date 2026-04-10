"""Extract the most recent OpenCode conversation from the SQLite DB.

OpenCode stores session/message/part data in ~/.local/share/opencode/opencode.db.
When the proxy shuts down, we grab the most recent session for the target model
and append it to the log as a separate 'database_capture' section alongside
the proxy's 'turns'.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

import orjson

DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def get_db_path() -> Optional[Path]:
    if DEFAULT_DB_PATH.exists():
        return DEFAULT_DB_PATH
    return None


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def get_latest_session(model: str, db_path: Optional[Path] = None) -> Optional[dict]:
    """Get the most recent DB session that used the given model.

    Finds the newest session where at least one assistant message used
    the target model, then returns the full session with all messages/parts.
    """
    db_path = db_path or get_db_path()
    if not db_path or not db_path.exists():
        return None

    conn = _connect(db_path)
    try:
        # Find most recent session with an assistant message using this model
        row = conn.execute(
            "SELECT DISTINCT s.id "
            "FROM session s "
            "JOIN message m ON m.session_id = s.id "
            "WHERE json_extract(m.data, '$.modelID') = ? "
            "ORDER BY s.time_created DESC LIMIT 1",
            (model,),
        ).fetchone()

        if not row:
            return None

        session_id = row["id"]
        session = conn.execute(
            "SELECT * FROM session WHERE id = ?", (session_id,)
        ).fetchone()
        if not session:
            return None
        sd = dict(session)

        messages = conn.execute(
            "SELECT id, data, time_created, time_updated "
            "FROM message WHERE session_id = ? ORDER BY time_created",
            (session_id,),
        ).fetchall()

        parts = conn.execute(
            "SELECT id, message_id, data, time_created "
            "FROM part WHERE session_id = ? ORDER BY time_created",
            (session_id,),
        ).fetchall()

        # Group parts by message
        parts_by_msg: dict[str, list[dict]] = {}
        for p in parts:
            pd = orjson.loads(p["data"])
            pd["_part_id"] = p["id"]
            parts_by_msg.setdefault(p["message_id"], []).append(pd)

        # Build messages list
        result_messages = []
        for m in messages:
            md = orjson.loads(m["data"])
            md["_message_id"] = m["id"]
            md["_parts"] = parts_by_msg.get(m["id"], [])
            result_messages.append(md)

        return {
            "session": {
                "id": sd["id"],
                "title": sd["title"],
                "slug": sd.get("slug", ""),
                "directory": sd["directory"],
                "version": sd.get("version", ""),
                "time_created": sd["time_created"],
                "time_updated": sd["time_updated"],
            },
            "messages": result_messages,
        }
    finally:
        conn.close()


def enrich_proxy_log(proxy_log: dict, model: str = "", db_path: Optional[Path] = None) -> dict:
    """Append the DB session as a separate 'database_capture' section.

    Grabs the most recent OpenCode session for the target model and dumps
    it alongside the proxy capture. No turn-matching — just two parallel
    views of the same conversation.
    """
    metadata = {
        "source": "opencode_sqlite",
        "captured_at": datetime.now().isoformat(),
        "model_filter": model,
        "path": None,
        "status": "skipped_no_model",
    }
    if not model:
        proxy_log["database"] = metadata
        return proxy_log

    db_path = db_path or get_db_path()
    metadata["path"] = str(db_path) if db_path else None
    if not db_path or not db_path.exists():
        metadata["status"] = "missing_db"
        proxy_log["database"] = metadata
        return proxy_log

    session_data = get_latest_session(model, db_path)
    if not session_data:
        metadata["status"] = "not_found"
        proxy_log["database"] = metadata
        return proxy_log

    metadata["status"] = "captured"
    proxy_log["database"] = metadata
    proxy_log["database_capture"] = session_data
    return proxy_log
