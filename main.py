"""Ponto de entrada da DBMover.
- Executável DBMover (ou `python main.py`): abre a interface gráfica.
- Executável dbmover-cli (ou `python main.py --cli …`): linha de comandos.
"""
import os
import sys


def _base_dir():
    return os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                           else os.path.abspath(__file__))


def _add_bundled_fbclient():
    """Usa o cliente Firebird que vem com o programa, se existir.

    O instalador coloca fbclient.dll (e gbak/gfix/gstat) em "fbclient",
    ao lado do programa. Assim o utilizador não precisa de instalar o
    Firebird para ligar a servidores ou abrir ficheiros .fdb.
    """
    base = _base_dir()
    for cand in (os.path.join(base, "fbclient"),
                 os.path.join(base, "..", "fbclient"),
                 os.path.join(base, "..", "..", "fbclient")):
        cand = os.path.abspath(cand)
        if os.path.isfile(os.path.join(cand, "fbclient.dll")) or \
                os.path.isfile(os.path.join(cand, "libfbclient.so.2")):
            os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(cand)
                except OSError:
                    pass
            return cand
    return None


def _config_fb25():
    """Aponta o gbak do Firebird 2.5 incluído (pasta "fb25")."""
    base = _base_dir()
    for pasta in (os.path.join(base, "fb25"), os.path.join(base, "..", "fb25")):
        gbak = os.path.abspath(os.path.join(pasta, "gbak.exe"))
        if os.path.isfile(gbak):
            os.environ.setdefault("DBMOVER_GBAK25", gbak)
            return gbak
    return None


_add_bundled_fbclient()
_config_fb25()


def main():
    exe = os.path.basename(sys.argv[0]).lower()
    args = sys.argv[1:]
    if exe.startswith(("dbmover-cli", "dbmover_cli")) or (args and args[0] == "--cli"):
        if args and args[0] == "--cli":
            args = args[1:]
        from dbmover.cli import main as cli_main
        sys.exit(cli_main(args))
    from dbmover.app import main as gui_main
    gui_main()


if __name__ == "__main__":
    main()
