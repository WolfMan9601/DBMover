# -*- mode: python ; coding: utf-8 -*-
"""Empacotamento da DBMover com PyInstaller (Linux/macOS; no Windows gera .exe)."""
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)

block_cipher = None
hidden = ["fdb", "sqlite3"]
datas = []
# arrastar e largar ficheiros (opcional): leva o TkDND embutido
try:
    from PyInstaller.utils.hooks import collect_data_files
    __import__("tkinterdnd2")
    datas += collect_data_files("tkinterdnd2")
    hidden.append("tkinterdnd2")
except Exception:
    pass
# drivers opcionais: incluídos se estiverem instalados no ambiente de build
for mod in ("psycopg2", "pymysql", "pyodbc"):
    try:
        __import__(mod)
        hidden.append(mod)
    except Exception:
        pass

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "pandas", "matplotlib", "PIL.ImageQt", "pytest"],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="DBMover",
    debug=False,
    strip=False,
    upx=False,
    console=False,          # janela gráfica; no Windows sem consola
    icon=os.path.join(ROOT, "scripts", "dbmover.ico") if os.path.exists(
        os.path.join(ROOT, "scripts", "dbmover.ico")) else None,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="DBMover")

# executável de linha de comandos (com consola)
a_cli = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    hiddenimports=hidden,
    excludes=["PIL.ImageQt"],
    noarchive=False,
)
pyz_cli = PYZ(a_cli.pure, a_cli.zipped_data, cipher=block_cipher)
cli = EXE(
    pyz_cli, a_cli.scripts, [],
    exclude_binaries=True,
    name="dbmover-cli",
    debug=False,
    console=True,
    upx=False,
)
coll_cli = COLLECT(cli, a_cli.binaries, a_cli.zipfiles, a_cli.datas, strip=False, upx=False,
                   name="DBMover-CLI")
