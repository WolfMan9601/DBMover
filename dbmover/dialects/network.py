"""Dialetos de rede: PostgreSQL, MySQL/MariaDB, SQL Server e ODBC genérico."""
from __future__ import annotations

from typing import Optional

from ..model import Column, ForeignKey, Table
from .base import Dialect, DialectError


class _SchemaDialect(Dialect):
    supports_schema = True

    def __init__(self, params: Optional[dict] = None):
        super().__init__(params)
        self.params.setdefault("schema", "")

    def schema(self) -> Optional[str]:
        s = str(self.params.get("schema") or "").strip()
        return s or None


# --------------------------------------------------------------------- PostgreSQL
class PostgresDialect(_SchemaDialect):
    name = "postgres"
    label = "PostgreSQL"
    default_port = 5432
    param_style = "format"
    driver_module = "psycopg2"
    driver_hint = "pip install psycopg2-binary"
    fields = [
        ("host", "Servidor", "text"), ("port", "Porta", "int"),
        ("database", "Banco", "text"), ("schema", "Schema (vazio = public)", "text"),
        ("user", "Utilizador", "text"), ("password", "Senha", "password"),
    ]
    defaults = dict(host="localhost", port=5432, database="", schema="public",
                    user="postgres", password="")

    def connect(self):
        try:
            import psycopg2
        except ImportError as exc:
            raise DialectError(f"Driver PostgreSQL ausente. {self.driver_hint}") from exc
        try:
            return psycopg2.connect(host=self.params.get("host"), port=self.params.get("port"),
                                    dbname=self.params.get("database"),
                                    user=self.params.get("user"),
                                    password=self.params.get("password"))
        except Exception as exc:
            raise DialectError(f"Falha ao ligar ao PostgreSQL: {exc}") from exc

    def describe_connection(self, conn) -> str:
        cur = conn.cursor()
        cur.execute("select version()")
        return f"{cur.fetchone()[0][:60]}"

    def list_tables(self, conn, schema=None) -> list[Table]:
        sch = schema or self.schema() or "public"
        cur = conn.cursor()
        cur.execute("""select table_name, table_type from information_schema.tables
                       where table_schema=%s order by table_name""", (sch,))
        return [Table(name=r[0], schema=sch, kind="view" if "VIEW" in r[1] else "table")
                for r in cur.fetchall()]

    def describe_table(self, conn, table: Table) -> Table:
        sch = table.schema or self.schema() or "public"
        cur = conn.cursor()
        cur.execute("""select column_name, data_type, character_maximum_length,
                              numeric_precision, numeric_scale, is_nullable,
                              coalesce(is_generated,'NEVER'), ordinal_position,
                              coalesce(is_identity,'NO')
                       from information_schema.columns
                       where table_schema=%s and table_name=%s order by ordinal_position""",
                    (sch, table.name))
        cols = []
        for name, dtype, clen, prec, scale, nullable, gen, pos, ident in cur.fetchall():
            kind, tname = self._classify(dtype)
            cols.append(Column(name=name, type_name=dtype, kind=kind,
                               length=clen, precision=prec, scale=scale,
                               nullable=(nullable == "YES"), computed=(gen != "NEVER"),
                               identity=(ident == "YES"), position=pos))
        table.columns = cols
        cur.execute("""select kcu.column_name from information_schema.table_constraints tc
                       join information_schema.key_column_usage kcu
                         on kcu.constraint_name=tc.constraint_name and kcu.table_schema=tc.table_schema
                       where tc.table_schema=%s and tc.table_name=%s and tc.constraint_type='PRIMARY KEY'
                       order by kcu.ordinal_position""", (sch, table.name))
        table.pk = [r[0] for r in cur.fetchall()]
        cur.execute("""select tc.constraint_name, kcu.column_name, ccu.table_name, ccu.column_name
                       from information_schema.table_constraints tc
                       join information_schema.key_column_usage kcu
                         on kcu.constraint_name=tc.constraint_name and kcu.table_schema=tc.table_schema
                       join information_schema.constraint_column_usage ccu
                         on ccu.constraint_name=tc.constraint_name and ccu.table_schema=tc.table_schema
                       where tc.table_schema=%s and tc.table_name=%s and tc.constraint_type='FOREIGN KEY'
                       order by tc.constraint_name, kcu.ordinal_position""", (sch, table.name))
        fks: dict[str, ForeignKey] = {}
        for cname, col, ref, refcol in cur.fetchall():
            fk = fks.setdefault(cname, ForeignKey(cname, [], ref, []))
            fk.columns.append(col)
            fk.ref_columns.append(refcol)
        table.fks = list(fks.values())
        return table

    @staticmethod
    def _classify(dtype: str):
        d = dtype.lower()
        if d in ("integer", "bigint", "smallint"):
            return "int", dtype
        if d in ("numeric", "decimal", "money", "double precision", "real"):
            return ("float" if "precision" in d or d == "real" else "decimal"), dtype
        if d in ("character varying", "character", "text", "citext", "bpchar"):
            return "text", dtype
        if d in ("boolean",):
            return "bool", dtype
        if d in ("date",):
            return "date", dtype
        if d.startswith("time"):
            return "time", dtype
        if d.startswith("timestamp"):
            return "timestamp", dtype
        if d in ("bytea",):
            return "blob", dtype
        if d in ("uuid",):
            return "uuid", dtype
        if d in ("json", "jsonb"):
            return "json", dtype
        return "other", dtype

    def type_for(self, col: Column) -> str:
        k = col.kind
        if k == "int":
            return "bigint" if "big" in (col.type_name or "") else "integer"
        if k == "float":
            return "double precision"
        if k == "decimal":
            return f"numeric({col.precision or 18},{abs(col.scale or 2)})"
        if k == "text":
            return f"varchar({col.length})" if col.length and col.length <= 10485760 else "text"
        if k == "bool":
            return "boolean"
        if k in ("date", "time", "timestamp"):
            return k
        if k == "blob":
            return "bytea"
        if k == "uuid":
            return "uuid"
        if k == "json":
            return "jsonb"
        return "text"

    def sync_identity(self, conn, table: Table) -> Optional[str]:
        if not table.pk:
            return None
        sch = table.schema or self.schema() or "public"
        cur = conn.cursor()
        try:
            cur.execute(f"select coalesce(max({self.quote(table.pk[0])}),0) from {self.qualified(table)}")
            mx = int(cur.fetchone()[0])
            seq = self._sequence(conn, sch, table.name, table.pk[0])
            if not seq:
                return None
            cur.execute("select setval(%s, %s, true)", (seq, mx))
            conn.commit()
            return f"{seq} → {mx}"
        except Exception as exc:
            conn.rollback()
            return f"aviso: {exc}"

    def _sequence(self, conn, sch, tbl, col) -> Optional[str]:
        cur = conn.cursor()
        try:
            cur.execute("""select pg_get_serial_sequence(%s, %s)""", (f"{sch}.{tbl}", col))
            r = cur.fetchone()
            return r[0] if r and r[0] else None
        except Exception:
            conn.rollback()
            return None


