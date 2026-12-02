"""Limpeza de dados com preservação de registos, sempre sobre uma cópia do banco.

Fluxo:
  1. o utilizador escolhe a base, as tabelas e, por tabela, uma condição SQL das linhas
     que devem ser MANTIDAS (vazia = apaga tudo);
  2. o programa pré-visualiza (total / manter / apagar) **sem alterar nada**;
  3. cria uma cópia do banco (ficheiro, gbak ou CREATE DATABASE … TEMPLATE);
  4. apaga na cópia, tabela a tabela, filhos antes dos pais;
  5. confere quantas linhas ficaram e grava o relatório.

A base original nunca é escrita: todas as alterações acontecem na cópia.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .dialects import get_dialect
from .dialects.base import Dialect, DialectError
from .maintenance import find_tool
from .model import Table


@dataclass
class CleanRule:
    table: str
    keep: str = ""          # condição SQL das linhas a manter; vazio = apagar todas


@dataclass
class CleanPreview:
    table: str
    total: int = 0
    keep: int = 0
    delete: int = 0
    error: str = ""

    def as_dict(self) -> dict:
        return dict(tabela=self.table, total=self.total, manter=self.keep,
                    apagar=self.delete, erro=self.error)


@dataclass
class CleanResult:
    table: str
    keep_filter: str = ""
    total: int = 0
    expected_keep: int = 0
    deleted: int = 0
    remaining: int = 0
    ok: bool = True
    seconds: float = 0.0
    error: str = ""

    def as_dict(self) -> dict:
        return dict(tabela=self.table, filtro=self.keep_filter, total=self.total,
                    manter_esperado=self.expected_keep, apagadas=self.deleted,
                    restantes=self.remaining, ok=self.ok,
                    segundos=round(self.seconds, 2), erro=self.error)


@dataclass
class CleanReport:
    source: str = ""
    copy: str = ""
    started: str = ""
    finished: str = ""
    copy_method: str = ""
    results: list = field(default_factory=list)
    preview: list = field(default_factory=list)
    cancelled: bool = False
    fatal: str = ""

    @property
    def totals(self) -> dict:
        return dict(
            tabelas=len(self.results),
            linhas_antes=sum(r.total for r in self.results),
            apagadas=sum(r.deleted for r in self.results),
            mantidas=sum(r.remaining for r in self.results),
            com_erro=sum(1 for r in self.results if not r.ok),
            segundos=round(sum(r.seconds for r in self.results), 2),
        )

    def as_dict(self) -> dict:
        return dict(origem=self.source, copia=self.copy, metodo=self.copy_method,
                    inicio=self.started, fim=self.finished, cancelado=self.cancelled,
                    fatal=self.fatal, totais=self.totals,
                    tabelas=[r.as_dict() for r in self.results],
                    pre_visualizacao=[p.as_dict() for p in self.preview])


def _not_sql(dialect: Dialect, cond: str) -> str:
    """Nega a condição tratando NULL como 'não manter' (ou seja, apaga)."""
    if dialect.name == "firebird":
        return f"NOT ({cond})"
    if dialect.name == "postgres":
        return f"NOT COALESCE(({cond}), false)"
    return f"NOT COALESCE(({cond}), 0)"


class Cleaner:
    def __init__(self, dialect: Dialect, log=None, progress=None):
        self.dialect = dialect
        self._log = log or (lambda lvl, msg: None)
        self._progress = progress or (lambda name, pct, msg: None)
        self.report = CleanReport()

    # ------------------------------------------------------------------ aux
    def _connect(self):
        return self.dialect.connect()

    def tables(self) -> list[Table]:
        conn = self._connect()
        try:
            out = []
            for t in self.dialect.list_tables(conn):
                if t.kind != "table":
                    continue
                try:
                    t.row_count = self.dialect.count_rows(conn, t)
                except Exception:
                    t.row_count = None
                out.append(t)
            return out
        finally:
            self.dialect.close(conn)

    def _count(self, conn, table: Table, cond: str = "") -> int:
        sql = f"SELECT COUNT(*) FROM {self.dialect.qualified(table)}"
        if cond:
            sql += f" WHERE ({cond})"
        cur = conn.cursor()
        try:
            cur.execute(sql)
            return int(cur.fetchone()[0])
        finally:
            cur.close()

    # ------------------------------------------------------------ preview
    def preview(self, rules: list[CleanRule]) -> list[CleanPreview]:
        conn = self._connect()
        out = []
        try:
            for rule in rules:
                p = CleanPreview(table=rule.table)
                try:
                    t = Table(name=rule.table)
                    self.dialect.describe_table(conn, t)
                    p.total = self._count(conn, t)
                    p.keep = self._count(conn, t, rule.keep) if rule.keep else 0
                    p.delete = p.total - p.keep
                except Exception as exc:
                    p.error = str(exc)[:300]
                out.append(p)
        finally:
            self.dialect.close(conn)
        self.report.preview = out
        return out

    # --------------------------------------------------------------- cópia
    def make_copy(self, dest: str) -> tuple[Dialect, str]:
        """Cria uma cópia independente e devolve (dialeto, descrição) para ela."""
        name = self.dialect.name
        params = dict(self.dialect.params)
        src_db = str(params.get("database", "")).strip()
        if not dest:
            raise DialectError("Indique o destino da cópia (ficheiro ou nome da base).")

        if name == "sqlite":
            if os.path.abspath(dest) == os.path.abspath(src_db):
                raise DialectError("A cópia tem de ter um nome diferente da base original.")
            shutil.copy2(src_db, dest)
            self.report.copy_method = "cópia de ficheiro"
            return get_dialect("sqlite", dict(database=dest)), dest

        if name == "firebird":
            host = str(params.get("host", "")).strip()
            local_host = host in ("", "localhost", "127.0.0.1", "::1")
            if local_host and os.path.exists(src_db):
                if os.path.abspath(dest) == os.path.abspath(src_db):
                    raise DialectError("A cópia tem de ter um nome diferente da base original.")
                shutil.copy2(src_db, dest)
                if os.name != "nt":
                    try:
                        os.chmod(dest, 0o666)   # o serviço do Firebird tem de ler/escrever
                    except OSError:
                        pass
                self.report.copy_method = "cópia de ficheiro (.fdb)"
            else:
                gbak = find_tool("gbak")
                if not gbak:
                    raise DialectError("gbak não encontrado para copiar a base remota. "
                                       "Instale as ferramentas do Firebird.")
                dsn = f"{host}/{params.get('port') or 3050}:{src_db}"
                creds = ["-user", str(params.get("user") or "SYSDBA"),
                         "-password", str(params.get("password") or "masterkey")]
                tmp = tempfile.mkdtemp(prefix="dbmover_")
                fbk = os.path.join(tmp, "copia.fbk")
                self._log("INFO", f"gbak: backup de {dsn} …")
                self._run([gbak, "-b", "-g", dsn, fbk] + creds)
                self._log("INFO", f"gbak: restauro para {dest} …")
                self._run([gbak, "-c", fbk, dest] + creds)
                self.report.copy_method = "gbak (backup + restauro)"
            p2 = dict(params)
            p2["database"] = dest
            return get_dialect("firebird", p2), dest

        if name == "postgres":
            admin = dict(params)
            admin["database"] = params.get("maintenance_db") or "postgres"
            conn = get_dialect("postgres", admin).connect()
            try:
                cur = conn.cursor()
                cur.execute(f"CREATE DATABASE {self.dialect.quote(dest)} TEMPLATE "
                            f"{self.dialect.quote(src_db)}")
                conn.commit()
            finally:
                conn.close()
            self.report.copy_method = "CREATE DATABASE … TEMPLATE"
            p2 = dict(params)
            p2["database"] = dest
            return get_dialect("postgres", p2), dest

        raise DialectError(
            f"{self.dialect.label}: a cópia automática ainda não está implementada. "
            "Crie a cópia com a ferramenta do SGBD (mysqldump / BACKUP DATABASE) e depois "
            "aponte a DBMover para a cópia com as mesmas credenciais.")

    def _run(self, args: list[str], timeout: int = 7200) -> str:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace")
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        if proc.returncode != 0:
            raise DialectError(f"{os.path.basename(args[0])} falhou ({proc.returncode}): "
                               f"{out.strip()[:600]}")
        return out.strip()

    # ------------------------------------------------------------ execução
    def order(self, rules: list[CleanRule]) -> list[CleanRule]:
        """Filhos antes dos pais: evita violar chaves estrangeiras ao apagar."""
        conn = self._connect()
        try:
            tables = []
            for rule in rules:
                t = Table(name=rule.table)
                self.dialect.describe_table(conn, t)
                tables.append(t)
        finally:
            self.dialect.close(conn)
        by_name = {t.name.lower(): t for t in tables}
        ordered: list[Table] = []
        seen: set[str] = set()

        def visit(t: Table, stack: set):
            key = t.name.lower()
            if key in seen or key in stack:
                return
            stack.add(key)
            for child in tables:
                if any(fk.ref_table.lower() == key for fk in child.fks) and child.name.lower() != key:
                    visit(child, stack)
            stack.discard(key)
            seen.add(key)
            ordered.append(t)

        for t in tables:
            visit(t, set())
        rank = {t.name.lower(): i for i, t in enumerate(ordered)}
        return sorted(rules, key=lambda r: rank.get(r.table.lower(), 0))

    def _children(self, conn, dialect, table: str) -> list[str]:
        """Tabelas que têm chave estrangeira para a tabela indicada."""
        out = []
        try:
            for t in dialect.list_tables(conn):
                if t.kind != "table" or t.name.lower() == table.lower():
                    continue
                dialect.describe_table(conn, t)
                if any(fk.ref_table.lower() == table.lower() for fk in t.fks):
                    out.append(t.name)
        except Exception:
            pass
        return out

    def run(self, rules: list[CleanRule], dest_copy: str, dry_run: bool = False) -> CleanReport:
        self.report.started = datetime.now().isoformat(timespec="seconds")
        self.report.source = f"{self.dialect.label} · {self.dialect.params.get('database')}"
        try:
            self._log("INFO", "A pré-visualizar (nada é alterado nesta fase)…")
            preview = {p.table: p for p in self.preview(rules)}
            for p in preview.values():
                if p.error:
                    self._log("WARN", f"{p.table}: {p.error}")
                else:
                    self._log("INFO", f"{p.table}: {p.total} linhas · manter {p.keep} · "
                                      f"apagar {p.delete}")
            if dry_run:
                self.report.finished = datetime.now().isoformat(timespec="seconds")
                self._log("WARN", "Simulação: nenhuma cópia foi criada e nada foi apagado.")
                return self.report

            self._log("INFO", f"A criar cópia do banco em {dest_copy} …")
            copy_dialect, descr = self.make_copy(dest_copy)
            self.report.copy = descr
            self._log("OK", f"Cópia criada ({self.report.copy_method}): {descr}")

            conn = copy_dialect.connect()
            try:
                ordered = self.order(rules)
                for i, rule in enumerate(ordered, 1):
                    self._progress(rule.table, (i - 1) / max(1, len(ordered)), "a limpar…")
                    res = CleanResult(table=rule.table, keep_filter=rule.keep)
                    t0 = time.time()
                    try:
                        t = Table(name=rule.table)
                        copy_dialect.describe_table(conn, t)
                        res.total = self._count(conn, t)
                        res.expected_keep = self._count(conn, t, rule.keep) if rule.keep else 0
                        sql = (f"DELETE FROM {copy_dialect.qualified(t)}"
                               + (f" WHERE {_not_sql(copy_dialect, rule.keep)}" if rule.keep else ""))
                        cur = conn.cursor()
                        try:
                            self._log("DEBUG", f"  {sql}")
                            cur.execute(sql)
                            res.deleted = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
                        finally:
                            cur.close()
                        conn.commit()
                        res.remaining = self._count(conn, t)
                        res.deleted = res.total - res.remaining
                        if rule.keep and res.remaining != res.expected_keep:
                            res.ok = False
                            res.error = (f"esperadas {res.expected_keep} linhas mantidas, "
                                         f"ficaram {res.remaining} — reveja o filtro (valores NULL?)")
                    except Exception as exc:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                        res.ok = False
                        msg = str(exc)
                        if "foreign key" in msg.lower():
                            children = self._children(conn, copy_dialect, rule.table)
                            msg += ("\nExistem linhas dependentes" +
                                    (f" em {', '.join(children)}" if children else "") +
                                    " — inclua essa(s) tabela(s) na limpeza (com o filtro "
                                    "adequado) ou apague primeiro os filhos.")
                        res.error = msg[:700]
                    res.seconds = time.time() - t0
                    self.report.results.append(res)
                    self._log("OK" if res.ok else "ERROR",
                              f"{rule.table}: {res.deleted} apagadas, {res.remaining} mantidas"
                              + ("" if res.ok else f" — {res.error}"))
                    self._progress(rule.table, i / max(1, len(ordered)), "concluída")
            finally:
                copy_dialect.close(conn)
        except Exception as exc:
            self.report.fatal = str(exc)
            self._log("ERROR", f"Limpeza interrompida: {exc}")
        finally:
            self.report.finished = datetime.now().isoformat(timespec="seconds")
        return self.report


# --------------------------------------------------------------------- relatório
def write_clean_report(rep: CleanReport, base_path: str) -> dict:
    import json
    base = os.path.splitext(base_path)[0]
    data = rep.as_dict()
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, default=str)

    t = rep.totals
    lines = ["=" * 78, " DBMover — relatório de limpeza", "=" * 78,
             f"Base de origem : {rep.source}",
             f"Cópia limpa    : {rep.copy}  ({rep.copy_method or '—'})",
             f"Início/Fim     : {rep.started} / {rep.finished}", "-" * 78,
             f"{'Tabela':30} {'Antes':>8} {'Apagadas':>9} {'Mantidas':>9} {'Estado':>8}",
             "-" * 78]
    for r in rep.results:
        lines.append(f"{r.table[:30]:30} {r.total:>8} {r.deleted:>9} {r.remaining:>9} "
                     f"{('OK' if r.ok else 'ERRO'):>8}")
    lines += ["-" * 78,
              f"{'TOTAL':30} {t['linhas_antes']:>8} {t['apagadas']:>9} {t['mantidas']:>9}",
              "", "A base original NÃO foi alterada — só a cópia."]
    if rep.fatal:
        lines += ["", f"FALHA: {rep.fatal}"]
    for r in rep.results:
        if not r.ok:
            lines.append(f"  [{r.table}] {r.error}")
    with open(base + ".txt", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    rows = "".join(
        f"<tr class='{'' if r.ok else 'err'}'><td>{r.table}</td><td class='n'>{r.total}</td>"
        f"<td class='n'>{r.deleted}</td><td class='n'>{r.remaining}</td>"
        f"<td>{'OK' if r.ok else 'Erro'}</td><td>{r.keep_filter or '—'}</td></tr>"
        for r in rep.results)
    html_doc = f"""<!doctype html><html lang="pt"><head><meta charset="utf-8">
