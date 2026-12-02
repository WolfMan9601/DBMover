"""Motor de transferência: copia dados entre dois bancos, tabela a tabela."""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, date, time as dtime
from decimal import Decimal
from typing import Any, Callable, Iterable, Optional

from .dialects.base import Dialect, DialectError
from .model import TablePlan, TableResult, TransferCancelled, TransferOptions
from .planner import PlanError, build_plan

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "OK")


@dataclass
class RunReport:
    source: str = ""
    target: str = ""
    started: str = ""
    finished: str = ""
    options: dict = field(default_factory=dict)
    plan: dict = field(default_factory=dict)
    tables: list[TableResult] = field(default_factory=list)
    verification: dict = field(default_factory=dict)
    cancelled: bool = False
    fatal: str = ""
    dry_run: bool = False

    @property
    def totals(self) -> dict:
        return dict(
            tabelas=len(self.tables),
            linhas_origem=sum(t.source_rows for t in self.tables),
            inseridas=sum(t.inserted for t in self.tables),
            atualizadas=sum(t.updated for t in self.tables),
            ignoradas=sum(t.skipped for t in self.tables),
            falhadas=sum(t.failed for t in self.tables),
            com_erro=sum(1 for t in self.tables if t.status == "error"),
            segundos=round(sum(t.seconds for t in self.tables), 2),
        )

    def as_dict(self) -> dict:
        return dict(source=self.source, target=self.target, started=self.started,
                    finished=self.finished, options=self.options, plan=self.plan,
                    dry_run=self.dry_run, cancelled=self.cancelled, fatal=self.fatal,
                    totals=self.totals, verification=self.verification,
                    tables=[t.as_dict() for t in self.tables])


