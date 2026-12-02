"""Teste do motor com SQLite → SQLite (sem drivers externos)."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbmover.dialects import get_dialect          # noqa: E402
from dbmover.engine import Engine                 # noqa: E402
from dbmover.model import TransferOptions         # noqa: E402
from dbmover import report as rep                 # noqa: E402

SCHEMA = """
CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT NOT NULL, email TEXT, limite NUMERIC);
CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
                      total NUMERIC, obs TEXT);
"""


def build_src(path):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO clientes VALUES (?,?,?,?)",
                  [(i, f"Cliente {i}", f"c{i}@ex.com", i * 10.5) for i in range(1, 51)])
    c.executemany("INSERT INTO pedidos VALUES (?,?,?,?)",
                  [(i, (i % 50) + 1, i * 2.25, None if i % 7 else "sem obs") for i in range(1, 201)])
    c.commit()
    c.close()


def build_dst(path, rows=10):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO clientes VALUES (?,?,?,?)",
                  [(i, f"ANTIGO {i}", "velho@ex.com", 0) for i in range(1, rows + 1)])
    c.commit()
    c.close()


def run(src, dst, conflict="skip", **kw):
    opts = TransferOptions(conflict=conflict, batch_size=25, **kw)
    logs = []
    eng = Engine(get_dialect("sqlite", {"database": src}),
                 get_dialect("sqlite", {"database": dst}), opts,
                 log=lambda lvl, m: logs.append((lvl, m)))
    r = eng.run(["clientes", "pedidos"])
    return r, logs


def count(path, table):
    c = sqlite3.connect(path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        c.close()


def main():
    tmp = tempfile.mkdtemp(prefix="dbmover_test_")
    src = os.path.join(tmp, "origem.db")
    build_src(src)
    ok = True

    # 1) tabela vazia no destino: insere tudo, respeitando a ordem das FKs
    dst1 = os.path.join(tmp, "dest1.db")
    build_dst(dst1, rows=0)
    r, logs = run(src, dst1)
    c1, p1 = count(dst1, "clientes"), count(dst1, "pedidos")
    cond = (r.tables[0].table == "clientes" and c1 == 50 and p1 == 200 and r.totals["falhadas"] == 0
            and r.verification.get("ok") is True)
    print(f"[1] vazio → inserir tudo: clientes={c1} pedidos={p1} falhas={r.totals['falhadas']} "
          f"verificação={r.verification.get('ok')} {'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 2) destino com 10 clientes: 'skip' deve ignorar 10 e inserir 40
    dst2 = os.path.join(tmp, "dest2.db")
    build_dst(dst2, rows=10)
    r, logs = run(src, dst2, "skip")
    c2 = count(dst2, "clientes")
    cond = (r.tables[0].inserted == 40 and r.tables[0].skipped == 10 and c2 == 50)
    print(f"[2] skip: inseridas={r.tables[0].inserted} ignoradas={r.tables[0].skipped} total={c2} "
          f"{'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 3) 'update' deve sobrescrever os 10 antigos
    dst3 = os.path.join(tmp, "dest3.db")
    build_dst(dst3, rows=10)
    r, logs = run(src, dst3, "update")
    nome = sqlite3.connect(dst3).execute("SELECT nome FROM clientes WHERE id=3").fetchone()[0]
    cond = (r.tables[0].updated == 10 and r.tables[0].inserted == 40 and nome == "Cliente 3")
    print(f"[3] update: atualizadas={r.tables[0].updated} inseridas={r.tables[0].inserted} "
          f"nome(3)={nome!r} {'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 4) 'insert' puro: duplicados geram erro controlado (sem perder os restantes)
    dst4 = os.path.join(tmp, "dest4.db")
    build_dst(dst4, rows=10)
    r, logs = run(src, dst4, "insert")
    cond = (r.tables[0].inserted == 40 and r.tables[0].failed == 10 and r.tables[0].status == "warning")
    print(f"[4] insert: inseridas={r.tables[0].inserted} falhadas={r.tables[0].failed} "
          f"estado={r.tables[0].status} {'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 5) 'replace' deve apagar+inserir os existentes
    dst5 = os.path.join(tmp, "dest5.db")
    build_dst(dst5, rows=10)
    r, logs = run(src, dst5, "replace")
    nome = sqlite3.connect(dst5).execute("SELECT nome FROM clientes WHERE id=3").fetchone()[0]
    cond = (nome == "Cliente 3" and count(dst5, "clientes") == 50)
    print(f"[5] replace: nome(3)={nome!r} total={count(dst5, 'clientes')} "
          f"{'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 6) criação de tabelas em falta + relatório
    dst6 = os.path.join(tmp, "dest6.db")
    sqlite3.connect(dst6).close()
    opts = TransferOptions(create_missing_tables=True, batch_size=40)
    eng = Engine(get_dialect("sqlite", {"database": src}), get_dialect("sqlite", {"database": dst6}),
                 opts)
    r = eng.run(["clientes", "pedidos"])
    paths = rep.write_all(r, os.path.join(tmp, "relatorio"))
    cond = (r.fatal == "" and count(dst6, "pedidos") == 200
            and all(os.path.exists(p) for p in paths.values()))
    print(f"[6] criar tabelas: pedidos={count(dst6, 'pedidos')} relatórios={len(paths)} "
          f"fatal={r.fatal!r} {'OK' if cond else 'FALHOU'}")
    ok &= cond

    # 7) cancelamento antes de começar
    import threading
    ev = threading.Event()
    ev.set()
    dst7 = os.path.join(tmp, "dest7.db")
    build_dst(dst7, rows=0)
    eng = Engine(get_dialect("sqlite", {"database": src}), get_dialect("sqlite", {"database": dst7}),
                 TransferOptions(batch_size=10), cancel=ev)
    r = eng.run(["clientes"])
    cond = r.cancelled and count(dst7, "clientes") == 0
    print(f"[7] cancelamento: cancelada={r.cancelled} clientes={count(dst7, 'clientes')} "
          f"{'OK' if cond else 'FALHOU'}")
    ok &= cond

    print(f"\nFicheiros de teste em {tmp}")
    print("RESULTADO:", "TODOS OS TESTES PASSARAM" if ok else "HÁ FALHAS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
