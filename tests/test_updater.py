"""Testes do atualizador (sem internet: o GitHub é simulado)."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dbmover import updater  # noqa: E402

falhas = 0


def check(nome, cond, detalhe=""):
    global falhas
    estado = "OK " if cond else "FALHA"
    if not cond:
        falhas += 1
    print(f"[{estado}] {nome}" + (f" — {detalhe}" if detalhe else ""))


class Resposta:
    def __init__(self, dados: bytes, total=None):
        self._dados = io.BytesIO(dados)
        self.headers = {"Content-Length": str(total if total is not None else len(dados))}

    def read(self, n=-1):
        return self._dados.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def main():
    # versões
    check("versao_tupla('v1.3.2')", updater.versao_tupla("v1.3.2") == (1, 3, 2))
    check("comparar 1.3.10 > 1.3.9", updater.comparar("1.3.10", "1.3.9") == 1)
    check("comparar 1.4 == 1.4.0", updater.comparar("1.4", "1.4.0") == 0)
    check("ha_novidade('v1.4.0','1.3.2')", updater.ha_novidade("v1.4.0", "1.3.2") is True)
    check("ha_novidade igual → falso", updater.ha_novidade("1.3.2", "1.3.2") is False)

    # escolha do instalador
    assets = [
        ("DBMover_v1.4.0.zip", "u1", 10),
        ("DBMover_Setup_1.4.0_offline.exe", "u2", 20),
        ("DBMover_Setup_1.4.0.exe", "u3", 30),
    ]
    check("prefere o instalador offline", updater.escolher_instalador(assets)[0] ==
          "DBMover_Setup_1.4.0_offline.exe")
    check("sem .exe → None", updater.escolher_instalador([("a.zip", "u", 1)]) is None)

    # consultar (GitHub simulado)
    release = {
        "tag_name": "v1.4.0",
        "html_url": "https://github.com/WolfMan9601/DBMover/releases/tag/v1.4.0",
        "body": "Novidades",
        "assets": [{"name": "DBMover_Setup_1.4.0_offline.exe", "size": 123,
                    "browser_download_url": "https://exemplo/inst.exe"}],
    }
    updater._abrir = lambda url, timeout: Resposta(json.dumps(release).encode())
    info = updater.consultar("WolfMan9601/DBMover")
    check("consultar lê a versão", info["versao"] == "1.4.0", info["versao"])
    check("consultar lista o instalador", info["assets"][0][0].endswith("_offline.exe"))

    # baixar um exe válido
    updater._abrir = lambda url, timeout: Resposta(b"MZ" + b"\0" * 1000)
    tmp = tempfile.mkdtemp()
    destino = os.path.join(tmp, "setup.exe")
    vistos = []
    updater.baixar("https://exemplo/inst.exe", destino,
                   progresso=lambda l, t: vistos.append((l, t)))
    check("baixar grava o ficheiro", os.path.getsize(destino) == 1002)
    check("progresso reportado", vistos and vistos[-1][1] == 1002)

    # ficheiro que não é exe
    updater._abrir = lambda url, timeout: Resposta(b"PK\3\4resto")
    destino2 = os.path.join(tmp, "mau.exe")
    try:
        updater.baixar("https://exemplo/mau.exe", destino2)
        check("recusa ficheiro que não é Windows", False)
    except updater.ErroAtualizacao:
        check("recusa ficheiro que não é Windows", not os.path.exists(destino2))

    # aplicar fora do Windows
    if sys.platform != "win32":
        try:
            updater.aplicar(destino)
            check("aplicar recusa fora do Windows", False)
        except updater.ErroAtualizacao:
            check("aplicar recusa fora do Windows", True)

    # repositório configurável
    os.environ["DBMOVER_REPO"] = "fulano/repo"
    check("repo() respeita DBMOVER_REPO", updater.repo() == "fulano/repo")
    del os.environ["DBMOVER_REPO"]

    # linha de comandos --check-update com release simulado
    from dbmover import cli
    updater.consultar = lambda repo_nome=None, timeout=10: info
    saida = io.StringIO()
    antigo = sys.stdout
    sys.stdout = saida
    try:
        codigo = cli.main(["--check-update"])
    finally:
        sys.stdout = antigo
    texto = saida.getvalue()
    check("CLI --check-update devolve 0", codigo == 0)
    check("CLI mostra versões", "Versão publicada" in texto and "1.4.0" in texto, texto.strip())

    print()
    if falhas:
        print(f"{falhas} falha(s)")
        return 1
    print("16 verificações OK, 0 falhas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