# ------------------------------------------------------------------------- MySQL
class MySQLDialect(_SchemaDialect):
    name = "mysql"
    label = "MySQL / MariaDB"
    default_port = 3306
    param_style = "format"
    driver_module = "pymysql"
    driver_hint = "pip install pymysql"
    fields = [
        ("host", "Servidor", "text"), ("port", "Porta", "int"),
        ("database", "Banco", "text"), ("user", "Utilizador", "text"),
        ("password", "Senha", "password"), ("charset", "Charset", "text"),
    ]
    defaults = dict(host="localhost", port=3306, database="", user="root",
                    password="", charset="utf8mb4")

    def quote(self, ident: str) -> str:
        return "`" + str(ident).replace("`", "``") + "`"

    def connect(self):
        try:
            import pymysql
        except ImportError as exc:
            raise DialectError(f"Driver MySQL ausente. {self.driver_hint}") from exc
        try:
            return pymysql.connect(host=self.params.get("host"), port=int(self.params.get("port") or 3306),
                                   user=self.params.get("user"), password=self.params.get("password") or "",
                                   database=self.params.get("database") or None,
                                   charset=self.params.get("charset") or "utf8mb4",
                                   autocommit=False)
        except Exception as exc:
            raise DialectError(f"Falha ao ligar ao MySQL: {exc}") from exc

    def describe_connection(self, conn) -> str:
        cur = conn.cursor()
        cur.execute("select version()")
        return f"MySQL/MariaDB {cur.fetchone()[0]}"

    def list_tables(self, conn, schema=None) -> list[Table]:
        db = schema or self.params.get("database")
        cur = conn.cursor()
        cur.execute("""select table_name, table_type from information_schema.tables
                       where table_schema=%s order by table_name""", (db,))
        return [Table(name=r[0], schema=db, kind="view" if "VIEW" in r[1] else "table")
                for r in cur.fetchall()]

    def describe_table(self, conn, table: Table) -> Table:
        db = table.schema or self.params.get("database")
        cur = conn.cursor()
        cur.execute("""select column_name, data_type, character_maximum_length,
                              numeric_precision, numeric_scale, is_nullable, extra,
                              ordinal_position, column_key
                       from information_schema.columns
                       where table_schema=%s and table_name=%s order by ordinal_position""",
                    (db, table.name))
        cols = []
        for name, dtype, clen, prec, scale, nullable, extra, pos, key in cur.fetchall():
            kind, tname = self._classify(dtype, clen)
            cols.append(Column(name=name, type_name=dtype, kind=kind, length=clen,
                               precision=prec, scale=scale, nullable=(nullable == "YES"),
                               computed=("GENERATED" in (extra or "").upper()),
                               identity=("auto_increment" in (extra or "").lower()),
                               position=pos))
        table.columns = cols
        table.pk = [c.name for c in cols if c.identity] or [
            r[0] for r in (cur.execute("""select column_name from information_schema.key_column_usage
                where table_schema=%s and table_name=%s and constraint_name='PRIMARY'
                order by ordinal_position""", (db, table.name)) or cur.fetchall())]
        cur.execute("""select constraint_name, column_name, referenced_table_name, referenced_column_name
                       from information_schema.key_column_usage
                       where table_schema=%s and table_name=%s and referenced_table_name is not null
                       order by constraint_name, ordinal_position""", (db, table.name))
        fks: dict[str, ForeignKey] = {}
        for cname, col, ref, refcol in cur.fetchall():
            fk = fks.setdefault(cname, ForeignKey(cname, [], ref, []))
            fk.columns.append(col)
            fk.ref_columns.append(refcol)
        table.fks = list(fks.values())
        return table

    @staticmethod
    def _classify(dtype: str, clen):
        d = (dtype or "").lower()
        if d in ("int", "bigint", "smallint", "mediumint", "tinyint"):
            return "int", dtype
        if d in ("decimal", "numeric"):
            return "decimal", dtype
        if d in ("float", "double"):
            return "float", dtype
        if d in ("char", "varchar", "text", "mediumtext", "longtext", "tinytext"):
            return "text", dtype
        if d in ("date",):
            return "date", dtype
        if d in ("time",):
            return "time", dtype
        if d in ("datetime", "timestamp"):
            return "timestamp", dtype
        if d in ("blob", "mediumblob", "longblob", "tinyblob", "binary", "varbinary"):
            return "blob", dtype
        if d == "json":
            return "json", dtype
        return "other", dtype

    def type_for(self, col: Column) -> str:
        k = col.kind
        if k == "int":
            return "bigint" if "big" in (col.type_name or "") else "int"
        if k == "float":
            return "double"
        if k == "decimal":
            return f"decimal({col.precision or 18},{abs(col.scale or 2)})"
        if k == "text":
            return f"varchar({col.length})" if col.length and col.length <= 16000 else "longtext"
        if k == "blob":
            return "longblob"
        if k in ("date", "time", "timestamp"):
            return k
        if k == "bool":
            return "tinyint(1)"
        if k == "json":
            return "json"
        return "varchar(255)"

    def sync_identity(self, conn, table: Table) -> Optional[str]:
        if not table.pk:
            return None
        cur = conn.cursor()
        try:
            cur.execute(f"select coalesce(max({self.quote(table.pk[0])}),0) from {self.qualified(table)}")
            mx = int(cur.fetchone()[0]) + 1
            cur.execute(f"alter table {self.qualified(table)} auto_increment = {mx}")
            conn.commit()
            return f"auto_increment → {mx}"
        except Exception as exc:
            conn.rollback()
            return f"aviso: {exc}"


    def next_sequence_value(self, conn, sequence: str) -> Any:
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT nextval('{sequence}')")
            return cur.fetchone()[0]
        finally:
            cur.close()

