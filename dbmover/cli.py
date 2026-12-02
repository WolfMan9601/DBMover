"""Linha de comandos da DBMover (equivalente à interface gráfica)."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, report as rep
from .cleaner import Cleaner, CleanRule, write_clean_report
from .dialects import driver_status, get_dialect, list_dialects
from .engine import Engine
from .maintenance import Maintainer
from .model import TransferOptions


def _parse_opts(pairs: list[str]) -> dict:
    out = {}
    for item in pairs or []:
        if "=" not in item:
            raise SystemExit(f"Opção inválida '{item}'. Use chave=valor.")
        k, v = item.split("=", 1)
        out[k.strip()] = v
    return out


def _log(level: str, msg: str) -> None:
    print(f"[{level:5}] {msg}", flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dbmover",
        description="DBMover — transfere dados entre bancos SQL (Firebird, PostgreSQL, MySQL, "
                    "SQL Server, SQLite, ODBC).")
    p.add_argument("--version", action="version", version=f"DBMover {__version__}")
    p.add_argument("--list-dialects", action="store_true", help="lista SGBDs suportados")
    p.add_argument("--list-tables", action="store_true", help="lista tabelas da origem")
    p.add_argument("--src-type", help="tipo da origem (firebird, postgres, mysql, mssql, sqlite, odbc)")
    p.add_argument("--dst-type", help="tipo do destino")
    p.add_argument("--src-opt", action="append", metavar="CHAVE=VALOR", help="parâmetro da origem")
    p.add_argument("--dst-opt", action="append", metavar="CHAVE=VALOR", help="parâmetro do destino")
    p.add_argument("--tables", help="tabelas separadas por vírgula")
    p.add_argument("--all-tables", action="store_true", help="todas as tabelas da origem")
    p.add_argument("--config", help="ficheiro JSON com toda a configuração")
    p.add_argument("--conflict", default="skip",
                   choices=["skip", "update", "replace", "insert"],
                   help="estratégia para linhas já existentes (padrão: skip)")
    p.add_argument("--batch-size", type=int, default=500)
    p.add_argument("--create-missing-tables", action="store_true")
    p.add_argument("--disable-triggers", action="store_true",
                   help="Firebird: desativa triggers durante a cópia")
    p.add_argument("--no-verify", action="store_true")
    p.add_argument("--no-sequences", action="store_true")
    p.add_argument("--stop-on-error", action="store_true")
    p.add_argument("--max-errors", type=int, default=200)
    p.add_argument("--dry-run", action="store_true", help="só simula, não grava")
    p.add_argument("--prefix-map", action="append", metavar="DE=PARA",
                   help="regra de prefixo de colunas, ex.: PRD_=PRO_")
    p.add_argument("--column-map", metavar="TABELA:ORIGEM=DESTINO", action="append",
                   help="renomeia uma coluna, ex.: PRODUTOD:PRD_ID=PRO_CODIGO")
    p.add_argument("--fill", metavar="TABELA:COLUNA=VALOR", action="append",
                   help="preenche coluna sem origem (@seq:GERADOR usa sequência)")
    p.add_argument("--report", help="caminho base do relatório (sem extensão)")
    p.add_argument("--json", action="store_true", help="imprime o resultado em JSON")
    p.add_argument("--list-ops", action="store_true",
                   help="lista as operações de manutenção do SGBD (usar com --src-type/--src-opt)")
    p.add_argument("--maintain", action="store_true",
                   help="executa operações de manutenção no banco indicado na origem")
    p.add_argument("--ops", default="recommended",
                   help="operações a executar, separadas por vírgula (padrão: recommended)")
    p.add_argument("--backup-file", default="", help="ficheiro de backup .fbk")
    p.add_argument("--restore-to", default="", help="base nova criada pelo restauro")
    p.add_argument("--clean", action="store_true",
                   help="limpa uma CÓPIA do banco da origem (o original nunca é alterado)")
    p.add_argument("--clean-tables", help="tabelas a limpar (vírgula) ou 'all'")
    p.add_argument("--keep", action="append", metavar="TABELA=CONDIÇÃO",
                   help="filtro SQL das linhas a MANTER, ex.: CLI=CLI_CODIGO IN (1,2)")
    p.add_argument("--copy-to", default="", help="caminho da cópia limpa a criar")
    p.add_argument("--profile", metavar="NOME",
                   help="perfil de transferência guardado na interface (origem, destino, "
                        "tabelas, opções e colunas a preencher)")
    p.add_argument("--clean-profile", metavar="NOME",
                   help="perfil de limpeza guardado (banco, tabelas, filtros e cópia)")
    p.add_argument("--list-profiles", action="store_true", help="lista os perfis guardados")
    p.add_argument("--converter", metavar="BASE.fdb",
                   help="converte uma base Firebird antiga (2.5) numa base nova 3.0")
    p.add_argument("--saida", metavar="NOVA.fdb", default="",
                   help="nome da base convertida (padrão: <base>_FB3.fdb)")
    p.add_argument("--guardar-backup", action="store_true",
                   help="mantém o .fbk intermédio ao lado da base nova")
    p.add_argument("--check-update", action="store_true",
                   help="consulta a última versão publicada no GitHub")
    p.add_argument("--update", action="store_true",
                   help="descarrega e instala a última versão (Windows)")
    p.add_argument("--repo", metavar="UTILIZADOR/REPO", default="",
                   help="repositório GitHub das atualizações (padrão: o oficial)")
    return p


def _run_tools(args, cfg, src_type, src_params) -> int | None:
    """Trata --list-ops, --maintain e --clean; devolve None se não aplicável."""
    if not (args.list_ops or args.maintain or args.clean):
        return None
    if not src_type:
        print("Informe --src-type (ou --config).", file=sys.stderr)
        return 2
    try:
        src = get_dialect(src_type, src_params)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2

    if args.list_ops:
        maint = Maintainer(src, log=_log)
        rec = set(maint.recommended())
        for op in maint.operations():
            mark = "★" if op.key in rec else ("!" if op.destructive else " ")
            print(f"{op.key:16} {mark} {op.label:34} {op.description}")
        return 0

    if args.maintain:
        maint = Maintainer(src, log=_log)
        keys = maint.recommended() if args.ops == "recommended" else [
            k.strip() for k in args.ops.split(",") if k.strip()]
        results = maint.run_many(keys, backup_path=args.backup_file,
                                 restore_to=args.restore_to)
        if args.json:
            print(json.dumps([r.as_dict() for r in results], ensure_ascii=False, indent=2,
                             default=str))
        return 0 if all(r.ok for r in results) else 1

    # --clean
    if not args.clean_tables:
        args.clean_tables = cfg.get("clean_tables", "")
    if not args.copy_to:
        args.copy_to = cfg.get("copy_to", "")
    if not args.keep:
        args.keep = list(cfg.get("keep") or [])
    if not args.clean_tables:
        print("Informe --clean-tables (lista ou 'all').", file=sys.stderr)
        return 2
    if not args.copy_to:
        print("Informe --copy-to (onde criar a cópia limpa).", file=sys.stderr)
        return 2
    keep = {}
    for item in args.keep or []:
        table, cond = item.split("=", 1)
        keep[table.strip().upper()] = cond.strip()
    cleaner = Cleaner(src, log=_log)
    names = (args.clean_tables or "").split(",")
    rules = []
    for name in names:
        name = name.strip()
        if not name:
            continue
        if name.lower() == "all":
            rules = [CleanRule(t.name, "") for t in cleaner.tables()]
            break
        rules.append(CleanRule(name, keep.get(name.upper(), "")))
    report = cleaner.run(rules, args.copy_to, dry_run=args.dry_run)
    base = args.report or os.path.join(
        os.path.expanduser("~"), ".dbmover", "relatorios",
        "limpeza_" + report.started.replace(":", "").replace("-", ""))
    os.makedirs(os.path.dirname(base), exist_ok=True)
    paths = write_clean_report(report, base)
    for kind, path in paths.items():
        print(f"Relatório {kind}: {path}")
    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, default=str))
    else:
        t = report.totals
        print(f"\nTabelas {t['tabelas']} · antes {t['linhas_antes']} · apagadas "
              f"{t['apagadas']} · mantidas {t['mantidas']} · erros {t['com_erro']}")
        print(f"Cópia limpa: {report.copy}")
        print("A base original NÃO foi alterada.")
    if report.fatal:
        return 1
    return 0 if report.totals["com_erro"] == 0 else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.check_update or args.update:
        from . import updater
        try:
            info = updater.consultar(args.repo or None)
        except Exception as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        remota = info["versao"] or info["tag"]
        print(f"Versão instalada : {__version__}")
        print(f"Versão publicada : {remota}  ({info['repo']})")
        print(f"Página           : {info['pagina']}")
        if not updater.ha_novidade(remota, __version__):
            print("Já tem a versão mais recente.")
            return 0
        escolhido = updater.escolher_instalador(info["assets"])
        if not escolhido:
            print("A Release não tem instalador anexado.", file=sys.stderr)
            return 1
        nome, url, tamanho = escolhido
        print(f"Instalador       : {nome} ({tamanho // 1024} KB)")
        if not args.update:
            print("Use --update para descarregar e instalar.")
            return 0
        destino = os.path.join(updater.pasta_destino(), nome)
        try:
            updater.baixar(url, destino, progresso=lambda l, t: print(
                f"\r  {l * 100 // t if t else 0:3d}%  {l // 1024} KB", end="", flush=True))
            print()
            updater.aplicar(destino)
        except Exception as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return 1
        print("Instalador iniciado em modo silencioso.")
        return 0

    if args.converter:
        from . import fbupgrade
        try:
            novo = fbupgrade.converter(args.converter, args.saida or None, log=_log,
                                       guardar_backup=args.guardar_backup,
                                       servidor=os.environ.get("DBMOVER_FB_SERVER", ""))
        except Exception as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        print(f"\nBase convertida: {novo}")
        return 0

    if args.list_dialects:
        st = driver_status()
        for cls in list_dialects():
            ok = "instalado" if st.get(cls.name) else "driver ausente"
            print(f"{cls.name:10} {cls.label:14} {ok:16} {cls.driver_hint}")
        return 0

    cfg = {}
    if args.config:
        with open(args.config, encoding="utf-8") as fh:
            cfg = json.load(fh)

    if args.list_profiles:
        from .profiles import ProfileStore
        store = ProfileStore()
        tipos = ("ligacao", "transferencia", "limpeza", "manutencao")
        for tipo in tipos:
            nomes = store.names(tipo)
            print(f"\n{tipo} ({len(nomes)})")
            for nome in nomes:
                p = store.get(nome) or {}
                extra = ""
                if tipo == "transferencia":
                    extra = f" · {len(p.get('tabelas') or [])} tabela(s)"
                elif tipo == "limpeza":
                    extra = f" · {len(p.get('tabelas') or [])} tabela(s)"
                print(f"  {nome}{extra}")
        print(f"\nFicheiro: {store.path}")
        return 0

    if args.profile or args.clean_profile:
        from .profiles import ProfileStore
        store = ProfileStore()
        nome = args.profile or args.clean_profile
        p = store.get(nome)
        if not p:
            print(f"Perfil '{nome}' não encontrado em {store.path}.", file=sys.stderr)
            return 2
        if args.profile:
            if p.get("tipo") != "transferencia":
                print(f"Aviso: o perfil '{nome}' é do tipo '{p.get('tipo')}', "
                      "não 'transferencia'.", file=sys.stderr)
            cfg = {**p, **cfg}       # o --config explícito tem prioridade
            origem = cfg.get("origem") or {}
            destino = cfg.get("destino") or {}
            cfg["src_type"] = cfg.get("src_type") or origem.get("sgbd")
            cfg["src"] = cfg.get("src") or origem.get("params") or {}
            cfg["dst_type"] = cfg.get("dst_type") or destino.get("sgbd")
            cfg["dst"] = cfg.get("dst") or destino.get("params") or {}
            cfg["tables"] = cfg.get("tables") or cfg.get("tabelas") or []
            print(f"Perfil '{nome}': {len(cfg.get('tabelas') or [])} tabela(s), "
                  f"{sum(len(v) for v in (cfg.get('fill_columns') or {}).values())} "
                  "coluna(s) a preencher.")
        else:
            banco = p.get("banco") or {}
            cfg = {**cfg,
                   "src_type": cfg.get("src_type") or banco.get("sgbd"),
                   "src": cfg.get("src") or banco.get("params") or {},
                   "clean_tables": cfg.get("clean_tables") or ",".join(p.get("tabelas") or []),
                   "keep": cfg.get("keep") or [f"{t}={c}" for t, c in
                                               (p.get("filtros") or {}).items() if c],
                   "copy_to": cfg.get("copy_to") or p.get("copia", "")}
            args.clean = True

    src_type = args.src_type or cfg.get("src_type")
    dst_type = args.dst_type or cfg.get("dst_type")
    if not src_type:
        print("Informe --src-type (ou --config).", file=sys.stderr)
        return 2
    src_params = _parse_opts(args.src_opt) or cfg.get("src", {})
    dst_params = _parse_opts(args.dst_opt) or cfg.get("dst", {})
    code = _run_tools(args, cfg, src_type, src_params)
    if code is not None:
        return code
    if not dst_type and not args.list_tables:
        print("Informe --dst-type (ou --config).", file=sys.stderr)
        return 2

    opts = TransferOptions(
        conflict=args.conflict if args.conflict != "skip" else cfg.get("conflict", "skip"),
        batch_size=args.batch_size if args.batch_size != 500 else cfg.get("batch_size", 500),
        create_missing_tables=args.create_missing_tables or cfg.get("create_missing_tables", False),
        disable_triggers=args.disable_triggers or cfg.get("disable_triggers", False),
        verify=not args.no_verify and cfg.get("verify", True),
        sync_sequences=not args.no_sequences and cfg.get("sync_sequences", True),
        stop_on_error=args.stop_on_error or cfg.get("stop_on_error", False),
        max_errors=args.max_errors,
        dry_run=args.dry_run or cfg.get("dry_run", False),
        prefix_map=[[a, b] for a, b in (cfg.get("prefix_map") or [])] +
                   [tuple(x.split("=", 1)) for x in (args.prefix_map or [])],
        column_map=cfg.get("column_map") or {},
        fill_columns=cfg.get("fill_columns") or {},
    )
    for item in args.column_map or []:
        table, rest = item.split(":", 1)
        a, b = rest.split("=", 1)
        opts.column_map.setdefault(table, {})[a] = b
    for item in args.fill or []:
        table, rest = item.split(":", 1)
        a, b = rest.split("=", 1)
        opts.fill_columns.setdefault(table, {})[a] = b

    try:
        src = get_dialect(src_type, src_params)
        dst = get_dialect(dst_type, dst_params) if dst_type else None
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2

    if args.list_tables:
        conn = src.connect()
        try:
            tables = src.list_tables(conn)
            for t in tables:
                try:
                    n = src.count_rows(conn, t)
                except Exception:
                    n = None
                print(f"{t.name:40} {'(vista)' if t.kind == 'view' else '':8} {'' if n is None else n}")
        finally:
            src.close(conn)
        return 0

    if args.all_tables:
        conn = src.connect()
        try:
            tables = [t.name for t in src.list_tables(conn) if t.kind == "table"]
        finally:
            src.close(conn)
    elif args.tables:
        tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    elif cfg.get("tables"):
        tables = list(cfg["tables"])
    else:
        print("Informe --tables, --all-tables (ou 'tables' no --config).", file=sys.stderr)
        return 2

    eng = Engine(src, dst, opts, log=_log)
    result = eng.run(tables)

    if args.report or cfg.get("report"):
        paths = rep.write_all(result, args.report or cfg["report"])
        for kind, path in paths.items():
            print(f"Relatório {kind}: {path}")

    if args.json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2, default=str))
    else:
        t = result.totals
        print(f"\nTabelas: {t['tabelas']} · origem {t['linhas_origem']} · inseridas "
              f"{t['inseridas']} · atualizadas {t['atualizadas']} · ignoradas {t['ignoradas']} · "
              f"falhadas {t['falhadas']}")
        if result.fatal:
            print(f"FALHA: {result.fatal}")
        if result.cancelled:
            print("Cancelada pelo utilizador.")

    if result.fatal:
        return 1
    return 0 if result.totals["falhadas"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
