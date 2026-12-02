"""Dialeto SQLite (ficheiro local)."""
from __future__ import annotations

import re
from typing import Optional

from ..model import Column, ForeignKey, Table
from .base import Dialect, DialectError


class SQLiteDialect(Dialect):
    name = "sqlite"
    label = "SQLite"
    param_style = "qmark"
    driver_module = None          # embutido no Python
    driver_hint = "SQLite é nativo do Python (módulo sqlite3)."
    fields = [("database", "Ficheiro do banco (.db/.sqlite)", "file")]
    defaults = dict(database="")

    def connect(self):
        import sqlite3
        path = str(self.params.get("database", "")).strip()
        if not path:
            raise DialectError("Informe o ficheiro do banco SQLite.")
        try:
            conn = sqlite3.connect(path, timeout=30, isolation_level=None)
            conn.execute("PRAGMA foreign_keys=ON")
            return conn
        except Exception as exc:
            raise DialectError(f"Falha ao abrir SQLite '{path}': {exc}") from exc

    def describe_connection(self, conn) -> str:
        cur = conn.cursor()
        cur.execute("select sqlite_version()")
        v = cur.fetchone()[0]
        return f"SQLite {v} · {self.params.get('database')}"

    def list_tables(self, conn, schema: Optional[str] = None) -> list[Table]:
        cur = conn.cursor()
        cur.execute("""select name, type from sqlite_master
                       where type in ('table','view') and name not like 'sqlite_%'
                       order by name""")
        return [Table(name=r[0], kind="view" if r[1] == "view" else "table") for r in cur.fetchall()]

    def describe_table(self, conn, table: Table) -> Table:
        cur = conn.cursor()
        cols: list[Column] = []
        try:
            cur.execute(f"PRAGMA table_xinfo({self.quote(table.name)})")
            rows = cur.fetchall()
        except Exception:
            cur.execute(f"PRAGMA table_info({self.quote(table.name)})")
            rows = [(r[0], r[1], r[2], r[3], r[4], r[5], 0) for r in cur.fetchall()]
        for cid, name, ctype, notnull, dflt, pk, hidden in rows:
            kind, tname, length = self._classify(ctype)
            cols.append(Column(name=name, type_name=tname or (ctype or "TEXT"), kind=kind,
                               length=length, nullable=(not notnull),
                               computed=(hidden in (2, 3)),
                               identity=(pk == 1 and "INT" in (ctype or "").upper()),
                               position=cid))
        table.columns = cols
        table.pk = [c.name for c in cols if c.identity]
        cur.execute(f"PRAGMA foreign_key_list({self.quote(table.name)})")
        fks: dict[int, ForeignKey] = {}
        for row in cur.fetchall():
            fid, seq, parent, frm, to, on_update, on_delete, match = row[:8]
            fk = fks.setdefault(fid, ForeignKey(f"fk_{table.name}_{fid}", [], parent, []))
            fk.columns.append(frm)
            fk.ref_columns.append(to or "")
        table.fks = list(fks.values())
        return table

    @staticmethod
    def _classify(ctype: str):
        t = (ctype or "").upper()
        m = re.search(r"\((\d+)", t)
        length = int(m.group(1)) if m else None
        if "INT" in t:
            return "int", "INTEGER", None
        if any(k in t for k in ("REAL", "FLOA", "DOUB")):
            return "float", "REAL", None
        if "BLOB" in t:
            return "blob", "BLOB", None
        if "BOOL" in t:
            return "bool", "INTEGER", None
        if "DATE" in t and "TIME" not in t:
            return "date", "TEXT", None
        if "TIME" in t:
            return "timestamp", "TEXT", None
        if "DEC" in t or "NUM" in t:
            return "decimal", "NUMERIC", None
        if any(k in t for k in ("CHAR", "TEXT", "CLOB")):
            return "text", "TEXT", length
        return "text", "TEXT", length

    def adapt_value(self, col, value):
        import datetime as _dt
        from decimal import Decimal
        value = super().adapt_value(col, value)
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
            return value.isoformat(sep=" ") if isinstance(value, _dt.datetime) else value.isoformat()
        if isinstance(value, memoryview):
            return bytes(value)
        return value
    def type_for(self, col: Column) -> str:
        return {"int": "INTEGER", "float": "REAL", "decimal": "NUMERIC", "text": "TEXT",
                "blob": "BLOB", "date": "TEXT", "time": "TEXT", "timestamp": "TEXT",
                "bool": "INTEGER", "json": "TEXT"}.get(col.kind, "TEXT")

    def sync_identity(self, conn, table: Table) -> Optional[str]:
        if not table.pk:
            return None
        try:
            cur = conn.cursor()
            cur.execute("select name from sqlite_sequence where name=?", (table.name,))
            if not cur.fetchone():
                return None
            cur.execute(f"select coalesce(max({self.quote(table.pk[0])}),0) from {self.qualified(table)}")
            mx = cur.fetchone()[0]
            cur.execute("update sqlite_sequence set seq=? where name=?", (mx, table.name))
            conn.commit()
            return f"sqlite_sequence {table.name} → {mx}"
        except Exception as exc:
            return f"aviso: {exc}"
