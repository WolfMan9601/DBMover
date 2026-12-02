"""Geração de relatórios da transferência (JSON, TXT e HTML)."""
from __future__ import annotations

import html
import json
import os
from datetime import datetime

from .engine import RunReport

STATUS_PT = {"ok": "OK", "warning": "Aviso", "error": "Erro", "skipped": "Ignorada",
             "cancelled": "Cancelada", "running": "Em curso", "pending": "Pendente"}
CONFLICT_PT = {"skip": "ignorar duplicados", "update": "atualizar existentes",
               "replace": "substituir existentes", "insert": "inserir tudo"}


def _fmt(n) -> str:
    if n is None:
        return "—"
    if isinstance(n, bool):
        return "sim" if n else "não"
    if isinstance(n, float):
        return f"{n:,.2f}".replace(",", " ").replace(".", ",")
    if isinstance(n, int):
        return f"{n:,}".replace(",", ".")
    return str(n)


def to_json(report: RunReport, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report.as_dict(), fh, ensure_ascii=False, indent=2, default=str)
    return path


def to_txt(report: RunReport, path: str) -> str:
    t = report.totals
    lines = []
    add = lines.append
    add("=" * 78)
    add(" DBMover — relatório de transferência")
    add("=" * 78)
    add(f"Origem  : {report.source}")
    add(f"Destino : {report.target}")
    add(f"Início  : {report.started}    Fim: {report.finished}")
    opts = report.options
    add(f"Modo    : {'SIMULAÇÃO (sem gravação)' if report.dry_run else 'transferência efetiva'} · "
        f"conflitos: {CONFLICT_PT.get(opts.get('conflict'), opts.get('conflict'))} · "
        f"lote: {opts.get('batch_size')}")
    if report.cancelled:
        add("ESTADO  : CANCELADA PELO UTILIZADOR")
    if report.fatal:
        add(f"FALHA   : {report.fatal}")
    add("-" * 78)
    add(f"{'Tabela':32} {'Origem':>8} {'Inser.':>8} {'Atual.':>7} {'Ignor.':>7} "
        f"{'Falhas':>7} {'Estado':>9}")
    add("-" * 78)
    for r in report.tables:
        add(f"{r.table[:32]:32} {_fmt(r.source_rows):>8} {_fmt(r.inserted):>8} "
            f"{_fmt(r.updated):>7} {_fmt(r.skipped):>7} {_fmt(r.failed):>7} "
            f"{STATUS_PT.get(r.status, r.status):>9}")
    add("-" * 78)
    add(f"{'TOTAL':32} {_fmt(t['linhas_origem']):>8} {_fmt(t['inseridas']):>8} "
        f"{_fmt(t['atualizadas']):>7} {_fmt(t['ignoradas']):>7} {_fmt(t['falhadas']):>7} "
        f"{_fmt(t['segundos']) + 's':>9}")
    if report.verification:
        add("")
        add(f"Verificação: {'SEM discrepâncias' if report.verification.get('ok') else 'COM discrepâncias'}")
        for c in report.verification.get("tabelas", []):
            add(f"  {c['tabela']}: origem {c.get('origem')} · destino {c.get('total_destino')} · "
                f"processadas {c.get('processadas')} · órfãos {c.get('orfaos', 'n/d')}")
    errs = [(r.table, e) for r in report.tables for e in r.errors]
    if errs:
        add("")
        add(f"Erros registados ({len(errs)} mostrados):")
        for table, e in errs[:60]:
            add(f"  [{table}] {e}")
    add("")
    add("Gerado por DBMover " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    text = "\n".join(lines)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    return path


def to_html(report: RunReport, path: str) -> str:
    t = report.totals
    opts = report.options
    e = html.escape
    rows = []
    for r in report.tables:
        cls = {"ok": "ok", "warning": "warn", "error": "err"}.get(r.status, "")
        rows.append(
            f"<tr class='{cls}'><td>{e(r.table)}</td><td class='n'>{_fmt(r.source_rows)}</td>"
            f"<td class='n'>{_fmt(r.inserted)}</td><td class='n'>{_fmt(r.updated)}</td>"
            f"<td class='n'>{_fmt(r.skipped)}</td><td class='n'>{_fmt(r.failed)}</td>"
            f"<td>{STATUS_PT.get(r.status, r.status)}</td>"
            f"<td class='n'>{r.seconds:.1f}s</td></tr>")
    ver = ""
    if report.verification:
        ok = report.verification.get("ok")
        ver_rows = "".join(
            f"<tr><td>{e(c['tabela'])}</td><td class='n'>{_fmt(c.get('origem'))}</td>"
            f"<td class='n'>{_fmt(c.get('processadas'))}</td><td class='n'>{_fmt(c.get('total_destino'))}</td>"
            f"<td class='n'>{_fmt(c.get('orfaos', '—'))}</td>"
            f"<td>{'OK' if c.get('contagem_ok') in (True, None) and not c.get('orfaos') else 'verificar'}</td></tr>"
            for c in report.verification.get("tabelas", []))
        ver = (f"<h2>Verificação</h2><p class='{'badge-ok' if ok else 'badge-warn'}'>"
               f"{'Sem discrepâncias' if ok else 'Há discrepâncias — ver tabela'}</p>"
               "<table><thead><tr><th>Tabela</th><th>Origem</th><th>Processadas</th>"
               "<th>Total no destino</th><th>Órfãos</th><th>Estado</th></tr></thead>"
               f"<tbody>{ver_rows}</tbody></table>")
    errs = [(r.table, x) for r in report.tables for x in r.errors]
    err_html = ""
    if errs:
        items = "".join(f"<li><b>{e(tb)}</b> — {e(json.dumps(x, ensure_ascii=False, default=str))}</li>"
                        for tb, x in errs[:80])
        err_html = f"<h2>Erros ({len(errs)})</h2><ul class='errors'>{items}</ul>"
    banner = ""
    if report.cancelled:
        banner = "<p class='badge-warn'>Transferência cancelada pelo utilizador</p>"
    elif report.fatal:
        banner = f"<p class='badge-err'>Falha: {e(report.fatal)}</p>"
    elif report.dry_run:
        banner = "<p class='badge-warn'>Simulação — nada foi gravado</p>"
    doc = f"""<!doctype html>
<html lang="pt"><head><meta charset="utf-8"><title>DBMover — relatório</title>
<style>
 body{{font-family:Segoe UI,Roboto,Arial,sans-serif;margin:32px;color:#1c2430;background:#f7f9fc}}
 h1{{margin:0 0 4px;font-size:24px}} h2{{font-size:17px;margin-top:28px}}
 .sub{{color:#5b6b7c;font-size:13px;margin-bottom:16px}}
 .cards{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}
 .card{{background:#fff;border:1px solid #dde5ee;border-radius:10px;padding:12px 16px;min-width:130px}}
 .card b{{display:block;font-size:22px}} .card span{{color:#5b6b7c;font-size:12px}}
 table{{border-collapse:collapse;width:100%;background:#fff;font-size:13px;
        border:1px solid #dde5ee;border-radius:10px;overflow:hidden}}
 th,td{{padding:7px 10px;border-bottom:1px solid #eef2f7;text-align:left}}
 th{{background:#eef4fb;font-weight:600}} td.n{{text-align:right;font-variant-numeric:tabular-nums}}
 tr.err td{{background:#fdeceb}} tr.warn td{{background:#fff8e6}}
 .badge-ok{{background:#e6f6ea;color:#17663a;padding:6px 12px;border-radius:8px;display:inline-block}}
 .badge-warn{{background:#fff4d6;color:#7a5600;padding:6px 12px;border-radius:8px;display:inline-block}}
 .badge-err{{background:#fde8e7;color:#8c1d18;padding:6px 12px;border-radius:8px;display:inline-block}}
 ul.errors{{font-size:12px;color:#7a2620}}
</style></head><body>
<h1>DBMover — relatório de transferência</h1>
<div class="sub">Gerado em {e(datetime.now().strftime('%d/%m/%Y %H:%M'))} ·
 origem: {e(report.source)} · destino: {e(report.target)}<br>
 modo: {'simulação' if report.dry_run else 'efetivo'} ·
 conflitos: {e(CONFLICT_PT.get(opts.get('conflict'), str(opts.get('conflict'))))} ·
 lote: {e(str(opts.get('batch_size')))} · duração: {_fmt(opts.get('duracao_total'))}s</div>
{banner}
<div class="cards">
 <div class="card"><b>{_fmt(t['tabelas'])}</b><span>tabelas</span></div>
 <div class="card"><b>{_fmt(t['linhas_origem'])}</b><span>linhas na origem</span></div>
 <div class="card"><b>{_fmt(t['inseridas'])}</b><span>inseridas</span></div>
 <div class="card"><b>{_fmt(t['atualizadas'])}</b><span>atualizadas</span></div>
 <div class="card"><b>{_fmt(t['ignoradas'])}</b><span>ignoradas</span></div>
 <div class="card"><b>{_fmt(t['falhadas'])}</b><span>falhadas</span></div>
</div>
<h2>Tabelas</h2>
<table><thead><tr><th>Tabela</th><th>Origem</th><th>Inseridas</th><th>Atualizadas</th>
<th>Ignoradas</th><th>Falhadas</th><th>Estado</th><th>Tempo</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
{ver}
{err_html}
</body></html>"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    return path


def write_all(report: RunReport, base_path: str) -> dict:
    """Grava .json, .txt e .html a partir de um caminho base (sem extensão)."""
    base = os.path.splitext(base_path)[0]
    return dict(json=to_json(report, base + ".json"),
                txt=to_txt(report, base + ".txt"),
                html=to_html(report, base + ".html"))
