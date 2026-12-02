"""Testes das funções de manutenção (SGBD) e de limpeza com preservação de registos."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbmover import get_dialect                                   # noqa: E402
from dbmover.cleaner import CleanRule, Cleaner, write_clean_report  # noqa: E402
from dbmover.maintenance import Maintainer                        # noqa: E402

OK = True


def check(label, cond, extra=""):
    global OK
    OK &= bool(cond)
    print(f"[{'OK' if cond else 'FALHOU'}] {label} {extra}")


def make_sqlite(path):
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT, ativo INTEGER);
        CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), total REAL);
    """)
    c.executemany("INSERT INTO clientes VALUES (?,?,?)",
                  [(i, f"C{i}", 1 if i % 2 else 0) for i in range(1, 21)])
    c.executemany("INSERT INTO pedidos VALUES (?,?,?)",
                  [(i, (i % 20) + 1, i * 1.5) for i in range(1, 61)])
    c.commit()
    c.close()


def test_maintenance_sqlite(tmp):
    path = os.path.join(tmp, "m.db")
    make_sqlite(path)
    d = get_dialect("sqlite", {"database": path})
    m = Maintainer(d)
    keys = [o.key for o in m.operations()]
    check("operações SQLite disponíveis", {"integrity", "vacuum", "analyze"} <= set(keys), str(keys))
    res = m.run("integrity")
    check("integridade SQLite", res.ok and "ok" in res.output.lower(), res.output[:40])
    res = m.run("vacuum")
    check("vacuum SQLite", res.ok)
    rec = m.recommended()
    check("recomendadas SQLite", rec == ["integrity", "analyze", "vacuum"], str(rec))


def test_clean_sqlite(tmp):
    src = os.path.join(tmp, "origem.db")
    make_sqlite(src)
    before = sqlite3.connect(src).execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
    cleaner = Cleaner(get_dialect("sqlite", {"database": src}))
    rules = [CleanRule("clientes", "ativo = 1"), CleanRule("pedidos", "")]
    prev = cleaner.preview(rules)
    check("pré-visualização clientes", prev[0].total == 20 and prev[0].keep == 10 and prev[0].delete == 10,
          f"{prev[0].total}/{prev[0].keep}/{prev[0].delete}")
    check("pré-visualização pedidos", prev[1].total == 60 and prev[1].delete == 60)

    dest = os.path.join(tmp, "limpo.db")
    rep = cleaner.run(rules, dest)
    check("sem falhas", rep.fatal == "" and all(r.ok for r in rep.results), rep.fatal)
    check("ordem filhos antes dos pais", [r.table for r in rep.results] == ["pedidos", "clientes"],
          str([r.table for r in rep.results]))
    c = sqlite3.connect(dest)
    cli = c.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
    ped = c.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0]
    c.close()
    check("cópia limpa (clientes=10, pedidos=0)", cli == 10 and ped == 0, f"{cli}/{ped}")
    after = sqlite3.connect(src).execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
    check("original intacto", before == after == 20, f"{before}->{after}")
    paths = write_clean_report(rep, os.path.join(tmp, "rel_limpeza"))
    check("relatórios de limpeza", all(os.path.exists(p) for p in paths.values()), str(len(paths)))


def test_clean_dry_run(tmp):
    src = os.path.join(tmp, "dry.db")
    make_sqlite(src)
    dest = os.path.join(tmp, "nao_deve_existir.db")
    cleaner = Cleaner(get_dialect("sqlite", {"database": src}))
    rep = cleaner.run([CleanRule("clientes", "")], dest, dry_run=True)
    check("simulação não cria cópia", not os.path.exists(dest) and not rep.results)


def main():
    tmp = tempfile.mkdtemp(prefix="dbmover_clean_")
    test_maintenance_sqlite(tmp)
    test_clean_sqlite(tmp)
    test_clean_dry_run(tmp)
    print(f"\nPasta de teste: {tmp}")
    print("RESULTADO:", "TODOS OS TESTES PASSARAM" if OK else "HÁ FALHAS")
    return 0 if OK else 1


if __name__ == "__main__":
    sys.exit(main())