<title>DBMover — limpeza</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:32px;background:#f7f9fc;color:#1c2430}}
table{{border-collapse:collapse;width:100%;background:#fff;font-size:13px;border:1px solid #dde5ee}}
th,td{{padding:7px 10px;border-bottom:1px solid #eef2f7;text-align:left}}
th{{background:#eef4fb}} td.n{{text-align:right}} tr.err td{{background:#fdeceb}}
.badge{{background:#e6f6ea;color:#17663a;padding:6px 12px;border-radius:8px;display:inline-block}}
</style></head><body>
<h1>DBMover — relatório de limpeza</h1>
<p class="badge">A base original não foi alterada</p>
<p>Origem: <b>{rep.source}</b><br>Cópia limpa: <b>{rep.copy}</b> ({rep.copy_method})<br>
Início/Fim: {rep.started} / {rep.finished}</p>
<table><thead><tr><th>Tabela</th><th>Linhas antes</th><th>Apagadas</th><th>Mantidas</th>
<th>Estado</th><th>Filtro (linhas mantidas)</th></tr></thead><tbody>{rows}</tbody></table>
<p>Total: {t['linhas_antes']} linhas · {t['apagadas']} apagadas · {t['mantidas']} mantidas.</p>
</body></html>"""
    with open(base + ".html", "w", encoding="utf-8") as fh:
        fh.write(html_doc)
    return dict(json=base + ".json", txt=base + ".txt", html=base + ".html")
