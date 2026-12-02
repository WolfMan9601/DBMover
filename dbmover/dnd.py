"""Arrastar e largar ficheiros de base para dentro da janela (opcional).

Usa o pacote `tkinterdnd2` (que traz o TkDND). Se não estiver instalado,
a aplicação continua a funcionar e mostra o botão "Escolher ficheiro…".
"""
from __future__ import annotations

import os

try:  # pragma: no cover - depende da instalação
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DISPONIVEL = True
except Exception:  # pacote ausente
    DISPONIVEL = False
    DND_FILES = "DND_Files"
    TkinterDnD = None


def ativar(root) -> bool:
    """Carrega o TkDND na janela; devolve True se ficou disponível."""
    if not DISPONIVEL:
        return False
    try:
        TkinterDnD._require(root)
        return True
    except Exception:
        return False


def _base():
    import tkinter.ttk as ttk
    if DISPONIVEL:
        class _Base(TkinterDnD.DnDWrapper, ttk.Frame):
            pass
        return _Base
    return ttk.Frame


BaseDropFrame = _base()


class DropZone(BaseDropFrame):
    """Zona "arraste o ficheiro para aqui"; clicar também abre o diálogo."""

    def __init__(self, master, texto: str, on_file, on_click=None):
        super().__init__(master, relief="ridge", borderwidth=1)
        import tkinter as tk
        import tkinter.ttk as ttk
        self._on_file = on_file
        self._on_click = on_click
        self.var = tk.StringVar(value=texto)
        self.lbl = ttk.Label(self, textvariable=self.var, style="Sub.TLabel",
                             wraplength=360, justify="center", anchor="center")
        self.lbl.pack(fill="both", expand=True, padx=6, pady=6)
        for w in (self, self.lbl):
            w.bind("<Button-1>", self._click)
        self.dnd_ativo = False
        if DISPONIVEL:
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<Drop>>", self._drop)
                self.dnd_ativo = True
            except Exception:
                pass
        if not self.dnd_ativo:
            self.var.set(texto.replace("Arraste o ficheiro da base para aqui",
                                       "Clique para escolher o ficheiro da base"))

    # ------------------------------------------------------------------
    def _drop(self, event):
        caminhos = self.tk.splitlist(event.data)
        for c in caminhos:
            c = c.strip("{}")
            if os.path.isfile(c):
                self._on_file(c)
                return "break"
        return None

    def _click(self, _event=None):
        if self._on_click:
            self._on_click()

    def atualizar(self, texto: str) -> None:
        self.var.set(texto)
