"""Testes do dialeto Firebird sem servidor: DSN local vs servidor.

Cenário real: o utilizador deixa "Teste" no campo Servidor e arrasta um .fdb
que existe neste PC — o programa deve abrir o ficheiro localmente (-902 evitado).
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dbmover.dialects.firebird import FirebirdDialect  # noqa: E402

falhas = 0


def check(nome, cond, detalhe=""):
    global falhas
    estado = "OK " if cond else "FALHA"
    if not cond:
        falhas += 1
    print(f"[{estado}] {nome}" + (f" — {detalhe}" if detalhe else ""))


def main():
    tmp = tempfile.mkdtemp()
    existente = os.path.join(tmp, "base.fdb")
    with open(existente, "wb") as fh:
        fh.write(b"\0" * 16)
    inexistente = os.path.join(tmp, "nao_existe.fdb")

    d = FirebirdDialect(dict(host="Teste", database=existente))
    check("servidor 'Teste' + ficheiro local → abre local", d.dsn() == existente, d.dsn())
    check("marca que ignorou o servidor", d.servidor_ignorado is True)

    d = FirebirdDialect(dict(host="Teste", database=inexistente))
    check("servidor 'Teste' + ficheiro ausente → tenta servidor",
          d.dsn() == f"Teste/3050:{inexistente}", d.dsn())
    check("não marca servidor ignorado", d.servidor_ignorado is False)

    d = FirebirdDialect(dict(host="localhost", port=3051, database=existente))
    check("localhost + ficheiro local → abre local", d.dsn() == existente, d.dsn())

    d = FirebirdDialect(dict(host="", database=existente))
    check("sem servidor → caminho direto", d.dsn() == existente, d.dsn())

    d = FirebirdDialect(dict(host="10.0.0.5", port=3050, database="C:\\dados\\x.fdb"))
    check("servidor remoto com caminho remoto → mantém servidor",
          d.dsn() == "10.0.0.5/3050:C:\\dados\\x.fdb", d.dsn())

    # fallback de charset: o driver falso recusa WIN1252 (-924) e aceita UTF8
    class FakeFdb:
        def __init__(self, recusar):
            self.recusar = recusar
            self.pedidos = []

        def connect(self, dsn, user, password, charset):
            self.pedidos.append(charset)
            if charset.upper() in self.recusar:
                raise Exception("-924 bad parameters on attach or create database "
                                f"- CHARACTER SET {charset} is not defined")
            return f"conn:{charset}"

    falso = FakeFdb({"WIN1252"})
    d = FirebirdDialect(dict(host="", database=existente, charset="WIN1252"))
    d._import = lambda: falso
    conn = d.connect()
    check("-924 no WIN1252 → liga com UTF8", conn == "conn:UTF8" and d.charset_usado == "UTF8",
          str(falso.pedidos))

    falso = FakeFdb({"WIN1252", "UTF8"})
    d = FirebirdDialect(dict(host="", database=existente, charset="WIN1252"))
    d._import = lambda: falso
    conn = d.connect()
    check("-924 no WIN1252 e UTF8 → liga com NONE", conn == "conn:NONE", str(falso.pedidos))

    class Falha901(FakeFdb):
        def connect(self, dsn, user, password, charset):
            self.pedidos.append(charset)
            raise Exception("-901 Cannot find acceptable ICU library")

    falso = Falha901(set())
    d = FirebirdDialect(dict(host="", database=existente))
    d._import = lambda: falso
    try:
        d.connect()
        check("-901 não entra em ciclo de charsets", False)
    except Exception as exc:
        check("-901 não entra em ciclo de charsets", "ICU" in str(exc) and len(falso.pedidos) == 1,
              str(falso.pedidos))

    print()
    if falhas:
        print(f"{falhas} falha(s)")
        return 1
    print(f"{8 - falhas} verificações OK, 0 falhas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
