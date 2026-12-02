"""Registro de dialetos suportados."""
from __future__ import annotations

from typing import Optional

from .base import Dialect, DialectError
from .firebird import FirebirdDialect
from .network import MSSQLDialect, MySQLDialect, ODBCDialect, PostgresDialect
from .sqlite import SQLiteDialect

REGISTRY: dict[str, type[Dialect]] = {
    d.name: d for d in (FirebirdDialect, PostgresDialect, MySQLDialect,
                        MSSQLDialect, SQLiteDialect, ODBCDialect)
}

ALIASES = {
    "postgresql": "postgres", "pg": "postgres", "pgsql": "postgres",
    "mariadb": "mysql", "sqlserver": "mssql", "microsoft sql server": "mssql",
    "sqlite3": "sqlite", "fb": "firebird",
}


def get_dialect(name: str, params: Optional[dict] = None) -> Dialect:
    key = (name or "").strip().lower()
    key = ALIASES.get(key, key)
    cls = REGISTRY.get(key)
    if not cls:
        raise DialectError(f"Dialeto desconhecido: {name}. Opções: {', '.join(REGISTRY)}")
    return cls(params or {})


def list_dialects() -> list[type[Dialect]]:
    return list(REGISTRY.values())


def driver_status() -> dict[str, bool]:
    """Indica quais drivers opcionais estão instalados."""
    import importlib.util
    out = {}
    for name, cls in REGISTRY.items():
        mod = cls.driver_module
        out[name] = True if not mod else importlib.util.find_spec(mod) is not None
    return out


__all__ = ["Dialect", "DialectError", "get_dialect", "list_dialects",
           "driver_status", "REGISTRY", "FirebirdDialect", "PostgresDialect",
           "MySQLDialect", "MSSQLDialect", "SQLiteDialect", "ODBCDialect"]
