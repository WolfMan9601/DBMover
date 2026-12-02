"""Perfis guardados da DBMover.

Guarda, num único ficheiro JSON (`~/.dbmover/perfis.json`):

- **ligações** — SGBD, servidor, porta, base, utilizador, senha, charset;
- **transferências** — origem, destino, tabelas, opções e regras de colunas
  (prefixos, renomeações e colunas a preencher no destino);
- **limpezas** — banco, tabelas a limpar, filtros "manter" e caminho da cópia;
- **bancos recentes** — ficheiros .fdb/.db/.sqlite abertos, para reutilizar.

As senhas são ofuscadas (não é encriptação forte — é apenas para não ficarem
em texto simples no ficheiro). O utilizador pode apagar tudo com
`ProfileStore.limpar()`.
"""
from __future__ import annotations

import base64
import json
import os
import time
from typing import Optional

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dbmover")
DEFAULT_PATH = os.path.join(CONFIG_DIR, "perfis.json")
BANCOS_DIR = os.path.join(CONFIG_DIR, "bancos")

_KEYS = ("password", "senha", "pwd")


def _chave() -> bytes:
    """Chave simples, ligada ao utilizador da máquina."""
    import getpass
    import platform
    raw = f"dbmover|{getpass.getuser()}|{platform.node()}"
    return raw.encode("utf-8")


def proteger(texto: str) -> str:
    if not texto:
        return ""
    if texto.startswith("enc:"):
        return texto
    k = _chave()
    dados = bytes(b ^ k[i % len(k)] for i, b in enumerate(texto.encode("utf-8")))
    return "enc:" + base64.b64encode(dados).decode("ascii")


def desproteger(texto: str) -> str:
    if not texto or not texto.startswith("enc:"):
        return texto
    try:
        dados = base64.b64decode(texto[4:].encode("ascii"))
    except Exception:
        return texto
    k = _chave()
    return bytes(b ^ k[i % len(k)] for i, b in enumerate(dados)).decode("utf-8", "replace")


def _proteger_params(params: dict) -> dict:
    out = {}
    for k, v in (params or {}).items():
        out[k] = proteger(str(v)) if k in _KEYS and v else v
    return out


def _desproteger_params(params: dict) -> dict:
    out = {}
    for k, v in (params or {}).items():
        out[k] = desproteger(str(v)) if k in _KEYS and v else v
    return out


class ProfileStore:
    """Leitura/escrita dos perfis guardados."""

    def __init__(self, path: str = DEFAULT_PATH):
        self.path = path
        self.data: dict = {"versao": 1, "perfis": {}, "recentes": []}
        self.load()

    # ------------------------------------------------------------- ficheiro
    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                data.setdefault("perfis", {})
                data.setdefault("recentes", [])
                self.data = data
        except FileNotFoundError:
            pass
        except Exception:
            # ficheiro corrompido: guarda uma cópia e começa do zero
            try:
                os.replace(self.path, self.path + ".corrompido")
            except OSError:
                pass

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- perfis
    def names(self, tipo: Optional[str] = None) -> list[str]:
        itens = []
        for nome, p in self.data["perfis"].items():
            if tipo is None or p.get("tipo") == tipo:
                itens.append(nome)
        return sorted(itens, key=str.lower)

    def get(self, nome: str) -> Optional[dict]:
        p = self.data["perfis"].get(nome)
        if not p:
            return None
        return self._abrir(p)

    def put(self, nome: str, perfil: dict) -> None:
        nome = (nome or "").strip()
        if not nome:
            raise ValueError("O perfil precisa de um nome.")
        p = dict(perfil)
        p["nome"] = nome
        p["atualizado"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self.data["perfis"][nome] = self._fechar(p)
        self.save()

    def delete(self, nome: str) -> bool:
        if nome in self.data["perfis"]:
            del self.data["perfis"][nome]
            self.save()
            return True
        return False

    def limpar(self) -> None:
        self.data = {"versao": 1, "perfis": {}, "recentes": []}
        self.save()

    # -------------------------------------------------------------- recentes
    def recentes(self, limite: int = 15) -> list[str]:
        return [r for r in self.data.get("recentes", []) if os.path.exists(r)][:limite]

    def add_recente(self, caminho: str) -> None:
        caminho = os.path.abspath(caminho)
        lst = [r for r in self.data.get("recentes", []) if r != caminho]
        lst.insert(0, caminho)
        self.data["recentes"] = lst[:20]
        self.save()

    # ------------------------------------------------------------ serializar
    @staticmethod
    def _fechar(p: dict) -> dict:
        p = dict(p)
        if isinstance(p.get("params"), dict):
            p["params"] = _proteger_params(p["params"])
        for lado in ("origem", "destino", "banco"):
            if isinstance(p.get(lado), dict):
                p[lado] = dict(p[lado])
                p[lado]["params"] = _proteger_params(p[lado].get("params", {}))
        return p

    @staticmethod
    def _abrir(p: dict) -> dict:
        p = dict(p)
        if isinstance(p.get("params"), dict):
            p["params"] = _desproteger_params(p["params"])
        for lado in ("origem", "destino", "banco"):
            if isinstance(p.get(lado), dict):
                p[lado] = dict(p[lado])
                p[lado]["params"] = _desproteger_params(p[lado].get("params", {}))
        return p

    # ---------------------------------------------------------------- pasta
    @staticmethod
    def pasta_bancos() -> str:
        os.makedirs(BANCOS_DIR, exist_ok=True)
        return BANCOS_DIR

    @classmethod
    def copiar_banco(cls, origem: str) -> str:
        """Copia um ficheiro de base para a pasta do DBMover e devolve o caminho."""
        import shutil
        destino = os.path.join(cls.pasta_bancos(), os.path.basename(origem))
        if os.path.abspath(origem) == os.path.abspath(destino):
            return destino
        base, ext = os.path.splitext(destino)
        n = 1
        while os.path.exists(destino):
            destino = f"{base}_{n}{ext}"
            n += 1
        shutil.copy2(origem, destino)
        try:
            os.chmod(destino, 0o666)
        except OSError:
            pass
        return destino
