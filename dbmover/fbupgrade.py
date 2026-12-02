"""Deteção da versão (ODS) de uma base Firebird e conversão entre versões.

O Firebird grava, no cabeçalho da página 0, a versão da estrutura (ODS):

- ODS 10 → Firebird 1.5 / 2.0
- ODS 11 → Firebird 2.1 / 2.5
- ODS 12 → Firebird 3.0
- ODS 13 → Firebird 4.0
- ODS 14 → Firebird 5.0

Uma base antiga (ODS ≤ 11) não abre no motor 3.0 embutido (`-820 unsupported
on-disk structure`). A conversão usa o `gbak` da versão antiga para o backup e o
`gbak` atual para o restauro numa base NOVA — a original nunca é alterada.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Optional

# (ods_major, nome, motor_necessario)
ODS = {
    10: ("Firebird 1.5 / 2.0", "fb25"),
    11: ("Firebird 2.1 / 2.5", "fb25"),
    12: ("Firebird 3.0", "atual"),
    13: ("Firebird 4.0", "atual"),
    14: ("Firebird 5.0", "atual"),
}

Log = Callable[[str, str], None]


def _log(level: str, msg: str) -> None:      # pragma: no cover - substituído pela app
    print(f"[{level:5}] {msg}", flush=True)


def ods_versao(path: str) -> Optional[tuple[int, int]]:
    """Lê (major, minor) do ODS no cabeçalho; None se não parecer uma base Firebird."""
    try:
        with open(path, "rb") as fh:
            h = fh.read(24)
    except OSError:
        return None
    if len(h) < 22 or h[0] != 1:            # página 0 começa sempre com o tipo 1
        return None
    major = int.from_bytes(h[18:20], "little") & 0x7FFF
    minor = int.from_bytes(h[20:22], "little")
    if not 1 <= major <= 20:
        return None
    return major, minor


def versao_texto(path: str) -> str:
    v = ods_versao(path)
    if not v:
        return "versão desconhecida"
    major, minor = v
    nome = ODS.get(major, ("Firebird desconhecido", "?"))[0]
    return f"{nome} (ODS {major}.{minor})"


def precisa_converter(path: str) -> bool:
    """True quando a base é antiga e o motor 3.0 embutido não a consegue abrir."""
    v = ods_versao(path)
    return bool(v) and v[0] <= 11


def _pasta_programa() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _procura(nomes: list[str]) -> Optional[str]:
    for n in nomes:
        if not n:
            continue
        if os.path.isabs(n):
            if os.path.isfile(n):
                return n
        else:
            achou = shutil.which(n)
            if achou:
                return achou
    return None


def encontrar_gbak25() -> Optional[str]:
    """Procura o gbak do Firebird 2.5: variável de ambiente, versão incluída, instalação."""
    exe = "gbak.exe" if os.name == "nt" else "gbak"
    base = _pasta_programa()
    candidatos = [
        os.environ.get("DBMOVER_GBAK25", ""),
        os.path.join(base, "fb25", exe),
        os.path.join(base, "fb25", "bin", exe),
        os.path.join(base, "fbclient", "fb25", exe),
        r"C:\Program Files\Firebird\Firebird_2_5\bin\gbak.exe",
        r"C:\Program Files (x86)\Firebird\Firebird_2_5\bin\gbak.exe",
        "/usr/lib/firebird/2.5/bin/gbak",
        "/opt/firebird25/bin/gbak",
    ]
    return _procura(candidatos)


def encontrar_gbak_atual() -> Optional[str]:
    exe = "gbak.exe" if os.name == "nt" else "gbak"
    base = _pasta_programa()
    return _procura([
        os.environ.get("DBMOVER_GBAK", ""),
        os.path.join(base, "fbclient", exe),
        os.path.join(base, "fbclient", "bin", exe),
        exe,
    ])


def _correr(cmd: list[str], log: Log) -> str:
    log("INFO", "a executar: " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Programa não encontrado: {cmd[0]}") from exc
    saida = ((p.stdout or "") + (p.stderr or "")).strip()
    for linha in saida.splitlines()[-12:]:
        log("INFO", "  " + linha)
    if p.returncode != 0:
        raise RuntimeError(f"{os.path.basename(cmd[0])} terminou com código {p.returncode}.\n"
                           f"{saida[-800:]}")
    return saida


def _correr_com_credenciais(base_cmd: list[str], user: str, password: str,
                            log: Log) -> None:
    """Corre o gbak; se as credenciais indicadas falharem, tenta SYSDBA/masterkey
    (a senha que o motor embutido do Firebird 2.5 espera por omissão)."""
    tentativas = [(user, password)]
    if password != "masterkey" or user.upper() != "SYSDBA":
        tentativas.append(("SYSDBA", "masterkey"))
    erro = None
    for u, p in tentativas:
        try:
            _correr(base_cmd + ["-user", u, "-password", p], log)
            return
        except RuntimeError as exc:
            erro = exc
            texto = str(exc).lower()
            if "password" not in texto and "-901" not in texto:
                raise
            log("WARN", f"credenciais '{u}' recusadas; a tentar a senha padrão do motor "
                        "embutido (SYSDBA/masterkey).")
    raise erro  # type: ignore[misc]


def nome_convertido(origem: str) -> str:
    raiz, ext = os.path.splitext(origem)
    ext = ext or ".fdb"
    destino = f"{raiz}_FB3{ext}"
    n = 1
    while os.path.exists(destino):
        destino = f"{raiz}_FB3_{n}{ext}"
        n += 1
    return destino


def converter(origem: str, destino: Optional[str] = None, user: str = "SYSDBA",
              password: str = "masterkey", log: Optional[Log] = None,
              guardar_backup: bool = False, servidor: str = "") -> str:
    """Converte uma base antiga numa base nova do motor atual; devolve o caminho novo.

    `servidor` (ex.: "localhost/3050") faz o restauro através de um servidor Firebird
    em vez do motor embutido — útil quando o ficheiro pertence a outro utilizador.
    """
    log = log or _log
    if not os.path.isfile(origem):
        raise RuntimeError(f"Base não encontrada: {origem}")
    v = ods_versao(origem)
    if v is None:
        raise RuntimeError("O ficheiro não parece uma base Firebird.")
    if v[0] > 11:
        raise RuntimeError(f"A base já é {versao_texto(origem)}; não precisa de conversão.")

    gbak25 = encontrar_gbak25()
    gbak_atual = encontrar_gbak_atual()
    if not gbak25:
        raise RuntimeError(
            "O gbak do Firebird 2.5 não foi encontrado.\n\n"
            "Instale o Firebird 2.5 ou copie a pasta 'fb25' (com gbak.exe e fbclient.dll) "
            "para junto do programa, ou defina a variável DBMOVER_GBAK25 com o caminho.")
    if not gbak_atual:
        raise RuntimeError("O gbak da versão atual não foi encontrado (pasta fbclient).")

    destino = destino or nome_convertido(origem)
    if os.path.exists(destino):
        raise RuntimeError(f"A base de destino já existe: {destino}")

    pasta_tmp = tempfile.mkdtemp(prefix="dbmover_conv_")
    fbk = os.path.join(pasta_tmp, "conversao.fbk")
    log("INFO", f"Versão detetada: {versao_texto(origem)} → a converter para 3.0")
    try:
        log("INFO", "1/2 backup com o gbak 2.5…")
        _correr_com_credenciais([gbak25, "-b", origem, fbk], user, password, log)
        if not os.path.exists(fbk):
            raise RuntimeError("O backup não foi criado.")
        log("OK", f"backup criado ({os.path.getsize(fbk) // 1048576} MB)")
        log("INFO", "2/2 restauro para a base nova com o gbak atual…")
        alvo = f"{servidor.strip().rstrip(':')}:{destino}" if servidor else destino
        _correr_com_credenciais([gbak_atual, "-c", fbk, alvo], user, password, log)
        if guardar_backup:
            final = os.path.splitext(destino)[0] + ".fbk"
            shutil.move(fbk, final)
            log("INFO", f"backup guardado em {final}")
    finally:
        if not guardar_backup:
            shutil.rmtree(pasta_tmp, ignore_errors=True)

    try:
        os.chmod(destino, 0o666)
    except OSError:
        pass
    log("OK", f"base convertida: {destino}")
    return destino
