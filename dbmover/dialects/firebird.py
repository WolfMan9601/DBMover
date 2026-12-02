"""Dialeto Firebird 2.5 / 3.0 / 4.0 / 5.0."""
from __future__ import annotations

import os
from typing import Any, Optional

from ..model import Column, ForeignKey, Table
from .base import Dialect, DialectError

TYPE_NAMES = {
    7: "SMALLINT", 8: "INTEGER", 9: "QUAD", 10: "FLOAT", 11: "D_FLOAT", 12: "DATE",
    13: "TIME", 14: "CHAR", 16: "NUMERIC", 23: "BOOLEAN", 24: "DECIMAL", 25: "DECIMAL",
    26: "INT128", 27: "DOUBLE PRECISION", 28: "TIME", 29: "TIMESTAMP", 35: "TIMESTAMP",
    37: "VARCHAR", 40: "CSTRING", 45: "BLOB", 261: "BLOB",
}


class FirebirdDialect(Dialect):
    name = "firebird"
    label = "Firebird"
    default_port = 3050
    param_style = "qmark"
    supports_schema = False
    driver_module = "fdb"
    driver_hint = "pip install fdb   (e a biblioteca fbclient.dll / libfbclient.so do Firebird)"
    fields = [
        ("host", "Servidor (deixe vazio p/ local/embed)", "text"),
        ("port", "Porta", "int"),
        ("database", "Banco (.fdb / alias / caminho)", "text"),
        ("user", "Utilizador", "text"),
        ("password", "Senha", "password"),
        ("charset", "Charset", "text"),
        ("fbclient", "fbclient (opcional, caminho da DLL/SO)", "file"),
    ]
    defaults = dict(host="", port=3050, database="", user="SYSDBA",
                    password="masterkey", charset="WIN1252", fbclient="")

    def __init__(self, params: Optional[dict] = None):
        super().__init__(params)
        if not self.params.get("charset"):
            self.params["charset"] = "WIN1252"
        self.servidor_ignorado = False
        self.charset_usado = None

    # ---------------------------------------------------------------- conexão
    def _import(self):
        try:
            import fdb  # noqa
            return fdb
        except ImportError as exc:
            raise DialectError(f"Driver Firebird ausente. {self.driver_hint}") from exc

    def dsn(self) -> str:
        db = str(self.params.get("database", "")).strip()
        host = str(self.params.get("host", "")).strip()
        if not db:
            raise DialectError("Informe o banco de dados (caminho .fdb ou alias).")
        # Se o ficheiro existe NESTE computador, abrimo-lo localmente: evita o
        # erro -902 quando o campo "Servidor" tem texto por engano (ex.: "Teste").
        if host and os.path.isfile(db):
            self.servidor_ignorado = True
            host = ""
        if host:
            port = self.params.get("port") or self.default_port
            return f"{host}/{port}:{db}"
        return db

    def connect(self):
        fdb = self._import()
        lib = str(self.params.get("fbclient", "") or "").strip()
        if lib:
            try:
                fdb.load_api(lib)
            except Exception as exc:  # biblioteca inválida não deve ser silenciosa
                raise DialectError(f"Não foi possível carregar fbclient '{lib}': {exc}") from exc
        pedido = str(self.params.get("charset") or "WIN1252").strip() or "WIN1252"
        tentativas = [pedido] + [c for c in ("UTF8", "NONE") if c.upper() != pedido.upper()]
        ultimo = None
        for charset in tentativas:
            try:
                conn = fdb.connect(dsn=self.dsn(), user=self.params.get("user") or "SYSDBA",
                                   password=self.params.get("password") or "masterkey",
                                   charset=charset)
                self.charset_usado = charset
                return conn
            except Exception as exc:
                ultimo = exc
                # -924 "CHARACTER SET X is not defined": módulo intl ausente ou sem
                # a definição do charset — tenta UTF8 (sempre disponível) e depois NONE.
                texto = str(exc).upper()
                if "CHARACTER SET" not in texto and "-924" not in texto:
                    break
        raise DialectError(f"Falha ao ligar ao Firebird ({self.dsn()}): {ultimo}") from ultimo

    def describe_connection(self, conn) -> str:
        cur = conn.cursor()
        try:
            cur.execute("select rdb$get_context('SYSTEM','ENGINE_VERSION') from rdb$database")
            ver = cur.fetchone()[0]
            cur.execute("select rdb$character_set_name from rdb$database")
            cs = (cur.fetchone()[0] or "").strip()
            nota = " · servidor ignorado (ficheiro local)" if self.servidor_ignorado else ""
            usado = self.charset_usado
            if usado and cs and usado.upper() != str(cs).strip().upper():
                nota += f" · ligado com charset {usado}"
            return f"Firebird {ver} · {self.dsn()} · charset {cs}{nota}"
        finally:
            cur.close()

    # ------------------------------------------------------------ metadados
    def list_tables(self, conn, schema: Optional[str] = None) -> list[Table]:
        cur = conn.cursor()
        try:
            cur.execute("""select trim(r.rdb$relation_name),
                                  case when r.rdb$view_blr is null then 0 else 1 end
                           from rdb$relations r
                           where coalesce(r.rdb$system_flag,0)=0
                           order by 1""")
            return [Table(name=row[0], kind="view" if row[1] else "table")
                    for row in cur.fetchall()]
        finally:
            cur.close()

    def _version(self, conn) -> int:
        try:
            cur = conn.cursor()
            cur.execute("select rdb$get_context('SYSTEM','ENGINE_VERSION') from rdb$database")
            v = str(cur.fetchone()[0]).split('.')[0]
            cur.close()
            return int(v)
        except Exception:
            return 3

    def describe_table(self, conn, table: Table) -> Table:
        cur = conn.cursor()
        major = self._version(conn)
        try:
            cur.execute("""select trim(rf.rdb$field_name), f.rdb$field_type,
                                  f.rdb$field_length, f.rdb$field_scale,
                                  coalesce(f.rdb$field_sub_type,0), f.rdb$field_precision,
                                  coalesce(rf.rdb$null_flag,0),
                                  case when f.rdb$computed_blr is null then 0 else 1 end,
                                  rf.rdb$field_position, f.rdb$character_length
                           from rdb$relation_fields rf
                           join rdb$fields f on f.rdb$field_name = rf.rdb$field_source
                           where rf.rdb$relation_name = ?
                           order by rf.rdb$field_position""", (table.name,))
            cols = []
            for (name, ftype, flen, scale, sub, prec, notnull, comp, pos, charlen) in cur.fetchall():
                ftype = int(ftype)
                scale = int(scale or 0)
                kind, tname = self._classify(ftype, scale, int(sub or 0), flen)
                length = int(charlen) if charlen else (int(flen) if kind == "text" else None)
                cols.append(Column(name=name.strip(), type_name=tname, kind=kind,
                                   length=length, scale=scale, precision=prec,
                                   nullable=(int(notnull) == 0), computed=bool(comp),
                                   position=int(pos)))
            table.columns = cols
            table.pk = self._primary_key(cur, table.name)
            table.fks = self._foreign_keys(cur, table.name)
            if major >= 3:
                try:
                    cur.execute("""select trim(rf.rdb$field_name) from rdb$relation_fields rf
                                   where rf.rdb$relation_name=? and rf.rdb$generator_name is not null""",
                                (table.name,))
                    idcols = {r[0].strip().lower() for r in cur.fetchall()}
                    for c in table.columns:
                        if c.name.lower() in idcols:
                            c.identity = True
                except Exception:
                    pass
            return table
        finally:
            cur.close()

    @staticmethod
    def _classify(ftype: int, scale: int, sub: int, flen: int) -> tuple[str, str]:
        if ftype in (7, 8):
            return "int", TYPE_NAMES.get(ftype, "INTEGER")
        if ftype == 16:
            if scale == 0:
                return "int", "BIGINT"
            return "decimal", f"NUMERIC(18,{abs(scale)})"
        if ftype == 26:
            return "decimal", "INT128"
        if ftype in (10, 27):
            return "float", TYPE_NAMES.get(ftype, "DOUBLE PRECISION")
        if ftype in (14, 37, 40):
            return "text", TYPE_NAMES.get(ftype, "VARCHAR")
        if ftype == 261:
            return ("text" if sub == 1 else "blob"), "BLOB"
        if ftype == 12:
            return "date", "DATE"
        if ftype == 13:
            return "time", "TIME"
        if ftype in (35, 29):
            return "timestamp", "TIMESTAMP"
        if ftype == 23:
            return "bool", "BOOLEAN"
        return "other", TYPE_NAMES.get(ftype, f"TYPE_{ftype}")

    def _primary_key(self, cur, name: str) -> list[str]:
        cur.execute("""select trim(seg.rdb$field_name)
                       from rdb$relation_constraints rc
                       join rdb$index_segments seg on seg.rdb$index_name = rc.rdb$index_name
                       where rc.rdb$relation_name = ? and rc.rdb$constraint_type = 'PRIMARY KEY'
                       order by seg.rdb$field_position""", (name,))
        return [r[0].strip() for r in cur.fetchall()]

    def _foreign_keys(self, cur, name: str) -> list[ForeignKey]:
        cur.execute("""select trim(rc.rdb$constraint_name), trim(ix.rdb$relation_name),
                              trim(seg.rdb$field_name), trim(pseg.rdb$field_name)
                       from rdb$relation_constraints rc
                       join rdb$ref_constraints rf on rf.rdb$constraint_name = rc.rdb$constraint_name
                       join rdb$relation_constraints irc on irc.rdb$constraint_name = rf.rdb$const_name_uq
                       join rdb$index_segments seg on seg.rdb$index_name = rc.rdb$index_name
                       join rdb$indices ix on ix.rdb$index_name = irc.rdb$index_name
                       join rdb$index_segments pseg on pseg.rdb$index_name = irc.rdb$index_name
                            and pseg.rdb$field_position = seg.rdb$field_position
                       where rc.rdb$relation_name = ? and rc.rdb$constraint_type = 'FOREIGN KEY'
                       order by 1, seg.rdb$field_position""", (name,))
        fks: dict[str, ForeignKey] = {}
        for cons, parent, col, pcol in cur.fetchall():
            fk = fks.setdefault(cons.strip(), ForeignKey(cons.strip(), [], parent.strip(), []))
            fk.columns.append(col.strip())
            fk.ref_columns.append(pcol.strip())
        return list(fks.values())

    def insert_sql(self, table: Table, columns: list[str]) -> str:
        q = ", ".join(self.quote(c) for c in columns)
        ph = self.placeholders(len(columns))
        ids = {c.name.lower() for c in table.columns if c.identity}
        override = " OVERRIDING SYSTEM VALUE" if any(c.lower() in ids for c in columns) else ""
        return f"INSERT INTO {self.qualified(table)} ({q}){override} VALUES ({ph})"
    # ------------------------------------------------------------------ DDL
    def type_for(self, col: Column) -> str:
        k = col.kind
        if k == "int":
            return "BIGINT" if (col.type_name or "").upper() in ("BIGINT", "INT128") else "INTEGER"
        if k == "float":
            return "DOUBLE PRECISION"
        if k == "decimal":
            p = col.precision or 18
            s = abs(col.scale or 2)
            return f"NUMERIC({p},{s})"
        if k == "text":
            if col.length and col.length <= 8000:
                return f"VARCHAR({col.length})"
            return "BLOB SUB_TYPE TEXT"
        if k == "blob":
            return "BLOB"
        if k == "date":
            return "DATE"
        if k == "time":
            return "TIME"
        if k == "timestamp":
            return "TIMESTAMP"
        if k == "bool":
            return "SMALLINT"
        return "VARCHAR(255)"

    def create_table_sql(self, table: Table, columns: list[Column]) -> str:
        # Firebird: PK declarada dentro do CREATE TABLE
        return super().create_table_sql(table, columns)

    def next_sequence_value(self, conn, sequence: str) -> Any:
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT NEXT VALUE FOR {self.quote(sequence)} FROM RDB$DATABASE")
            return cur.fetchone()[0]
        finally:
            cur.close()

    # ------------------------------------------------------------- triggers
    def supports_triggers_toggle(self) -> bool:
        return True
    def table_triggers(self, conn, table: Table) -> list[str]:
        cur = conn.cursor()
        try:
            cur.execute("""select trim(rdb$trigger_name) from rdb$triggers
                           where rdb$relation_name = ? and coalesce(rdb$system_flag,0)=0
                           order by 1""", (table.name,))
            return [r[0].strip() for r in cur.fetchall()]
        finally:
            cur.close()
    def set_triggers_active(self, conn, table: Table, active: bool) -> int:
        names = self.table_triggers(conn, table)
        if not names:
            return 0
        cur = conn.cursor()
        state = "ACTIVE" if active else "INACTIVE"
        try:
            for name in names:
                cur.execute(f"ALTER TRIGGER {self.quote(name)} {state}")
            conn.commit()
            return len(names)
        finally:
            cur.close()

    # ------------------------------------------------------- pós-transferência
    def sync_identity(self, conn, table: Table) -> Optional[str]:
        cur = conn.cursor()
        try:
            cur.execute("""select trim(g.rdb$generator_name)
                           from rdb$generators g where coalesce(g.rdb$system_flag,0)=0""")
            gens = {r[0].strip().lower(): r[0].strip() for r in cur.fetchall()}
            candidates = []
            if table.name.lower() in gens:
                candidates.append(gens[table.name.lower()])
            try:
                cur.execute("""select trim(rf.rdb$generator_name) from rdb$relation_fields rf
                               where rf.rdb$relation_name=? and rf.rdb$generator_name is not null""",
                            (table.name,))
                candidates += [r[0].strip() for r in cur.fetchall()]
            except Exception:
                conn.rollback()
            if not candidates or not table.pk:
                return None
            pk = table.pk[0]
            cur.execute(f"select coalesce(max({self.quote(pk)}),0) from {self.qualified(table)}")
            mx = int(cur.fetchone()[0])
            for g in set(candidates):
                cur.execute(f"SET GENERATOR {self.quote(g)} TO {mx}")
            conn.commit()
            return f"{', '.join(sorted(set(candidates)))} → {mx}"
        except Exception as exc:
            conn.rollback()
            return f"aviso: não foi possível ajustar a sequência: {exc}"
        finally:
            cur.close()
