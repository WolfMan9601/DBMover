"""Testa a linha de comandos com perfis guardados (transferência e limpeza)."""
import os
import sqlite3
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="dbmover_cli_")
os.environ["HOME"] = os.path.join(TMP, "casa")       # perfis num sítio descartável
os.makedirs(os.environ["HOME"], exist_ok=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbmover import cli                           # noqa: E402
from dbmover.profiles import ProfileStore         # noqa: E402

OK = 0
FAIL = 0


def check(cond, msg):
    global OK, FAIL
    if cond:
        OK += 1
        print("  ok  ", msg)
    else:
        FAIL += 1
        print("  FALHA", msg)


def build(path, rows, extra=False):
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT, "
                    "email TEXT, limite NUMERIC"
                    + (", origem_fill TEXT" if extra else "") + ");")
    c.executemany("INSERT INTO clientes (id, nome, email, limite) VALUES (?,?,?,?)",
                  [(i, f"Cliente {i}", f"c{i}@ex.com", i) for i in range(1, rows + 1)])
    c.commit()
    c.close()


def count(path, table):
    c = sqlite3.connect(path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        c.close()


def main():
    src = os.path.join(TMP, "origem.db")
    dst = os.path.join(TMP, "destino.db")
    build(src, 50)
    build(dst, 0, extra=True)

    st = ProfileStore()
    st.put("Teste sqlite", dict(
        tipo="transferencia",
        origem=dict(sgbd="sqlite", params=dict(database=src)),
        destino=dict(sgbd="sqlite", params=dict(database=dst)),
        tabelas=["clientes"], conflict="skip", batch_size=100,
        fill_columns={"clientes": {"origem_fill": "importado"}},
        prefix_map=[], column_map={}, verify=True, sync_sequences=True))

    check(cli.main(["--list-profiles"]) == 0, "--list-profiles devolve 0")
    check(cli.main(["--profile", "Teste sqlite"]) == 0, "--profile transfere (saída 0)")
    check(count(dst, "clientes") == 50, "50 clientes no destino")
    c = sqlite3.connect(dst)
    linha = c.execute("SELECT email, origem_fill FROM clientes WHERE id = 7").fetchone()
    c.close()
    check(linha == ("c7@ex.com", "importado"),
          "coluna só do destino preenchida e colunas comuns copiadas")

    check(cli.main(["--profile", "não existe"]) == 2, "perfil inexistente devolve 2")

    # ---- limpeza por perfil -----------------------------------------------
    copia = os.path.join(TMP, "limpo.db")
    st.put("Limpar sqlite", dict(
        tipo="limpeza",
        banco=dict(sgbd="sqlite", params=dict(database=src)),
        tabelas=["clientes"], filtros={"clientes": "id <= 10"}, copia=copia))
    check(cli.main(["--clean-profile", "Limpar sqlite", "--json"]) == 0,
          "--clean-profile devolve 0")
    check(os.path.exists(copia) and count(copia, "clientes") == 10, "cópia com 10 linhas mantidas")
    check(count(src, "clientes") == 50, "original intacto")

    print(f"\n{OK} verificações OK, {FAIL} falhas")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
