"""Contrato comum para todos os dialetos suportados."""
from __future__ import annotations

from typing import Any, Optional

from ..model import Column, Table


class DialectError(Exception):
    pass


class Dialect:
    name = "base"
    label = "Base"
    default_port: Optional[int] = None
    param_style = "qmark"          # qmark (?) | format (%s)
    supports_schema = False
    driver_module: Optional[str] = None
    driver_hint = ""
    fields: list[tuple[str, str, str]] = []   # (chave, rótulo, tipo: text|password|int|file)
    defaults: dict[str, Any] = {}

    def __init__(self, params: Optional[dict] = None):
        self.params = dict(self.defaults)
        self.params.update(params or {})

    # ---------------------------------------------------------------- conexão
    def connect(self):
        raise NotImplementedError

    def close(self, conn) -> None:
        try:
            conn.close()
        except Exception:
            pass

    def test(self) -> str:
        conn = self.connect()
        try:
            return self.describe_connection(conn)
        finally:
            self.close(conn)

    def describe_connection(self, conn) -> str:
        return f"{self.label}: {self.params.get('database', '')}"

    # ------------------------------------------------------------------ SQL
    def quote(self, ident: str) -> str:
        return '"' + str(ident).replace('"', '""') + '"'

    def placeholder(self) -> str:
        return "?" if self.param_style == "qmark" else "%s"

    def placeholders(self, n: int) -> str:
        return ", ".join(self.placeholder() for _ in range(n))

    def qualified(self, table: Table | str, schema: Optional[str] = None) -> str:
        if isinstance(table, Table):
            schema, name = table.schema, table.name
        else:
            name = table
        if schema:
            return f"{self.quote(schema)}.{self.quote(name)}"
        return self.quote(name)

    def select_sql(self, table: Table, columns: list[str]) -> str:
        cols = ", ".join(self.quote(c) for c in columns)
        return f"SELECT {cols} FROM {self.qualified(table)}"

    def insert_sql(self, table: Table, columns: list[str]) -> str:
        q = ", ".join(self.quote(c) for c in columns)
        ph = self.placeholders(len(columns))
        return f"INSERT INTO {self.qualified(table)} ({q}) VALUES ({ph})"
    def before_insert(self, conn, table: Table) -> None:
        """Gancho antes de inserir valores explícitos numa tabela."""
        return None
    def after_insert(self, conn, table: Table) -> None:
        return None
    def count_sql(self, table: Table) -> str:
        return f"SELECT COUNT(*) FROM {self.qualified(table)}"

    def limit_sql(self, sql: str, n: int) -> str:
        return f"{sql} LIMIT {int(n)}"

    # ------------------------------------------------------------ metadados
    def list_schemas(self, conn) -> list[str]:
        return []

    def list_tables(self, conn, schema: Optional[str] = None) -> list[Table]:
        """Retorna tabelas (sem colunas, apenas nome/schema/tipo)."""
        raise NotImplementedError

    def describe_table(self, conn, table: Table) -> Table:
        raise NotImplementedError

    def count_rows(self, conn, table: Table) -> Optional[int]:
        cur = conn.cursor()
        try:
            cur.execute(self.count_sql(table))
            return int(cur.fetchone()[0])
        finally:
            cur.close()

    # ------------------------------------------------------------- DDL mínimo
    def type_for(self, col: Column) -> str:
        raise NotImplementedError

    def create_table_sql(self, table: Table, columns: list[Column]) -> str:
        defs = []
        for c in columns:
            d = f"{self.quote(c.name)} {self.type_for(c)}"
            if not c.nullable:
                d += " NOT NULL"
            defs.append(d)
        if table.pk:
            pk = ", ".join(self.quote(c) for c in table.pk)
            defs.append(f"PRIMARY KEY ({pk})")
        return f"CREATE TABLE {self.qualified(table)} ({', '.join(defs)})"

    # ------------------------------------------------------- pós-transferência
    def sync_identity(self, conn, table: Table) -> Optional[str]:
        """Reposiciona sequências/identity após inserir valores explícitos."""
        return None

    def next_sequence_value(self, conn, sequence: str) -> Any:
        raise DialectError(f"{self.label}: sequências não suportadas para preenchimento automático.")
    # ------------------------------------------------------------- triggers
    def supports_triggers_toggle(self) -> bool:
        return False
    def table_triggers(self, conn, table: Table) -> list[str]:
        return []
    def set_triggers_active(self, conn, table: Table, active: bool) -> int:
        """Ativa/desativa triggers da tabela; devolve quantos foram alterados."""
        return 0
    def supports_savepoints(self) -> bool:
        return True

    def savepoint(self, cur, name: str) -> None:
        cur.execute(f"SAVEPOINT {name}")

    def release_savepoint(self, cur, name: str) -> None:
        cur.execute(f"RELEASE SAVEPOINT {name}")

    def rollback_to(self, cur, name: str) -> None:
        cur.execute(f"ROLLBACK TO SAVEPOINT {name}")

    # ------------------------------------------------------------ conversão
    def adapt_value(self, col: Optional[Column], value: Any) -> Any:
        if value is None or col is None:
            return value
        if col.kind == "text" and col.length and isinstance(value, str) and len(value) > col.length:
            return value[: col.length]
        return value