# -------------------------------------------------------------------- SQL Server
class MSSQLDialect(_SchemaDialect):
    name = "mssql"
    label = "SQL Server"
    default_port = 1433
    param_style = "qmark"
    driver_module = "pyodbc"
    driver_hint = ("pip install pyodbc   (e o 'Microsoft ODBC Driver 17/18 for SQL Server')")
    fields = [
        ("host", "Servidor", "text"), ("port", "Porta", "int"),
        ("database", "Banco", "text"), ("schema", "Schema (vazio = dbo)", "text"),
        ("user", "Utilizador", "text"), ("password", "Senha", "password"),
        ("driver", "Driver ODBC", "text"), ("trust", "Confiar no certificado (S/N)", "text"),
    ]
    defaults = dict(host="localhost", port=1433, database="", schema="dbo",
                    user="sa", password="", driver="ODBC Driver 18 for SQL Server",
                    trust="S")

    def quote(self, ident: str) -> str:
        return "[" + str(ident).replace("]", "]]") + "]"

    def connect(self):
        try:
            import pyodbc
        except ImportError as exc:
            raise DialectError(f"Driver SQL Server ausente. {self.driver_hint}") from exc
        trust = "yes" if str(self.params.get("trust", "S")).upper().startswith("S") else "no"
        cs = (f"DRIVER={{{self.params.get('driver')}}};SERVER={self.params.get('host')},"
              f"{self.params.get('port') or 1433};DATABASE={self.params.get('database')};"
              f"UID={self.params.get('user')};PWD={self.params.get('password')};"
              f"TrustServerCertificate={trust};Encrypt=yes")
        try:
            return pyodbc.connect(cs, autocommit=False)
        except Exception as exc:
            raise DialectError(f"Falha ao ligar ao SQL Server: {exc}") from exc

    # T-SQL não tem SAVEPOINT/RELEASE: usa SAVE TRANSACTION / ROLLBACK TRANSACTION <nome>
    def savepoint(self, cur, name: str) -> None:
        cur.execute(f"SAVE TRANSACTION {name}")
    def release_savepoint(self, cur, name: str) -> None:
        return None
    def rollback_to(self, cur, name: str) -> None:
        cur.execute(f"ROLLBACK TRANSACTION {name}")
    def before_insert(self, conn, table: Table) -> None:
        if any(c.identity for c in table.columns):
            cur = conn.cursor()
            cur.execute(f"SET IDENTITY_INSERT {self.qualified(table)} ON")
            cur.close()
    def after_insert(self, conn, table: Table) -> None:
        if any(c.identity for c in table.columns):
            try:
                cur = conn.cursor()
                cur.execute(f"SET IDENTITY_INSERT {self.qualified(table)} OFF")
                cur.close()
            except Exception:
                pass
    def describe_connection(self, conn) -> str:
        cur = conn.cursor()
        cur.execute("select @@version")
        return cur.fetchone()[0].split("\n")[0][:80]

    def list_tables(self, conn, schema=None) -> list[Table]:
        sch = schema or self.schema() or "dbo"
        cur = conn.cursor()
        cur.execute("""select table_name, table_type from information_schema.tables
                       where table_schema=? order by table_name""", (sch,))
        return [Table(name=r[0], schema=sch, kind="view" if "VIEW" in r[1] else "table")
                for r in cur.fetchall()]

    def describe_table(self, conn, table: Table) -> Table:
        sch = table.schema or self.schema() or "dbo"
        cur = conn.cursor()
        cur.execute("""select c.column_name, c.data_type, c.character_maximum_length,
                              c.numeric_precision, c.numeric_scale, c.is_nullable,
                              c.ordinal_position, coalesce(ic.is_identity,0),
                              coalesce(c.is_computed,0)
                       from information_schema.columns c
                       left join sys.identity_columns ic
                         on ic.object_id = object_id(quotename(c.table_schema)+'.'+quotename(c.table_name))
                        and ic.name = c.column_name
                       where c.table_schema=? and c.table_name=? order by c.ordinal_position""",
                    (sch, table.name))
        cols = []
        for name, dtype, clen, prec, scale, nullable, pos, ident, comp in cur.fetchall():
            kind, _ = self._classify(dtype)
            cols.append(Column(name=name, type_name=dtype, kind=kind, length=clen,
                               precision=prec, scale=scale, nullable=(nullable == "YES"),
                               computed=bool(comp), identity=bool(ident), position=pos))
        table.columns = cols
        cur.execute("""select c.name from sys.indexes i
                       join sys.index_columns ic on ic.object_id=i.object_id and ic.index_id=i.index_id
                       join sys.columns c on c.object_id=ic.object_id and c.column_id=ic.column_id
                       where i.is_primary_key=1 and i.object_id=object_id(?)
                       order by ic.key_ordinal""", (f"[{sch}].[{table.name}]",))
        table.pk = [r[0] for r in cur.fetchall()]
        cur.execute("""select fk.name, cp.name, rt.name, cr.name
                       from sys.foreign_keys fk
                       join sys.foreign_key_columns fkc on fkc.constraint_object_id=fk.object_id
                       join sys.columns cp on cp.object_id=fkc.parent_object_id and cp.column_id=fkc.parent_column_id
                       join sys.tables rt on rt.object_id=fkc.referenced_object_id
                       join sys.columns cr on cr.object_id=fkc.referenced_object_id and cr.column_id=fkc.referenced_column_id
                       where fk.parent_object_id=object_id(?) order by fk.name, fkc.constraint_column_id""",
                    (f"[{sch}].[{table.name}]",))
        fks: dict[str, ForeignKey] = {}
        for cname, col, ref, refcol in cur.fetchall():
            fk = fks.setdefault(cname, ForeignKey(cname, [], ref, []))
            fk.columns.append(col)
            fk.ref_columns.append(refcol)
        table.fks = list(fks.values())
        return table

    @staticmethod
    def _classify(dtype: str):
        d = (dtype or "").lower()
        if d in ("int", "bigint", "smallint", "tinyint"):
            return "int", dtype
        if d in ("decimal", "numeric", "money", "smallmoney"):
            return "decimal", dtype
        if d in ("float", "real"):
            return "float", dtype
        if d in ("char", "varchar", "nchar", "nvarchar", "text", "ntext"):
            return "text", dtype
        if d == "bit":
            return "bool", dtype
        if d == "date":
            return "date", dtype
        if d == "time":
            return "time", dtype
        if d in ("datetime", "datetime2", "smalldatetime", "datetimeoffset"):
            return "timestamp", dtype
        if d in ("binary", "varbinary", "image"):
            return "blob", dtype
        if d == "uniqueidentifier":
            return "uuid", dtype
        return "other", dtype

    def type_for(self, col: Column) -> str:
        k = col.kind
        if k == "int":
            return "bigint" if "big" in (col.type_name or "") else "int"
        if k == "float":
            return "float"
        if k == "decimal":
            return f"decimal({col.precision or 18},{abs(col.scale or 2)})"
        if k == "text":
            if col.length and col.length > 4000:
                return "nvarchar(max)"
            return f"nvarchar({col.length or 255})"
        if k == "blob":
            return "varbinary(max)"
        if k in ("date", "time", "timestamp"):
            return k
        if k == "bool":
            return "bit"
        if k == "uuid":
            return "uniqueidentifier"
        return "nvarchar(255)"

    def sync_identity(self, conn, table: Table) -> Optional[str]:
        return None  # IDENTITY não precisa de reposição no SQL Server


