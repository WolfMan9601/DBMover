"""Testes dos perfis guardados: guardar, carregar, apagar, senhas e recentes."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbmover.profiles import ProfileStore, proteger, desproteger   # noqa: E402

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
    tmp = tempfile.mkdtemp(prefix="dbmover_perfis_")
    path = os.path.join(tmp, "perfis.json")
    st = ProfileStore(path)

    # ---- senha ofuscada ----------------------------------------------------
    enc = proteger("7030c04d")
    check(enc.startswith("enc:") and "7030c04d" not in enc, "senha não fica em texto simples")
    check(desproteger(enc) == "7030c04d", "senha é recuperada")
    check(proteger("") == "", "senha vazia continua vazia")

    # ---- ligação -----------------------------------------------------------
    st.put("CIEC 2.5", dict(tipo="ligacao", sgbd="firebird",
                            params=dict(host="localhost", port=3051,
                                        database="/tmp/fbtest/destino25.fdb",
                                        user="SYSDBA", password="masterkey",
                                        charset="WIN1252")))
    st.put("Clientes SQLite", dict(tipo="ligacao", sgbd="sqlite",
                                   params=dict(database="/tmp/fbtest/cli.db")))
    check(st.names("ligacao") == ["CIEC 2.5", "Clientes SQLite"], "perfis de ligação listados")
    check(st.names("limpeza") == [], "tipos não se misturam")

    with open(path, encoding="utf-8") as fh:
        cru = fh.read()
    check("masterkey" not in cru, "ficheiro em disco não tem a senha em claro")

    st2 = ProfileStore(path)          # lê do disco
    p = st2.get("CIEC 2.5")
    check(p["params"]["password"] == "masterkey", "senha lida de volta")
    check(p["params"]["port"] == 3051, "porta guardada como número")
    check(p["nome"] == "CIEC 2.5" and p["atualizado"], "nome e data de atualização")

    # ---- transferência com colunas a preencher -----------------------------
    st2.put("CIEC→Produção", dict(
        tipo="transferencia",
        origem=dict(sgbd="firebird", params=dict(host="localhost", port=3051,
                                                 database="/tmp/fbtest/a.fdb",
                                                 user="SYSDBA", password="masterkey")),
        destino=dict(sgbd="firebird", params=dict(host="localhost", port=3050,
                                                  database="/tmp/fbtest/b.fdb",
                                                  user="SYSDBA", password="7030c04d")),
        tabelas=["CLIENTE", "PRODUTO"], conflict="update",
        prefix_map=[["PRD_", "PRO_"]],
        column_map={"CLIENTE": {"CLI_NOME": "NOME"}},
        fill_columns={"CLIENTE": {"EMPRESA_ID": "1", "SINCRONIZADO": "0"},
                      "PRODUTO": {"ATIVO": "S"}}))
    p = ProfileStore(path).get("CIEC→Produção")
    check(p["tabelas"] == ["CLIENTE", "PRODUTO"], "tabelas do perfil")
    check(p["fill_columns"]["CLIENTE"]["EMPRESA_ID"] == "1", "campos adicionais guardados")
    check(p["column_map"]["CLIENTE"]["CLI_NOME"] == "NOME", "renomeações guardadas")
    check(p["origem"]["params"]["password"] == "masterkey" and
          p["destino"]["params"]["password"] == "7030c04d", "senhas dos dois lados")

    # ---- limpeza -----------------------------------------------------------
    st2.put("Limpar CIEC", dict(
        tipo="limpeza",
        banco=dict(sgbd="firebird", params=dict(host="localhost", port=3051,
                                                database="/tmp/fbtest/destino25.fdb",
                                                user="SYSDBA", password="masterkey")),
        tabelas=["ENDERECO", "PRODUTOALT"],
        filtros={"ENDERECO": "END_ID <= 50"},
        copia="/tmp/fbtest/limpo.fdb"))
    p = ProfileStore(path).get("Limpar CIEC")
    check(p["filtros"]["ENDERECO"] == "END_ID <= 50", "filtro de preservação guardado")
    check(p["copia"].endswith("limpo.fdb"), "caminho da cópia guardado")

    # ---- manutenção --------------------------------------------------------
    st2.put("Backup FB3", dict(tipo="manutencao",
                               banco=dict(sgbd="firebird", params=dict(database="/tmp/fbtest/x.fdb")),
                               backup="/tmp/fbtest/x.fbk", restore_to="/tmp/fbtest/x_novo.fdb"))
    check(st2.names("manutencao") == ["Backup FB3"], "perfil de manutenção listado")

    # ---- apagar ------------------------------------------------------------
    check(st2.delete("Backup FB3") is True, "perfil apagado")
    check(st2.delete("Backup FB3") is False, "apagar de novo devolve False")
    check("Backup FB3" not in ProfileStore(path).names(), "apagado também no disco")

    # ---- recentes ----------------------------------------------------------
    f = os.path.join(tmp, "base.fdb")
    open(f, "w").close()
    st2.add_recente(f)
    st2.add_recente(f)
    check(st2.recentes() == [f], "recentes sem duplicados")
    check(ProfileStore(path).recentes() == [f], "recentes persistem")

    # ---- ficheiro corrompido ----------------------------------------------
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{ isto não é json")
    st3 = ProfileStore(path)
    check(st3.names() == [], "ficheiro corrompido não rebenta")
    check(os.path.exists(path + ".corrompido"), "cópia do ficheiro corrompido guardada")

    # ---- nome obrigatório --------------------------------------------------
    try:
        st3.put("   ", dict(tipo="ligacao"))
        check(False, "nome vazio devia falhar")
    except ValueError:
        check(True, "nome vazio é recusado")

    # ---- limpar ------------------------------------------------------------
    st3.limpar()
    check(st3.names() == [] and st3.recentes() == [], "limpar apaga tudo")

    print(f"\n{OK} verificações OK, {FAIL} falhas")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
