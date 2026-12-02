"""Atualizações do DBMover a partir das Releases do GitHub.

Fluxo:
1. `consultar()` lê a Release mais recente (API pública do GitHub).
2. `ha_novidade()` compara a versão publicada com `__version__`.
3. `escolher_instalador()` escolhe o ficheiro `DBMover_Setup_<versão>_offline.exe`.
4. `baixar()` descarrega para uma pasta temporária e confirma que é um .exe Windows.
5. `aplicar()` corre o instalador NSIS em modo silencioso (`/S`).

O repositório pode ser trocado com a variável de ambiente DBMOVER_REPO
(ex.: `set DBMOVER_REPO=utilizador/DBMover`) ou em ~/.dbmover/updater.json
({"repo": "utilizador/DBMover"}).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Callable, Optional

REPO_PADRAO = "WolfMan9601/DBMover"
API = "https://api.github.com/repos/{repo}/releases/latest"
USER_AGENT = "DBMover-updater"
CABECALHOS = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}

Progresso = Optional[Callable[[int, int], None]]


class ErroAtualizacao(Exception):
    """Falha ao consultar, descarregar ou aplicar uma atualização."""


# ------------------------------------------------------------------ versões
def versao_tupla(versao: str) -> tuple[int, ...]:
    """'v1.3.2' → (1, 3, 2); texto estranho → (0,)."""
    nums = re.findall(r"\d+", str(versao or ""))
    if not nums:
        return (0,)
    return tuple(int(n) for n in nums[:4])


def comparar(a: str, b: str) -> int:
    """-1 se a < b, 0 se iguais, 1 se a > b (compara versões com 1 a 4 números)."""
    ta, tb = versao_tupla(a), versao_tupla(b)
    n = max(len(ta), len(tb))
    ta += (0,) * (n - len(ta))
    tb += (0,) * (n - len(tb))
    return (ta > tb) - (ta < tb)


def ha_novidade(remota: str, atual: str) -> bool:
    return comparar(remota, atual) > 0


# --------------------------------------------------------------- repositório
def repo() -> str:
    """Repositório usado nas atualizações (env > ficheiro de configuração > padrão)."""
    env = (os.environ.get("DBMOVER_REPO") or "").strip()
    if env:
        return env
    caminho = os.path.join(os.path.expanduser("~"), ".dbmover", "updater.json")
    try:
        with open(caminho, encoding="utf-8") as fh:
            valor = (json.load(fh).get("repo") or "").strip()
            if valor:
                return valor
    except (OSError, ValueError):
        pass
    return REPO_PADRAO


def _abrir(url: str, timeout: float):
    pedido = urllib.request.Request(url, headers=CABECALHOS)
    return urllib.request.urlopen(pedido, timeout=timeout)


# ----------------------------------------------------------------- consulta
def consultar(repo_nome: Optional[str] = None, timeout: float = 10) -> dict:
    """Lê a Release mais recente. Devolve versão, notas, página e lista de ficheiros."""
    nome = (repo_nome or repo()).strip("/")
    try:
        with _abrir(API.format(repo=nome), timeout) as resp:
            dados = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ErroAtualizacao(f"O repositório {nome} não tem Releases publicadas.") from exc
        raise ErroAtualizacao(f"O GitHub respondeu {exc.code}: {exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ErroAtualizacao(f"Sem ligação ao GitHub: {exc}") from exc
    except ValueError as exc:
        raise ErroAtualizacao(f"Resposta do GitHub inválida: {exc}") from exc
    tag = str(dados.get("tag_name") or "")
    assets = []
    for a in dados.get("assets") or []:
        nome_f = str(a.get("name") or "")
        url = str(a.get("browser_download_url") or "")
        if nome_f and url:
            assets.append((nome_f, url, int(a.get("size") or 0)))
    return {
        "repo": nome,
        "tag": tag,
        "versao": tag.lstrip("vV"),
        "notas": str(dados.get("body") or ""),
        "pagina": str(dados.get("html_url") or ""),
        "assets": assets,
    }


def escolher_instalador(assets: list[tuple[str, str, int]]) -> Optional[tuple[str, str, int]]:
    """Prefere `..._Setup_..._offline.exe`; aceita qualquer .exe como alternativa."""
    offline = [a for a in assets if a[0].lower().endswith("_offline.exe")]
    candidatos = offline or [a for a in assets if a[0].lower().endswith(".exe")]
    if not candidatos:
        return None

    def chave(a):
        baixo = a[0].lower()
        return (0 if "setup" in baixo else 1, 0 if "offline" in baixo else 1, a[0])
    return sorted(candidatos, key=chave)[0]


# ---------------------------------------------------------------- download
def pasta_destino() -> str:
    pasta = os.path.join(tempfile.gettempdir(), "DBMover_atualizacao")
    os.makedirs(pasta, exist_ok=True)
    return pasta


def baixar(url: str, destino: str, progresso: Progresso = None,
           timeout: float = 60) -> str:
    """Descarrega o ficheiro e confirma que é um executável Windows (MZ)."""
    try:
        with _abrir(url, timeout) as resp, open(destino, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            lidos = 0
            while True:
                bloco = resp.read(256 * 1024)
                if not bloco:
                    break
                fh.write(bloco)
                lidos += len(bloco)
                if progresso:
                    progresso(lidos, total)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ErroAtualizacao(f"Falha ao descarregar a atualização: {exc}") from exc
    with open(destino, "rb") as fh:
        assinatura = fh.read(2)
    if assinatura != b"MZ":
        os.remove(destino)
        raise ErroAtualizacao("O ficheiro descarregado não é um executável Windows.")
    return destino


# ------------------------------------------------------------------ aplicar
def aplicar(instalador: str) -> subprocess.Popen:
    """Corre o instalador NSIS em silêncio. O instalador fecha o programa antigo."""
    if not os.path.isfile(instalador):
        raise ErroAtualizacao("O instalador já não está na pasta temporária.")
    if sys.platform != "win32":
        raise ErroAtualizacao("A instalação automática só está disponível no Windows.")
    flags = "/S"
    return subprocess.Popen([instalador, flags], close_fds=True)