# ------------------------------------------------------------------- ODBC genérico
class ODBCDialect(Dialect):
    name = "odbc"
    label = "ODBC (Oracle, Access, ...)"
    param_style = "qmark"
    driver_module = "pyodbc"
    driver_hint = "pip install pyodbc   (e o driver ODBC do SGBD, ex.: Oracle Instant Client)"
    fields = [
        ("dsn", "DSN (nome da fonte ODBC)", "text"),
        ("connection_string", "Ou string de conexão completa", "text"),
        ("user", "Utilizador", "text"), ("password", "Senha", "password"),
        ("schema", "Schema/catálogo (opcional)", "text"),
    ]
    defaults = dict(dsn="", connection_string="", user="", password="", schema="")

    def connect(self):
        try:
            import pyodbc
        except ImportError as exc:
            raise DialectError(f"Driver ODBC ausente. {self.driver_hint}") from exc
        cs = str(self.params.get("connection_string") or "").strip()
        if not cs:
            dsn = str(self.params.get("dsn") or "").strip()
            if not dsn:
                raise DialectError("Informe o DSN ou a string de conexão ODBC.")
            cs = f"DSN={dsn};UID={self.params.get('user')};PWD={self.params.get('password')}"
        try:
            return pyodbc.connect(cs, autocommit=False)
        except Exception as exc:
            raise DialectError(f"Falha ao ligar via ODBC: {exc}") from exc

    def describe_connection(self, conn) -> str:
        try:
            return f"ODBC: {conn.getinfo(17)}"
        except Exception:
            return "ODBC conectado"

    def list_tables(self, conn, schema=None) -> list[Table]:
        cur = conn.cursor()
        sch = str(self.params.get("schema") or "") or None
        out = []
        for row in cur.tables(tableType="TABLE,VIEW"):
            name = row.table_name
            s = getattr(row, "table_schem", None) or sch
            kind = "view" if str(getattr(row, "table_type", "TABLE")).upper().endswith("VIEW") else "table"
            out.append(Table(name=name, schema=s, kind=kind))
        return out

    def describe_table(self, conn, table: Table) -> Table:
        cur = conn.cursor()
        cols = []
        for i, row in enumerate(cur.columns(table=table.name, schema=table.schema or None)):
            name = row.column_name
            dtype = str(row.type_name or "")
            kind, _ = MSSQLDialect._classify(dtype.lower())
            cols.append(Column(name=name, type_name=dtype, kind=kind,
                               length=row.column_size, nullable=bool(row.nullable),
                               position=row.ordinal_position or i))
        table.columns = cols
        try:
            table.pk = [r.column_name for r in cur.primaryKeys(table=table.name,
                                                               schema=table.schema or None)]
        except Exception:
            table.pk = []
        try:
            fks: dict[str, ForeignKey] = {}
            for r in cur.foreignKeys(table=table.name, schema=table.schema or None):
                fk = fks.setdefault(r.fk_name, ForeignKey(r.fk_name, [], r.pktable_name, []))
                fk.columns.append(r.fkcolumn_name)
                fk.ref_columns.append(r.pkcolumn_name)
            table.fks = list(fks.values())
        except Exception:
            table.fks = []
        return table

    def type_for(self, col: Column) -> str:
        return MSSQLDialect.type_for(self, col)