class Engine:
    def __init__(self, src: Dialect, dst: Dialect, opts: TransferOptions,
                 log: Optional[Callable[[str, str], None]] = None,
                 progress: Optional[Callable[[str, float, str], None]] = None,
                 cancel: Optional[threading.Event] = None):
        self.src = src
        self.dst = dst
        self.opts = opts
        self._log = log or (lambda level, msg: None)
        self._progress = progress or (lambda name, pct, msg: None)
        self.cancel = cancel or threading.Event()
        self.src_conn = None
        self.dst_conn = None
        self.plans: list[TablePlan] = []
        self.report = RunReport(dry_run=opts.dry_run)

    # ------------------------------------------------------------------ util
    def log(self, level: str, msg: str) -> None:
        try:
            self._log(level, msg)
        except Exception:
            pass

    def _check_cancel(self) -> None:
        if self.cancel.is_set():
            raise TransferCancelled("Transferência cancelada pelo utilizador.")

    @staticmethod
    def _adapters(dialect: Dialect, column) -> tuple[Any, ...]:
        """Adaptadores leves: Decimal→float quando o destino é real."""
        if column is not None and column.kind in ("float",):
            return (Decimal, float)
        return ()

    # -------------------------------------------------------------- conexões
    def connect(self) -> None:
        self.log("INFO", f"A ligar à origem: {self.src.label} …")
        self.src_conn = self.src.connect()
        self.report.source = self.src.describe_connection(self.src_conn)
        self.log("OK", f"Origem: {self.report.source}")
        self.log("INFO", f"A ligar ao destino: {self.dst.label} …")
        self.dst_conn = self.dst.connect()
        self.report.target = self.dst.describe_connection(self.dst_conn)
        self.log("OK", f"Destino: {self.report.target}")

    def close(self) -> None:
        for conn, d in ((self.src_conn, self.src), (self.dst_conn, self.dst)):
            if conn is not None:
                try:
                    d.close(conn)
                except Exception:
                    pass
        self.src_conn = self.dst_conn = None

    # ------------------------------------------------------------- planeamento
    def prepare(self, tables: Iterable[str]) -> list[TablePlan]:
        tables = list(tables)
        self.log("INFO", f"A ler metadados de {len(tables)} tabela(s)…")
        self.plans = build_plan(self.src, self.src_conn, self.dst, self.dst_conn,
                                tables, self.opts,
                                progress=lambda n: self.log("DEBUG", f"  planeada: {n}"))
        for p in self.plans:
            state = "sem colunas comuns" if not p.pairs else f"{len(p.pairs)} colunas"
            self.log("INFO" if p.pairs else "WARN", f"  {p.table}: {state}")
            for w in p.warnings:
                self.log("WARN", f"    {p.table}: {w}")
        self.report.plan = dict(
            tabelas=[p.table for p in self.plans],
            colunas={p.table: len(p.pairs) for p in self.plans},
            colunas_sem_destino={p.table: p.missing_in_target for p in self.plans if p.missing_in_target},
            criar_tabelas=[p.table for p in self.plans if p.create_missing],
        )
        return self.plans

    # ------------------------------------------------------------------- DDL
    def create_tables(self) -> None:
        for p in self.plans:
            if not p.create_missing:
                continue
            cols = [c for c in p.source_table.columns if not c.computed]
            sql = self.dst.create_table_sql(p.source_table, cols)
            self.log("INFO", f"A criar tabela {p.table} no destino…")
            cur = self.dst_conn.cursor()
            try:
                cur.execute(sql)
                self.dst_conn.commit()
                p.create_missing = False
                self.log("OK", f"Tabela {p.table} criada.")
            except Exception as exc:
                self.dst_conn.rollback()
                raise DialectError(f"Falha ao criar a tabela {p.table}: {exc}") from exc
            finally:
                cur.close()

    # ---------------------------------------------------------------- chaves
    def _load_key_index(self, plan: TablePlan) -> Optional[set]:
        keys = plan.key
        if not keys:
            return None
        tgt = plan.target_table
        sql = (f"SELECT {', '.join(self.dst.quote(k) for k in keys)} "
               f"FROM {self.dst.qualified(tgt)}")
        try:
            cur = self.dst_conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
            cur.close()
            if len(rows) > 2_000_000:
                self.log("WARN", f"{plan.table}: índice de chaves grande ({len(rows)}); "
                                 "a usar consultas por linha.")
                return None
            return {self._key(row) for row in rows}
        except Exception as exc:
            self.log("DEBUG", f"{plan.table}: não foi possível pré-carregar chaves ({exc}); "
                              "consulta por linha.")
            return None

    @staticmethod
    def _key(row) -> tuple:
        return tuple(row) if isinstance(row, (list, tuple)) else (row,)

    def _exists(self, plan: TablePlan, keyvals: tuple) -> bool:
        keys = plan.key
        if not keys:
            return False
        where = " AND ".join(f"{self.dst.quote(k)} = {self.dst.placeholder()}" for k in keys)
        sql = f"SELECT 1 FROM {self.dst.qualified(plan.target_table)} WHERE {where}"
        cur = self.dst_conn.cursor()
        try:
            cur.execute(sql, keyvals)
            return cur.fetchone() is not None
        finally:
            cur.close()

    # --------------------------------------------------------------- SQL DML
    def _insert_sql(self, plan: TablePlan, cols: list[str]) -> str:
        return self.dst.insert_sql(plan.target_table, cols)

    def _update_sql(self, plan: TablePlan, cols: list[str]) -> Optional[str]:
        keys = {k.lower() for k in plan.key}
        sets = [c for c in cols if c.lower() not in keys]
        if not sets or not plan.key:
            return None
        set_sql = ", ".join(f"{self.dst.quote(c)} = {self.dst.placeholder()}" for c in sets)
        where = " AND ".join(f"{self.dst.quote(k)} = {self.dst.placeholder()}" for k in plan.key)
        return (f"UPDATE {self.dst.qualified(plan.target_table)} SET {set_sql} WHERE {where}",
                sets)

    def _delete_sql(self, plan: TablePlan) -> str:
        where = " AND ".join(f"{self.dst.quote(k)} = {self.dst.placeholder()}" for k in plan.key)
        return f"DELETE FROM {self.dst.qualified(plan.target_table)} WHERE {where}"

    def _key_positions(self, plan: TablePlan) -> list[int]:
        """Posições (na ordem de plan.key) das colunas de chave dentro de pairs."""
        pos = []
        for k in plan.key:
            for i, p in enumerate(plan.pairs):
                if p.target.lower() == k.lower():
                    pos.append(i)
                    break
        return pos

    # ------------------------------------------------------------- execução
    def run(self, tables: Iterable[str]) -> RunReport:
        self.report.started = datetime.now().isoformat(timespec="seconds")
        self.report.options = self.opts.__dict__.copy()
        t_start = time.time()
        try:
            self.connect()
            self.prepare(tables)
            if not self.plans:
                self.log("WARN", "Nenhuma tabela para transferir.")
                return self.report
            if self.opts.create_missing_tables and not self.opts.dry_run:
                self.create_tables()
            for i, plan in enumerate(self.plans, 1):
                self._check_cancel()
                self.report.tables.append(self._copy_table(plan, i))
                if self.opts.commit_each_table and not self.opts.dry_run:
                    self.dst_conn.commit()
            if self.opts.sync_sequences and not self.opts.dry_run:
                self._sync_sequences()
            if self.opts.verify and not self.opts.dry_run:
                self.verify()
        except TransferCancelled as exc:
            self.report.cancelled = True
            self.log("WARN", str(exc))
            self._safe_rollback()
        except (DialectError, PlanError) as exc:
            self.report.fatal = str(exc)
            self.log("ERROR", str(exc))
            self._safe_rollback()
        except Exception as exc:  # falha inesperada: nunca esconder
            self.report.fatal = f"{exc}"
            self.log("ERROR", f"Falha inesperada: {exc}")
            self.log("DEBUG", traceback.format_exc())
            self._safe_rollback()
        finally:
            self.report.finished = datetime.now().isoformat(timespec="seconds")
            self.report.options["duracao_total"] = round(time.time() - t_start, 2)
            self.close()
        return self.report

    def _safe_rollback(self) -> None:
        try:
            if self.dst_conn:
                self.dst_conn.rollback()
        except Exception:
            pass

    # --------------------------------------------------------- uma tabela
    def _copy_table(self, plan: TablePlan, index: int) -> TableResult:
        res = TableResult(table=plan.table, status="running")
        t0 = time.time()
        try:
            if not plan.pairs:
                res.status = "skipped"
                res.message = "sem colunas em comum"
                self.log("WARN", f"[{index}/{len(self.plans)}] {plan.table}: ignorada (sem colunas em comum).")
                return res
            if not plan.key and self.opts.conflict in ("skip", "update", "replace"):
                if self.opts.conflict != "insert":
                    self.log("WARN", f"{plan.table}: sem chave primária mapeada; "
                                     "duplicados não serão detetados (modo inserção).")

            cols = [p.target for p in plan.pairs] + [f["column"] for f in plan.fill]
            if plan.fill:
                self.log("INFO", f"{plan.table}: {len(plan.fill)} coluna(s) preenchida(s) "
                                 f"automaticamente: {', '.join(f['column'] for f in plan.fill)}")
            self.log("INFO", f"[{index}/{len(self.plans)}] {plan.table}: {len(cols)} colunas, "
                             f"estratégia '{self.opts.conflict}'…")
            self._progress(plan.table, 0.0, "a contar linhas…")
            try:
                res.source_rows = self.src.count_rows(self.src_conn, plan.source_table) or 0
            except Exception:
                res.source_rows = 0

            if self.opts.dry_run:
                res.status = "ok"
                res.message = f"simulação: {res.source_rows} linhas a copiar"
                self.log("OK", f"{plan.table}: simulação — {res.source_rows} linhas.")
                return res

            key_idx = self._load_key_index(plan) if plan.key else None
            if plan.key and key_idx is None and self.opts.conflict in ("skip", "update", "replace"):
                self.log("DEBUG", f"{plan.table}: verificação de existência por consulta.")
            self._transfer_rows(plan, res, key_idx, cols)

            if res.failed and res.inserted == 0 and res.updated == 0 and res.skipped == 0:
                res.status = "error"
            elif res.failed:
                res.status = "warning"
            else:
                res.status = "ok"
            res.message = (f"{res.inserted} inseridas, {res.updated} atualizadas, "
                           f"{res.skipped} ignoradas, {res.failed} falhadas")
            self.log("OK" if res.status == "ok" else "WARN",
                     f"{plan.table}: {res.message} ({res.seconds:.1f}s)")
            self._progress(plan.table, 1.0, res.message)
            return res
        except TransferCancelled:
            res.status = "cancelled"
            res.message = "cancelada"
            raise
        except Exception as exc:
            res.status = "error"
            res.message = str(exc)
            res.errors.append({"tabela": plan.table, "erro": str(exc)})
            self.log("ERROR", f"{plan.table}: {exc}")
            self.log("DEBUG", traceback.format_exc())
            self._safe_rollback()
            return res
        finally:
            res.seconds = time.time() - t0

    def _transfer_rows(self, plan: TablePlan, res: TableResult,
                       key_idx: Optional[set], cols: list[str]) -> None:
        opts = self.opts
        src_cur = self.src_conn.cursor()
        dst_cur = self.dst_conn.cursor()
        sql = self.src.select_sql(plan.source_table, [p.source for p in plan.pairs])
        insert_sql = self._insert_sql(plan, cols)
        upd = self._update_sql(plan, [p.target for p in plan.pairs])
        update_sql, upd_cols = upd if upd else (None, [])
        delete_sql = self._delete_sql(plan) if plan.key else None
        key_pos = self._key_positions(plan)
        cols_meta = [plan.target_table.column(c) for c in cols]
        total = max(res.source_rows, 1)
        seen = 0
        triggers_off = False
        try:
            self.log("DEBUG", f"{plan.table}: {sql}")
            src_cur.execute(sql)
            before = getattr(self.dst, "before_insert", None)
            after = getattr(self.dst, "after_insert", None)
            triggers_off = False
            if opts.disable_triggers and self.dst.supports_triggers_toggle():
                n = self.dst.set_triggers_active(self.dst_conn, plan.target_table, False)
                triggers_off = n > 0
                if triggers_off:
                    self.log("WARN", f"{plan.table}: {n} trigger(s) desativado(s) durante a cópia.")
            if before:
                before(self.dst_conn, plan.target_table)
            while True:
                self._check_cancel()
                batch = src_cur.fetchmany(opts.batch_size)
                if not batch:
                    break
                rows = [tuple(self.dst.adapt_value(m, v) for m, v in zip(cols_meta, r)) for r in batch]
                if plan.fill:
                    rows = [r + tuple(self._fill_value(f) for f in plan.fill) for r in rows]
                self._apply_batch(plan, res, dst_cur, rows, key_idx, key_pos,
                                  insert_sql, update_sql, upd_cols, delete_sql)
                seen += len(rows)
                if key_idx is not None:
                    for r in rows:
                        key_idx.add(tuple(r[i] for i in key_pos))
                pct = min(0.99, seen / total)
                self._progress(plan.table, pct, f"{seen}/{res.source_rows or '?'}")
                if opts.commit_each_table:
                    self.dst_conn.commit()
                if opts.max_errors and res.failed >= opts.max_errors:
                    res.message = f"parado: limite de {opts.max_errors} erros atingido"
                    self.log("ERROR", f"{plan.table}: {res.message}")
                    break
                if opts.stop_on_error and res.failed:
                    res.message = "parado no primeiro erro"
                    self.log("ERROR", f"{plan.table}: {res.message}")
                    break
            if after:
                after(self.dst_conn, plan.target_table)
            if not opts.commit_each_table:
                self.dst_conn.commit()
        finally:
            try:
                if triggers_off:
                    n = self.dst.set_triggers_active(self.dst_conn, plan.target_table, True)
                    self.log("INFO", f"{plan.table}: {n} trigger(s) reativado(s).")
            except Exception as exc:
                self.log("ERROR", f"{plan.table}: falha ao reativar triggers ({exc}) — "
                                  "verifique manualmente.")
            try:
                src_cur.close()
            except Exception:
                pass
            try:
                dst_cur.close()
            except Exception:
                pass

    def _fill_value(self, f: dict) -> Any:
        if f.get("kind") == "seq":
            return self.dst.next_sequence_value(self.dst_conn, f["value"])
        return f.get("value")

    def _apply_batch(self, plan, res, cur, rows, key_idx, key_pos,
                     insert_sql, update_sql, upd_cols, delete_sql) -> None:
        opts = self.opts
        inserts: list[tuple] = []
        updates: list[tuple] = []
        deletes: list[tuple] = []
        keys = plan.key
        for r in rows:
            kv = tuple(r[i] for i in key_pos)
            if opts.conflict == "insert" or not keys:
                inserts.append(r)
                continue
            exists = (kv in key_idx) if key_idx is not None else self._exists(plan, kv)
            if not exists:
                inserts.append(r)
            elif opts.conflict == "skip":
                res.skipped += 1
            elif opts.conflict == "update":
                if update_sql:
                    updates.append(tuple(r[i] for i in range(len(r)) if i not in key_pos) + kv)
                else:
                    res.skipped += 1
            elif opts.conflict == "replace":
                deletes.append(kv)
                inserts.append(r)
        sp = f"sp_b{abs(hash(plan.table)) % 100000}"
        try:
            self.dst.savepoint(cur, sp)
            if deletes:
                cur.executemany(delete_sql, deletes)
            if updates:
                cur.executemany(update_sql, updates)
            if inserts:
                cur.executemany(insert_sql, inserts)
            self.dst.release_savepoint(cur, sp)
            res.inserted += len(inserts)
            res.updated += len(updates) + len(deletes)
        except Exception:
            # lote falhou: desfaz e repete linha a linha para isolar o erro
            try:
                self.dst.rollback_to(cur, sp)
            except Exception:
                self._safe_rollback()
                raise
            self.log("DEBUG", f"{plan.table}: lote rejeitado; a repetir linha a linha.")
            for r in rows:
                self._apply_row(plan, res, cur, r, key_pos, insert_sql, update_sql, upd_cols, delete_sql)

    def _apply_row(self, plan, res, cur, r, key_pos, insert_sql, update_sql, upd_cols, delete_sql) -> None:
        opts = self.opts
        kv = tuple(r[i] for i in key_pos)
        sp = f"sp_r{abs(hash(plan.table)) % 100000}"
        try:
            self.dst.savepoint(cur, sp)
            exists = False
            if opts.conflict != "insert" and plan.key:
                exists = self._exists(plan, kv)
            if exists and opts.conflict == "skip":
                res.skipped += 1
                return
            if exists and opts.conflict == "update" and update_sql:
                cur.execute(update_sql, tuple(r[i] for i in range(len(r)) if i not in key_pos) + kv)
                res.updated += 1
                return
            if exists and opts.conflict == "replace":
                cur.execute(delete_sql, kv)
            cur.execute(insert_sql, r)
            res.inserted += 1
            self.dst.release_savepoint(cur, sp)
        except Exception as exc:
            try:
                self.dst.rollback_to(cur, sp)
            except Exception:
                pass
            res.failed += 1
            if len(res.errors) < max(10, opts.max_errors):
                res.errors.append({"chave": list(kv), "erro": str(exc)[:400]})
            self.log("ERROR", f"{plan.table}: linha {kv} rejeitada — {str(exc)[:200]}")

    # --------------------------------------------------------- pós-processo
    def _sync_sequences(self) -> None:
        for plan in self.plans:
            if not plan.pairs:
                continue
            try:
                info = self.dst.sync_identity(self.dst_conn, plan.target_table)
                if info:
                    level = "WARN" if str(info).lower().startswith("aviso") else "INFO"
                    self.log(level, f"{plan.table}: sequência — {info}")
            except Exception as exc:
                self.log("WARN", f"{plan.table}: sequência não ajustada ({exc})")

    def verify(self) -> dict:
        self.log("INFO", "A verificar contagens e integridade referencial…")
        checks = []
        by_name = {p.table: p for p in self.plans}
        for res in self.report.tables:
            plan = by_name.get(res.table)
            if plan is None or not plan.pairs or res.status in ("skipped", "cancelled"):
                continue
            item = {"tabela": res.table, "origem": res.source_rows,
                    "inseridas": res.inserted, "atualizadas": res.updated,
                    "ignoradas": res.skipped, "falhadas": res.failed}
            processadas = res.inserted + res.updated + res.skipped + res.failed
            item["processadas"] = processadas
            item["contagem_ok"] = (processadas == res.source_rows) if res.source_rows else None
            try:
                item["total_destino"] = self.dst.count_rows(self.dst_conn, plan.target_table)
            except Exception as exc:
                item["total_destino"] = None
                item["erro"] = str(exc)
            orphan = self._orphans(plan)
            if orphan is not None:
                item["orfaos"] = orphan
            checks.append(item)
            flag = "" if item["contagem_ok"] in (True, None) and not item.get("orfaos") else "  ⚠"
            self.log("INFO", f"  {res.table}: origem {res.source_rows} · destino "
                             f"{item.get('total_destino')} · órfãos {item.get('orfaos', 'n/d')}{flag}")
        self.report.verification = dict(
            tabelas=checks,
            ok=all((c["contagem_ok"] is not False) and not c.get("orfaos") for c in checks),
        )
        self.log("OK" if self.report.verification["ok"] else "WARN",
                 "Verificação concluída: " + ("sem discrepâncias." if self.report.verification["ok"]
                                              else "há discrepâncias — ver relatório."))
        return self.report.verification

    def _orphans(self, plan: TablePlan) -> Optional[int]:
        tgt = plan.target_table
        mapped = {p.target.lower(): p.source for p in plan.pairs}
        total = 0
        found = False
        for fk in tgt.fks:
            if len(fk.columns) != 1 or not fk.ref_columns:
                continue
            child = fk.columns[0]
            if child.lower() not in mapped or not fk.ref_columns[0]:
                continue
            parent = fk.ref_table
            psql = (f"SELECT COUNT(*) FROM {self.dst.qualified(tgt)} c "
                    f"WHERE c.{self.dst.quote(child)} IS NOT NULL AND NOT EXISTS "
                    f"(SELECT 1 FROM {self.dst.qualified(parent)} p "
                    f"WHERE p.{self.dst.quote(fk.ref_columns[0])} = c.{self.dst.quote(child)})")
            try:
                cur = self.dst_conn.cursor()
                cur.execute(psql)
                total += int(cur.fetchone()[0])
                cur.close()
                found = True
            except Exception:
                try:
                    self.dst_conn.rollback()
                except Exception:
                    pass
        return total if found else None
