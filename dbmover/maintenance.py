"""Manutenção de bancos: validação, otimização, estatísticas, backup e restauro.

Cada SGBD tem o seu conjunto de operações. As operações que usam ferramentas nativas
(gfix, gbak, …) são executadas por linha de comandos; as restantes por SQL.
Todas devolvem um resultado com a saída completa, para o relatório.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Optional

from .dialects.base import Dialect, DialectError


@dataclass
class Operation:
    key: str
    label: str
    description: str
    kind: str = "sql"          # sql | tool
    destructive: bool = False
    needs_path: str = ""       # "backup" quando precisa de um ficheiro de destino
    sql: str = ""


@dataclass
class OpResult:
    key: str
    label: str
    ok: bool
    seconds: float = 0.0
    output: str = ""
    error: str = ""

    def as_dict(self) -> dict:
        return dict(operacao=self.label, chave=self.key, ok=self.ok,
                    segundos=round(self.seconds, 2), saida=self.output[-4000:], erro=self.error)


# --------------------------------------------------------------------------- tabela de operações
COMMON_SQL = {
    "sqlite": [
        Operation("integrity", "Verificar integridade", "PRAGMA integrity_check em todas as tabelas",
                  sql="PRAGMA integrity_check"),
        Operation("fk_check", "Verificar chaves estrangeiras", "PRAGMA foreign_key_check",
                  sql="PRAGMA foreign_key_check"),
        Operation("vacuum", "Compactar (VACUUM)", "Reescreve o ficheiro e devolve espaço livre",
                  sql="VACUUM"),
        Operation("analyze", "Recalcular estatísticas", "ANALYZE, ajuda o otimizador de consultas",
                  sql="ANALYZE"),
        Operation("reindex", "Reconstruir índices", "REINDEX", sql="REINDEX"),
    ],
    "postgres": [
        Operation("vacuum", "Compactar (VACUUM)", "Remove tuplos mortos", sql="VACUUM"),
        Operation("vacuum_full", "Compactar a fundo (VACUUM FULL)",
                  "Reescreve as tabelas; bloqueia escritas", sql="VACUUM FULL", destructive=True),
        Operation("analyze", "Recalcular estatísticas", "ANALYZE", sql="ANALYZE"),
        Operation("reindex", "Reconstruir índices", "REINDEX DATABASE", sql="REINDEX DATABASE {db}",
                  destructive=True),
    ],
    "mysql": [
        Operation("check", "Verificar tabelas", "CHECK TABLE em todas as tabelas", sql="CHECK TABLE {tables}"),
        Operation("analyze", "Recalcular estatísticas", "ANALYZE TABLE", sql="ANALYZE TABLE {tables}"),
        Operation("optimize", "Otimizar tabelas", "OPTIMIZE TABLE (compacta e reorganiza)",
                  sql="OPTIMIZE TABLE {tables}"),
        Operation("repair", "Reparar tabelas", "REPAIR TABLE (MyISAM)", sql="REPAIR TABLE {tables}",
                  destructive=True),
    ],
    "mssql": [
        Operation("checkdb", "Verificar base (DBCC CHECKDB)", "Verificação completa de consistência",
                  sql="DBCC CHECKDB"),
        Operation("stats", "Atualizar estatísticas", "Atualiza estatísticas de todas as tabelas",
                  sql="EXEC sp_updatestats"),
        Operation("shrink", "Reduzir ficheiro (DBCC SHRINKDATABASE)",
                  "Devolve espaço não usado ao sistema", sql="DBCC SHRINKDATABASE (0)",
                  destructive=True),
    ],
}

FIREBIRD_OPS = [
    Operation("sweep", "Limpeza de versões antigas (sweep)",
              "gfix -sweep: remove registos obsoletos das transações", kind="tool"),
    Operation("validate", "Validar estrutura (gfix -v -full)",
              "Verifica páginas, índices e relações", kind="tool"),
    Operation("stats", "Estatísticas da base (gstat)",
              "Cabeçalho, ficheiros e ocupação de páginas", kind="tool"),
    Operation("backup", "Backup lógico (gbak -b)", "Cria um ficheiro .fbk da base",
              kind="tool", needs_path="backup"),
    Operation("restore", "Restauro para nova base (gbak -c)",
              "Cria uma base nova a partir de um .fbk", kind="tool", needs_path="backup"),
    Operation("upgrade", "Atualizar estrutura (ODS): backup + restauro",
              "Cria uma base nova na versão do motor atual. Bases mais antigas que o motor "
              "precisam do backup feito com o gbak da versão antiga", kind="tool",
              needs_path="upgrade", destructive=False),
    Operation("read_only", "Colocar em só leitura", "gfix -mode read_only", kind="tool",
              destructive=True),
    Operation("read_write", "Voltar a leitura/escrita", "gfix -mode read_write", kind="tool"),
]

RECOMMENDED = {
    "firebird": ["sweep", "validate", "stats"],
    "sqlite": ["integrity", "analyze", "vacuum"],
    "postgres": ["analyze", "vacuum"],
    "mysql": ["check", "analyze", "optimize"],
    "mssql": ["checkdb", "stats"],
}


def find_tool(name: str) -> Optional[str]:
    """Procura gfix/gbak/gstat no PATH e nas pastas típicas do Firebird."""
    path = shutil.which(name)
    if path:
        return path
    candidates = []
    for base in (os.environ.get("FIREBIRD", ""), "/usr/lib/firebird/3.0", "/usr/lib/firebird/4.0",
                 "/opt/firebird", "/usr/lib/firebird/5.0"):
        if base:
            candidates.append(os.path.join(base, "bin", name + (".exe" if os.name == "nt" else "")))
    for base in (r"C:\Program Files\Firebird\Firebird_5_0", r"C:\Program Files\Firebird\Firebird_4_0",
                 r"C:\Program Files\Firebird\Firebird_3_0", r"C:\Program Files\Firebird\Firebird_2_5",
                 r"C:\Program Files (x86)\Firebird\Firebird_2_5"):
        candidates.append(os.path.join(base, "bin", name + ".exe"))
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


class Maintainer:
    """Executa operações de manutenção numa ligação."""

    def __init__(self, dialect: Dialect, log=None):
        self.dialect = dialect
        self._log = log or (lambda lvl, msg: None)
        self.results: list[OpResult] = []

    # ------------------------------------------------------------------ lista
    def operations(self) -> list[Operation]:
        name = self.dialect.name
        if name == "firebird":
            return list(FIREBIRD_OPS)
        if name == "odbc":
            return [Operation("none", "Sem operações", "ODBC genérico não define operações")]
        return list(COMMON_SQL.get(name, []))

    def recommended(self) -> list[str]:
        keys = {op.key for op in self.operations()}
        return [k for k in RECOMMENDED.get(self.dialect.name, []) if k in keys]

    def get(self, key: str) -> Optional[Operation]:
        return next((op for op in self.operations() if op.key == key), None)

    # ------------------------------------------------------------------ run
    def run(self, key: str, backup_path: str = "", restore_to: str = "") -> OpResult:
        op = self.get(key)
        if op is None:
            raise DialectError(f"Operação desconhecida para {self.dialect.label}: {key}")
        t0 = time.time()
        try:
            if op.kind == "tool":
                out = self._run_tool(op, backup_path, restore_to)
            else:
                out = self._run_sql(op)
            res = OpResult(op.key, op.label, True, time.time() - t0, out)
        except Exception as exc:
            res = OpResult(op.key, op.label, False, time.time() - t0, "", str(exc))
        self.results.append(res)
        self._log("OK" if res.ok else "ERROR",
                  f"{op.label}: {'concluído' if res.ok else 'falhou'} ({res.seconds:.1f}s)"
                  + ("" if res.ok else f" — {res.error}"))
        return res

    def run_many(self, keys: list[str], **kw) -> list[OpResult]:
        return [self.run(k, **kw) for k in keys]

    # ------------------------------------------------------------------ SQL
    def _run_sql(self, op: Operation) -> str:
        conn = self.dialect.connect()
        try:
            cur = conn.cursor()
            sql = op.sql
            if "{tables}" in sql:
                tables = [t.name for t in self.dialect.list_tables(conn) if t.kind == "table"]
                if not tables:
                    return "sem tabelas"
                # MySQL: uma instrução por tabela
                out = []
                for t in tables:
                    cur.execute(sql.format(tables=self.dialect.quote(t)))
                    try:
                        rows = cur.fetchall()
                        out.append(f"{t}: " + " | ".join(" ".join(str(c) for c in r) for r in rows[:3]))
                    except Exception:
                        out.append(f"{t}: ok")
                conn.commit()
                return "\n".join(out[:200])
            sql = sql.format(db=self.dialect.quote(self.dialect.params.get("database", "")))
            cur.execute(sql)
            try:
                rows = cur.fetchall()
                lines = [" | ".join("" if c is None else str(c) for c in r) for r in rows[:200]]
                text = "\n".join(lines) or "ok (sem linhas devolvidas)"
            except Exception:
                text = "ok"
            try:
                conn.commit()
            except Exception:
                pass
            return text
        finally:
            try:
                conn.close()
            except Exception:
                pass

    # ---------------------------------------------------------------- tools
    def _firebird_dsn(self) -> str:
        p = self.dialect.params
        db = str(p.get("database", "")).strip()
        host = str(p.get("host", "")).strip()
        if host:
            return f"{host}/{p.get('port') or 3050}:{db}"
        return db

    def _fb_creds(self, charset: bool = False) -> list[str]:
        """gfix aceita -ch; o gbak não — daí o parâmetro."""
        p = self.dialect.params
        args = ["-user", str(p.get("user") or "SYSDBA"), "-password", str(p.get("password") or "masterkey")]
        if charset and p.get("charset"):
            args += ["-ch", str(p["charset"])]
        return args

    def _call(self, args: list[str], timeout: int = 3600) -> str:
        shown = list(args)
        if "-password" in shown:
            shown[shown.index("-password") + 1] = "***"
        self._log("DEBUG", "  > " + " ".join(shown[:1] + ["…"] + shown[-2:]))
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              errors="replace")
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        if proc.returncode != 0:
            hint = ""
            low = out.lower()
            if "-820" in out or "unsupported on-disk structure" in low:
                hint = ("\nDica: esta base é mais antiga que o motor instalado. Faça o backup com o "
                        "gbak da versão antiga e use 'Restauro' (gbak -c) para criar a base na "
                        "versão nova.")
            elif "access failed" in low or "permission" in low or "no permission" in low:
                hint = ("\nDica: a pasta de destino tem de ser gravável pelo serviço do Firebird "
                        "(no Linux, o utilizador 'firebird'; no Windows, a conta do serviço).")
            raise DialectError(f"{os.path.basename(args[0])} terminou com código "
                               f"{proc.returncode}: {out.strip()[:800]}{hint}")
        return out.strip() or "ok"

    def _fb_header_info(self) -> str:
        conn = self.dialect.connect()
        try:
            cur = conn.cursor()
            cur.execute("""select mon$database_name, mon$page_size, mon$ods_major, mon$ods_minor,
                                  mon$pages, mon$creation_date, mon$read_only, mon$owner
                           from mon$database""")
            (name, page, ods1, ods2, pages, created, ro, owner) = cur.fetchone()
            cur.execute("select rdb$get_context('SYSTEM','ENGINE_VERSION') from rdb$database")
            engine = cur.fetchone()[0]
            cur.close()
            return (f"Base: {str(name).strip()}\nMotor: {engine} · ODS {ods1}.{ods2}\n"
                    f"Página: {page} bytes · páginas: {pages} "
                    f"(~{int(page) * int(pages) / 1024 / 1024:.1f} MB)\n"
                    f"Criada: {created} · só leitura: {'sim' if ro else 'não'} · dono: {owner}")
        finally:
            conn.close()

    def _run_tool(self, op: Operation, backup_path: str, restore_to: str) -> str:
        if self.dialect.name != "firebird":
            raise DialectError(f"Operação '{op.key}' sem ferramenta nativa para {self.dialect.label}.")
        dsn = self._firebird_dsn()
        creds = self._fb_creds()
        gfix = find_tool("gfix")
        gbak = find_tool("gbak")
        if op.key in ("sweep", "validate", "upgrade", "read_only", "read_write") and not gfix:
            raise DialectError("gfix não encontrado. Instale as ferramentas do Firebird "
                               "(firebird3.0-utils) ou defina FIREBIRD.")
        if op.key in ("backup", "restore") and not gbak:
            raise DialectError("gbak não encontrado. Instale as ferramentas do Firebird.")

        if op.key == "sweep":
            return self._call([gfix, "-sweep", dsn] + creds)
        if op.key == "validate":
            return self._call([gfix, "-v", "-full", dsn] + creds)
        if op.key == "upgrade":
            # a atualização de ODS faz-se por backup + restauro com o motor atual
            import tempfile
            fbk = backup_path or os.path.join(tempfile.mkdtemp(prefix="dbmover_"), "ods.fbk")
            target = restore_to or (os.path.splitext(dsn.split(":")[-1])[0] + "_nova_versao.fdb")
            if os.path.exists(target):
                raise DialectError(f"O destino '{target}' já existe — escolha outro nome.")
            self._log("INFO", f"backup para {fbk} …")
            self._call([gbak, "-b", "-g", dsn, fbk] + self._fb_creds())
            host = str(self.dialect.params.get("host", "")).strip()
            targ = target if not host else f"{host}/{self.dialect.params.get('port') or 3050}:{target}"
            self._log("INFO", f"restauro para {target} (ODS do motor atual) …")
            self._call([gbak, "-c", fbk, targ] + self._fb_creds())
            return f"base nova criada: {target}\nbackup intermédio: {fbk}"
        if op.key == "read_only":
            return self._call([gfix, "-mode", "read_only", dsn] + creds)
        if op.key == "read_write":
            return self._call([gfix, "-mode", "read_write", dsn] + creds)
        if op.key == "stats":
            gstat = find_tool("gstat")
            if gstat:
                return self._call([gstat, "-h", dsn] + creds)
            # sem gstat: informações do cabeçalho por SQL (MON$DATABASE)
            return self._fb_header_info()
        if op.key == "backup":
            if not backup_path:
                raise DialectError("Indique o ficheiro de destino do backup (.fbk).")
            out = self._call([gbak, "-b", "-g", dsn, backup_path] + self._fb_creds())
            size = os.path.getsize(backup_path) if os.path.exists(backup_path) else 0
            return f"{out}\nbackup: {backup_path} ({size / 1024:.0f} KB)"
        if op.key == "restore":
            if not backup_path:
                raise DialectError("Indique o ficheiro .fbk a restaurar.")
            target = restore_to or (os.path.splitext(backup_path)[0] + "_restaurada.fdb")
            if os.path.exists(target):
                raise DialectError(f"O destino '{target}' já existe — escolha outro nome.")
            # com servidor configurado, a base nova é criada pelo servidor (não pelo cliente)
            host = str(self.dialect.params.get("host", "")).strip()
            target_arg = target
            if host and not (len(target) > 1 and target[1] == ":"):
                target_arg = f"{host}/{self.dialect.params.get('port') or 3050}:{target}"
            out = self._call([gbak, "-c", backup_path, target_arg] + self._fb_creds())
            return f"{out}\nnova base: {target}"
        raise DialectError(f"Operação '{op.key}' não implementada.")
