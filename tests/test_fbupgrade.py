"""Testes da deteção de versão (ODS) e da conversão 2.5 → 3.0.

A parte da conversão só corre quando existe um gbak 2.5 acessível, indicado pela
variável DBMOVER_GBAK25, e uma base antiga em DBMOVER_BASE25 (por omissão
/tmp/conv/small25.fdb). Sem eles, o teste verifica só a deteção e termina com 0,
declarando o que ficou por testar.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbmover import fbupgrade                        # noqa: E402
from dbmover.dialects import get_dialect             # noqa: E402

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


def main():
    tmp = tempfile.mkdtemp(prefix="dbmover_ods_")

    # ficheiro que não é base
    falso = os.path.join(tmp, "texto.fdb")
    with open(falso, "w") as fh:
        fh.write("isto não é uma base")
    check(fbupgrade.ods_versao(falso) is None, "ficheiro comum não é confundido com base")
    check(fbupgrade.versao_texto(falso) == "versão desconhecida", "versão desconhecida")
    check(fbupgrade.precisa_converter(falso) is False, "ficheiro comum não pede conversão")

    # base 3.0 criada por SQLite? não: cria-se com o próprio Firebird
    base30 = os.path.join(tmp, "nova.fdb")
    d = get_dialect("firebird", {"database": base30, "user": "SYSDBA", "password": "7030c04d"})
    try:
        conn = d.connect()
        conn.close()
        tem30 = True
    except Exception as exc:
        tem30 = False
        print("  (base 3.0 não criada neste ambiente — permissões do motor embutido:",
              str(exc)[:60], "); a deteção do ODS 12 é verificada na conversão.")
    if tem30:
        v = fbupgrade.ods_versao(base30)
        check(v is not None and v[0] == 12, f"base 3.0 detetada como ODS 12 (lido: {v})")
        check(not fbupgrade.precisa_converter(base30), "base 3.0 não pede conversão")
        check(fbupgrade.encontrar_gbak_atual() is not None, "gbak atual encontrado")

    # conversão real (opcional)
    base25 = os.environ.get("DBMOVER_BASE25", "/tmp/conv/small25.fdb")
    if fbupgrade.encontrar_gbak25() and os.path.exists(base25):
        check(fbupgrade.precisa_converter(base25), "base 2.5 pede conversão")
        novo = os.path.join(tmp, "convertida.fdb")
        try:
            caminho = fbupgrade.converter(base25, novo, password="7030c04d",
                                          servidor=os.environ.get("DBMOVER_FB_SERVER", ""))
            v = fbupgrade.ods_versao(caminho)
            check(v is not None and v[0] == 12, f"convertida para ODS 12 (lido: {v})")
            info = get_dialect("firebird", {"database": caminho, "user": "SYSDBA",
                                            "password": "7030c04d"}).test()
            check("Firebird" in info, f"base convertida abre: {info}")
            linhas = None
            conn = get_dialect("firebird", {"database": caminho, "user": "SYSDBA",
                                            "password": "7030c04d"}).connect()
            cur = conn.cursor()
            cur.execute("select count(*) from T")
            linhas = cur.fetchone()[0]
            conn.close()
            check(linhas == 2, f"dados preservados na conversão ({linhas} linhas)")
            check(os.path.exists(base25), "base original continua lá")
        except Exception as exc:
            check(False, f"conversão falhou: {exc}")
    else:
        print("  (conversão não testada: defina DBMOVER_GBAK25 e DBMOVER_BASE25)")

    print(f"\n{OK} verificações OK, {FAIL} falhas")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
