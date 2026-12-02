"""Planeamento: mapeia colunas, valida obrigatórios e ordena por dependências."""
from __future__ import annotations

from typing import Iterable, Optional

from .dialects.base import Dialect
from .model import ColumnPair, Table, TablePlan, TransferOptions


class PlanError(Exception):
    pass


def _norm(name: str) -> str:
    return (name or "").strip().lower()


def _map_name(name: str, table: str, opts: TransferOptions) -> str:
    """Aplica o mapa explícito da tabela e depois as regras de prefixo."""
    explicit = {_norm(k): v for k, v in (opts.column_map or {}).items()}
    for tkey, mapping in explicit.items():
        if tkey in ("*", _norm(table)):
            for src_col, tgt_col in mapping.items():
                if _norm(src_col) == _norm(name):
                    return tgt_col
    out = name
    for rule in sorted(opts.prefix_map or [], key=lambda r: -len(r[0])):
        if out.upper().startswith(rule[0].upper()):
            out = rule[1] + out[len(rule[0]):]
            break
    return out


def match_columns(src: Table, dst: Table, opts: TransferOptions) -> tuple[list[ColumnPair], list[str], list[str]]:
    """Casa colunas pelo nome (sem diferenciar maiúsculas/minúsculas), com mapeamento."""
    src_map = {_norm(_map_name(c.name, src.name, opts)): c for c in src.columns if not c.computed}
    pairs: list[ColumnPair] = []
    used: set[str] = set()
    for dcol in dst.columns:
        if dcol.computed:
            continue
        key = _norm(dcol.name)
        scol = src_map.get(key)
        if scol is not None:
            pairs.append(ColumnPair(source=scol.name, target=dcol.name))
            used.add(key)
    mapped_targets = {_norm(p.target) for p in pairs}
    missing_in_target = [c.name for c in src.columns if not c.computed
                         and _norm(_map_name(c.name, src.name, opts)) not in mapped_targets]
    missing_in_source = [c.name for c in dst.columns if not c.computed and _norm(c.name) not in used]
    return pairs, missing_in_target, missing_in_source


def build_plan(src_dialect: Dialect, src_conn, dst_dialect: Dialect, dst_conn,
               tables: Iterable[str], opts: TransferOptions,
               progress=None) -> list[TablePlan]:
    """Constrói o plano completo (sem executar)."""
    src_tables = {t.name: t for t in src_dialect.list_tables(src_conn)}
    dst_tables = {t.name: t for t in dst_dialect.list_tables(dst_conn)}
    dst_lower = {_norm(k): v for k, v in dst_tables.items()}
    plans: list[TablePlan] = []

    for name in tables:
        st = src_tables.get(name)
        if not st:
            raise PlanError(f"Tabela '{name}' não existe na origem.")
        if st.kind == "view" and not opts.include_views:
            continue
        src_dialect.describe_table(src_conn, st)
        dt = dst_tables.get(name) or dst_lower.get(_norm(name))
        if dt is not None:
            dst_dialect.describe_table(dst_conn, dt)
        elif opts.create_missing_tables:
            dt = Table(name=st.name, schema=st.schema if dst_dialect.supports_schema else None,
                       columns=st.columns, pk=st.pk)
        else:
            raise PlanError(f"Tabela '{name}' não existe no destino "
                            f"(ative 'criar tabelas em falta' ou escolha outra).")
        if dt is None:
            raise PlanError(f"Tabela '{name}' não existe no destino.")

        pairs, missing_t, missing_s = match_columns(st, dt, opts)
        if not pairs:
            plans.append(TablePlan(table=name, schema=st.schema, pairs=[], target_table=dt,
                                   source_table=st, missing_in_target=missing_t,
                                   missing_in_source=missing_s,
                                   warnings=["nenhuma coluna em comum — tabela ignorada "
                                             "(use o mapeamento de colunas se os nomes diferem)"]))
            continue
        mapped = {_norm(p.target) for p in pairs}
        required = [c.name for c in dt.columns
                    if not c.nullable and not c.computed and not c.identity
                    and _norm(c.name) not in mapped]
        fills: list[dict] = []
        fills_cfg = {_norm(k): v for k, v in (opts.fill_columns or {}).items()}
        for tkey in ("*", _norm(name)):
            for col, val in (fills_cfg.get(tkey) or {}).items():
                dcol = dt.column(col)
                if dcol is None or dcol.computed:
                    continue
                if _norm(dcol.name) in mapped:
                    continue          # já vem da origem
                if isinstance(val, str) and val.startswith("@seq:"):
                    fills.append(dict(column=dcol.name, kind="seq", value=val[5:]))
                else:
                    fills.append(dict(column=dcol.name, kind="const", value=val))
                required = [r for r in required if _norm(r) != _norm(dcol.name)]
        warnings = []
        if missing_t:
            warnings.append(f"{len(missing_t)} coluna(s) da origem sem destino: {', '.join(missing_t[:6])}"
                            + (" ..." if len(missing_t) > 6 else ""))
        if required:
            warnings.append(f"{len(required)} coluna(s) obrigatória(s) sem origem: {', '.join(required[:6])}")
        if not dt.pk:
            warnings.append("tabela sem chave primária: estratégia 'ignorar duplicados' não se aplica")
        plans.append(TablePlan(table=name, schema=st.schema, pairs=pairs, target_table=dt,
                               source_table=st, missing_in_target=missing_t,
                               missing_in_source=missing_s,
                               required_without_default=required, fill=fills,
                               create_missing=(dt not in dst_tables.values()),
                               warnings=warnings))
        if progress:
            progress(name)

    return order_by_dependencies(plans)


def order_by_dependencies(plans: list[TablePlan]) -> list[TablePlan]:
    """Ordena pais antes dos filhos (só entre as tabelas selecionadas)."""
    by_name = {_norm(p.table): p for p in plans}
    deps: dict[str, set[str]] = {}
    for p in plans:
        refs = set()
        for fk in p.target_table.fks:
            ref = _norm(fk.ref_table)
            if ref in by_name and ref != _norm(p.table):
                refs.add(ref)
        deps[_norm(p.table)] = refs

    ordered: list[TablePlan] = []
    seen: set[str] = set()
    visiting: set[str] = set()

    def visit(key: str, chain: list[str]):
        if key in seen:
            return
        if key in visiting:            # ciclo de FKs: resolve mantendo a ordem atual
            return
        visiting.add(key)
        for dep in sorted(deps.get(key, ())):
            visit(dep, chain + [key])
        visiting.discard(key)
        seen.add(key)
        ordered.append(by_name[key])

    for p in plans:
        visit(_norm(p.table), [])
    return ordered


def plan_summary(plans: list[TablePlan]) -> dict:
    return dict(
        tabelas=len(plans),
        com_erro=[p.table for p in plans if not p.pairs],
        com_aviso=[p.table for p in plans if p.warnings],
        colunas_mapeadas=sum(len(p.pairs) for p in plans),
        colunas_perdidas=sum(len(p.missing_in_target) for p in plans),
    )
