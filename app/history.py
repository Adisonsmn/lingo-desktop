"""SQLite history, also used as a cache for identical requests."""
import hashlib
import json
import sqlite3
import threading
import time


class History:
    def __init__(self, path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,          -- translate | grammar
                cache_key TEXT NOT NULL,
                source TEXT NOT NULL,
                result TEXT NOT NULL,        -- JSON payload shown in the UI
                created REAL NOT NULL
            )""")
        self._db.execute("CREATE INDEX IF NOT EXISTS ix_cache ON history(cache_key)")
        self._db.commit()

    @staticmethod
    def key(*parts) -> str:
        return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()

    def lookup(self, cache_key: str):
        with self._lock:
            row = self._db.execute(
                "SELECT result FROM history WHERE cache_key=? ORDER BY id DESC LIMIT 1", (cache_key,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def add(self, kind: str, cache_key: str, source: str, result: dict):
        with self._lock:
            # Keep one row per identical request: move it to the top.
            self._db.execute("DELETE FROM history WHERE cache_key=?", (cache_key,))
            self._db.execute(
                "INSERT INTO history(kind, cache_key, source, result, created) VALUES (?,?,?,?,?)",
                (kind, cache_key, source, json.dumps(result, ensure_ascii=False), time.time()),
            )
            self._db.commit()

    def list(self, query: str = "", kind: str = "all", limit: int = 200):
        sql = "SELECT id, kind, source, result, created FROM history WHERE 1=1"
        args = []
        if kind in ("translate", "grammar"):
            sql += " AND kind=?"
            args.append(kind)
        if query:
            sql += " AND (source LIKE ? OR result LIKE ?)"
            args += [f"%{query}%"] * 2
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [
            {"id": r[0], "kind": r[1], "source": r[2], "result": json.loads(r[3]), "created": r[4]}
            for r in rows
        ]

    def delete(self, item_id: int):
        with self._lock:
            self._db.execute("DELETE FROM history WHERE id=?", (item_id,))
            self._db.commit()

    def clear(self):
        with self._lock:
            self._db.execute("DELETE FROM history")
            self._db.commit()
