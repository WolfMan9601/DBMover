"""Interface gráfica da DBMover (Tkinter)."""
from __future__ import annotations

import json
import os
import queue
import threading
import traceback
import webbrowser
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import __app_name__, __version__, report as rep
from .dialects import driver_status, get_dialect, list_dialects
from .dnd import DropZone, ativar as dnd_ativar
from .engine import Engine
from .model import TransferOptions
from .profiles import ProfileStore
from .tabs import CleanTab, MaintenanceTab

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dbmover")
REPORT_DIR = os.path.join(CONFIG_DIR, "relatorios")
CONFLICTS = [
    ("skip", "Ignorar duplicados", "só insere os registos que ainda não existem no destino"),
    ("update", "Atualizar existentes", "atualiza os registos com a mesma chave e insere os novos"),
    ("replace", "Substituir existentes", "apaga e volta a inserir os registos com a mesma chave"),
    ("insert", "Inserir tudo", "insere sem verificar; duplicados geram erro registado"),
]
LEVEL_TAGS = {"ERROR": "err", "WARN": "warn", "OK": "ok", "INFO": "info", "DEBUG": "debug"}


class ConnectionPanel(ttk.LabelFrame):
    """Painel com tipo de SGBD, campos dinâmicos e teste de ligação."""

    def __init__(self, master, title: str, app: "App"):
        super().__init__(master, text=title, padding=10)
        self.app = app
        self.dialects = list_dialects()
        self.label_to_name = {d.label: d.name for d in self.dialects}
        self.vars: dict[str, tk.StringVar] = {}
        self.field_widgets: list = []

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="SGBD:").pack(side="left")
        self.type_var = tk.StringVar(value=self.dialects[0].label)
        self.combo = ttk.Combobox(top, textvariable=self.type_var, state="readonly",
                                  values=[d.label for d in self.dialects], width=22)
        self.combo.pack(side="left", padx=(6, 0))
        self.combo.bind("<<ComboboxSelected>>", lambda e: self.rebuild_fields())

        prof = ttk.Frame(self)
        prof.pack(fill="x", pady=(6, 0))
        ttk.Label(prof, text="Perfil guardado:").pack(side="left")
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(prof, textvariable=self.profile_var,
                                          state="readonly", width=26)
        self.profile_combo.pack(side="left", padx=6)
        self.profile_combo.bind("<<ComboboxSelected>>", lambda e: self.load_profile())
        ttk.Button(prof, text="Guardar…", width=10,
                   command=self.save_profile).pack(side="left")
        ttk.Button(prof, text="Apagar", width=8,
                   command=self.delete_profile).pack(side="left", padx=4)

        self.fields = ttk.Frame(self)
        self.fields.pack(fill="x", pady=(8, 4))
        self.fields.columnconfigure(1, weight=1)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(4, 0))
        self.test_btn = ttk.Button(actions, text="Testar ligação", command=self.test)
        self.test_btn.pack(side="left")
        self.status = tk.StringVar(value="—")
        ttk.Label(actions, textvariable=self.status, foreground="#2b5f3a",
                  wraplength=420).pack(side="left", padx=8)

        self.drop = DropZone(self, "Arraste o ficheiro da base para aqui\n"
                                   "(.fdb, .db, .sqlite) — ou clique para escolher",
                             self.on_file_dropped, on_click=self._browse_database)
        self.drop.pack(fill="x", pady=(6, 0))

        self.rebuild_fields()
        self.refresh_profiles()

    # ------------------------------------------------------------------ UI
    def current_class(self):
        name = self.label_to_name.get(self.type_var.get())
        return next(d for d in self.dialects if d.name == name)

    def rebuild_fields(self):
        for w in self.fields.winfo_children():
            w.destroy()
        self.vars.clear()
        cls = self.current_class()
        for row, (key, label, kind) in enumerate(cls.fields):
            ttk.Label(self.fields, text=label + ":").grid(row=row, column=0, sticky="w",
                                                          padx=(0, 8), pady=2)
            var = tk.StringVar(value=str(cls.defaults.get(key, "") or ""))
            entry = ttk.Entry(self.fields, textvariable=var,
                              show="*" if kind == "password" else "")
            entry.grid(row=row, column=1, sticky="ew", pady=2)
            if kind == "file":
                ttk.Button(self.fields, text="…", width=3,
                           command=lambda v=var, k=key: self._browse(v, k)).grid(
                    row=row, column=2, padx=(4, 0))
            self.vars[key] = var
        hint = cls.driver_hint
        if hint:
            ttk.Label(self.fields, text=hint, foreground="#6b7a8c", wraplength=380,
                      font=("TkDefaultFont", 8)).grid(row=len(cls.fields), column=0,
                                                      columnspan=3, sticky="w", pady=(4, 0))
        self.status.set("—")

    def _browse(self, var, key):
        if key == "database":
            self._browse_database()
            return
        if "fbclient" in key:
            path = filedialog.askopenfilename(
                title="Escolher a biblioteca cliente do Firebird",
                filetypes=[("Bibliotecas", "*.dll *.so *.dylib"), ("Todos", "*.*")])
        else:
            path = filedialog.askopenfilename(title="Escolher ficheiro",
                                              filetypes=[("Bases de dados", "*.fdb *.db *.sqlite *.gdb"),
                                                         ("Todos", "*.*")])
        if path:
            var.set(path)

    # -------------------------------------------------------------- valores
    def dialect(self):
        return get_dialect(self.current_class().name, self.params())

    def params(self) -> dict:
        cls = self.current_class()
        out = {}
        for key, var in self.vars.items():
            val = var.get().strip()
            if key == "port" and val:
                try:
                    val = int(val)
                except ValueError:
                    raise ValueError(f"Porta inválida: {val}")
            out[key] = val
        return out

    def set_type(self, name: str):
        for d in self.dialects:
            if d.name == name:
                self.type_var.set(d.label)
                self.rebuild_fields()
                return

    def set_params(self, params: dict):
        for k, v in (params or {}).items():
            if k in self.vars:
                self.vars[k].set("" if v is None else str(v))

    # --------------------------------------------------------------- perfis
    def refresh_profiles(self):
        try:
            self.profile_combo["values"] = self.app.store.names("ligacao")
        except Exception:
            pass

    def save_profile(self):
        nome = simpledialog.askstring("Guardar perfil", "Nome do perfil de ligação:",
                                      parent=self)
        if not nome:
            return
        try:
            params = self.params()
        except Exception as exc:
            messagebox.showerror("DBMover", str(exc))
            return
        self.app.store.put(nome.strip(), dict(tipo="ligacao",
                                              sgbd=self.current_class().name,
                                              params=params))
        self.refresh_profiles()
        self.profile_var.set(nome.strip())
        self.app.refresh_all_profiles()
        self.status.set(f"perfil '{nome.strip()}' guardado")
        self.app.log_line("OK", f"Perfil de ligação '{nome.strip()}' guardado.")

    def load_profile(self):
        nome = self.profile_var.get()
        p = self.app.store.get(nome)
        if not p:
            return
        self.set_type(p.get("sgbd", "firebird"))
        self.set_params(p.get("params", {}))
        db = self.vars.get("database")
        if db and db.get().strip():
            self.app.store.add_recente(db.get().strip())
        self.status.set(f"perfil '{nome}' carregado")

    def delete_profile(self):
        nome = self.profile_var.get()
        if not nome:
            return
        if messagebox.askyesno("Apagar perfil", f"Apagar o perfil '{nome}'?"):
            self.app.store.delete(nome)
            self.profile_var.set("")
            self.refresh_profiles()
            self.app.refresh_all_profiles()

    # ------------------------------------------------------ ficheiros/arrastar
    def _browse_database(self):
        path = filedialog.askopenfilename(
            title="Escolher base de dados",
            filetypes=[("Bases de dados", "*.fdb *.gdb *.db *.sqlite *.sqlite3"),
                       ("Todos os ficheiros", "*.*")])
        if path:
            self.on_file_dropped(path)

    def on_file_dropped(self, path):
        """Recebe um ficheiro arrastado ou escolhido e preenche o painel."""
        ext = os.path.splitext(path)[1].lower()
        if ext in (".fdb", ".gdb"):
            self.set_type("firebird")
        elif ext in (".sqlite", ".sqlite3"):
            self.set_type("sqlite")
        elif ext == ".db":
            try:
                with open(path, "rb") as fh:
                    if fh.read(16).startswith(b"SQLite format 3"):
                        self.set_type("sqlite")
            except OSError:
                pass
        if "database" not in self.vars:
            messagebox.showinfo("DBMover", "Este SGBD não usa ficheiro local. "
                                           "Preencha o servidor e o banco à mão.")
            return
        self.vars["database"].set(path)
        self.app.store.add_recente(path)
        versao = ""
        if self.current_class().name == "firebird" and ext in (".fdb", ".gdb"):
            from . import fbupgrade
            versao = fbupgrade.versao_texto(path)
            self.app.log_line("INFO", f"Versão da base: {versao}")
            if fbupgrade.precisa_converter(path):
                self.app.log_line("WARN", "Base de versão antiga: o programa oferece a "
                                          "conversão automática quando tentar ligar.")
        self.status.set(f"{os.path.basename(path)}" + (f" — {versao}" if versao else "")
                        + " — teste a ligação")
        self.app.log_line("INFO", f"Ficheiro carregado no painel: {path}")

    # --------------------------------------------------------------- teste
    def test(self):
        try:
            d = self.dialect()
        except Exception as exc:
            self.status.set(f"Erro: {exc}")
            return
        self.status.set("a testar…")
        self.test_btn.state(["disabled"])

        def work():
            try:
                info = d.test()
                self.app.post("test_ok", (self, info))
            except Exception as exc:
                self.app.post("test_fail", (self, str(exc)))

        threading.Thread(target=work, daemon=True).start()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{__app_name__} {__version__} — transferência de dados entre bancos")
        self.geometry("1340x870")
        self.minsize(1100, 700)
        self.queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.engine: Engine | None = None
        self.cancel_event = threading.Event()
        self.tables: list = []
        self.selected: set[str] = set()
        self.report_paths: dict = {}
        self._busy = False
        self.REPORT_DIR = REPORT_DIR
        self.store = ProfileStore()
        self.dnd_ok = dnd_ativar(self)
        self.pending_tables: set[str] | None = None
        self._upd_busy = False
        self._upd_manual = False

        self._build_style()
        self._build_menu()
        self._build_body()
        self.after(120, self._drain_queue)
        self.after(3000, lambda: self._verificar_atualizacoes(manual=False))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI
    def refresh_all_profiles(self):
        for panel in (self.src_panel, self.dst_panel):
            panel.refresh_profiles()
        for obj in (getattr(self, "tab_maint", None), getattr(self, "tab_clean", None)):
            if obj is not None and hasattr(obj, "refresh_profiles"):
                obj.refresh_profiles()
        if hasattr(self, "tprof_combo"):
            self.tprof_combo["values"] = self.store.names("transferencia")

    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Sub.TLabel", foreground="#5b6b7c")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Treeview", rowheight=24)
        style.configure("TProgressbar", background="#1f6feb", troughcolor="#e3e9f1")
        style.configure("Accent.TButton", background="#1f6feb", foreground="white")

    def _build_menu(self):
        m = tk.Menu(self)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label="Abrir configuração…", command=self.load_config)
        fm.add_command(label="Guardar configuração…", command=self.save_config)
        fm.add_separator()
        fm.add_command(label="Sair", command=self._on_close)
        m.add_cascade(label="Ficheiro", menu=fm)
        hm = tk.Menu(m, tearoff=0)
        hm.add_command(label="Procurar atualizações…",
                       command=lambda: self._verificar_atualizacoes(manual=True))
        hm.add_separator()
        hm.add_command(label="SGBDs suportados", command=self.show_dialects)
        hm.add_command(label="Sobre", command=self.show_about)
        m.add_cascade(label="Ajuda", menu=hm)
        self.config(menu=m)

    def _build_body(self):
        head = ttk.Frame(self, padding=(14, 10, 14, 0))
        head.pack(fill="x")
        ttk.Label(head, text="DBMover", style="Title.TLabel").pack(side="left")
        ttk.Label(head, text="  copie dados entre bancos SQL: escolha a origem, as tabelas "
                             "e o destino", style="Sub.TLabel").pack(side="left")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=14, pady=10)

        # --- aba conexões
        tab1 = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab1, text="1 · Bancos de dados")
        tip = ttk.Label(tab1, text="Dica: teste as duas ligações antes de avançar. No Firebird, "
                                   "deixe o servidor vazio para abrir um ficheiro local (.fdb).",
                        style="Sub.TLabel", wraplength=1100)
        tip.pack(side="bottom", anchor="w", pady=(6, 0))
        body = ttk.Frame(tab1)
        body.pack(fill="both", expand=True)
        self.src_panel = ConnectionPanel(body, "Banco de ORIGEM (de onde vêm os dados)", self)
        self.src_panel.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.dst_panel = ConnectionPanel(body, "Banco de DESTINO (que recebe os dados)", self)
        self.dst_panel.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.dst_panel.set_type("firebird")

        # --- aba tabelas
        tab2 = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab2, text="2 · Tabelas")
        bar = ttk.Frame(tab2)
        bar.pack(fill="x")
        ttk.Button(bar, text="Carregar tabelas da origem", command=self.load_tables).pack(side="left")
        ttk.Button(bar, text="Selecionar todas", command=lambda: self._select_all(True)).pack(side="left", padx=4)
        ttk.Button(bar, text="Limpar seleção", command=lambda: self._select_all(False)).pack(side="left")
        ttk.Button(bar, text="Inverter", command=self._invert).pack(side="left", padx=4)
        ttk.Label(bar, text="Filtrar:").pack(side="left", padx=(16, 4))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *a: self._render_tables())
        ttk.Entry(bar, textvariable=self.filter_var, width=24).pack(side="left")
        self.count_var = tk.StringVar(value="nenhuma tabela carregada")
        ttk.Label(bar, textvariable=self.count_var, style="Sub.TLabel").pack(side="right")

        wrap = ttk.Frame(tab2)
        wrap.pack(fill="both", expand=True, pady=(8, 0))
        cols = ("sel", "tabela", "linhas", "estado")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for c, txt, w, anchor in (("sel", "", 40, "center"), ("tabela", "Tabela", 380, "w"),
                                  ("linhas", "Linhas na origem", 140, "e"),
                                  ("estado", "Situação", 260, "w")):
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c == "tabela"))
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", lambda e: self._toggle_focus())

        # --- aba opções
        tab3 = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab3, text="3 · Opções")
        pbar = ttk.Frame(tab3)
        pbar.pack(fill="x", pady=(0, 6))
        ttk.Label(pbar, text="Perfil de transferência:").pack(side="left")
        self.tprof_var = tk.StringVar()
        self.tprof_combo = ttk.Combobox(pbar, textvariable=self.tprof_var, state="readonly",
                                        width=30, values=self.store.names("transferencia"))
        self.tprof_combo.pack(side="left", padx=6)
        ttk.Button(pbar, text="Guardar perfil…",
                   command=self.save_transfer_profile).pack(side="left")
        ttk.Button(pbar, text="Carregar",
                   command=self.load_transfer_profile).pack(side="left", padx=4)
        ttk.Button(pbar, text="Apagar",
                   command=self.delete_transfer_profile).pack(side="left")
        ttk.Label(pbar, text="(origem, destino, tabelas, opções e regras de colunas)",
                  style="Sub.TLabel").pack(side="left", padx=8)

        left = ttk.LabelFrame(tab3, text="Como tratar registos que já existem no destino", padding=8)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.conflict_var = tk.StringVar(value="skip")
        for value, label, desc in CONFLICTS:
            ttk.Radiobutton(left, text=label, value=value, variable=self.conflict_var).pack(anchor="w")
            ttk.Label(left, text="    " + desc, style="Sub.TLabel", wraplength=380).pack(anchor="w", pady=(0, 4))

        mid = ttk.LabelFrame(tab3, text="Execução", padding=8)
        mid.pack(side="left", fill="both", expand=True, padx=6)
        self.opt_create = tk.BooleanVar(value=False)
        self.opt_triggers = tk.BooleanVar(value=False)
        self.opt_verify = tk.BooleanVar(value=True)
        self.opt_seqs = tk.BooleanVar(value=True)
        self.opt_stop = tk.BooleanVar(value=False)
        self.opt_dry = tk.BooleanVar(value=False)
        self.opt_views = tk.BooleanVar(value=False)
        ttk.Checkbutton(mid, text="Criar tabelas em falta no destino",
                        variable=self.opt_create).pack(anchor="w")
        ttk.Checkbutton(mid, text="Firebird: desativar triggers durante a cópia",
                        variable=self.opt_triggers).pack(anchor="w")
        ttk.Checkbutton(mid, text="Verificar no fim (contagens e órfãos)",
                        variable=self.opt_verify).pack(anchor="w")
        ttk.Checkbutton(mid, text="Ajustar sequências/auto-incremento",
                        variable=self.opt_seqs).pack(anchor="w")
        ttk.Checkbutton(mid, text="Parar na primeira tabela com erro",
                        variable=self.opt_stop).pack(anchor="w")
        ttk.Checkbutton(mid, text="Incluir vistas", variable=self.opt_views).pack(anchor="w")
        row = ttk.Frame(mid)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="Linhas por lote:").pack(side="left")
        self.batch_var = tk.StringVar(value="500")
        ttk.Spinbox(row, from_=1, to=50000, increment=100, width=8,
                    textvariable=self.batch_var).pack(side="left", padx=6)
        ttk.Label(row, text="máx. erros:").pack(side="left", padx=(12, 0))
        self.maxerr_var = tk.StringVar(value="200")
        ttk.Spinbox(row, from_=1, to=100000, increment=50, width=8,
                    textvariable=self.maxerr_var).pack(side="left", padx=6)

        right = ttk.LabelFrame(tab3, text="Avançado (nomes de colunas diferentes)", padding=8)
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))
        ttk.Label(right, text="Regras de prefixo (uma por linha, DE=PARA):").pack(anchor="w")
        self.prefix_text = tk.Text(right, height=3, width=30)
        self.prefix_text.pack(fill="x", pady=(2, 6))
        ttk.Label(right, text="Renomear colunas (JSON: tabela → {origem: destino}):").pack(anchor="w")
        self.map_text = tk.Text(right, height=3, width=30)
        self.map_text.pack(fill="x", pady=(2, 6))
        ttk.Label(right, text="Preencher colunas sem origem (JSON tabela→{coluna:valor}):").pack(anchor="w")
        self.fill_text = tk.Text(right, height=3, width=30)
        self.fill_text.pack(fill="x", pady=(2, 0))
        ttk.Label(right, text='use "@seq:NOME_DO_GERADOR" para valores de sequência',
                  style="Sub.TLabel", wraplength=320).pack(anchor="w")

        # --- aba manutenção
        self.tab_maint = MaintenanceTab(self.nb, self)
        self.nb.add(self.tab_maint, text="4 · Manutenção")

        # --- aba limpeza
        self.tab_clean = CleanTab(self.nb, self)
        self.nb.add(self.tab_clean, text="5 · Limpeza")

        # --- rodapé: ação, progresso e registo
        foot = ttk.Frame(self, padding=(14, 0, 14, 12))
        foot.pack(fill="both", expand=False)
        actions = ttk.Frame(foot)
        actions.pack(fill="x")
        self.run_btn = ttk.Button(actions, text="Transferir dados", style="Accent.TButton",
                                  command=lambda: self.start_run(dry=False))
        self.run_btn.pack(side="left")
        self.sim_btn = ttk.Button(actions, text="Simular (sem gravar)",
                                  command=lambda: self.start_run(dry=True))
        self.sim_btn.pack(side="left", padx=6)
        self.cancel_btn = ttk.Button(actions, text="Cancelar", command=self.cancel_run)
        self.cancel_btn.state(["disabled"])
        self.cancel_btn.pack(side="left")
        self.report_btn = ttk.Button(actions, text="Abrir relatório", command=self.open_report)
        self.report_btn.state(["disabled"])
        self.report_btn.pack(side="left", padx=6)
        self.progress = ttk.Progressbar(actions, mode="determinate", length=260)
        self.progress.pack(side="right")
        self.status_var = tk.StringVar(value="Pronto.")
        ttk.Label(actions, textvariable=self.status_var, style="Sub.TLabel").pack(side="right", padx=10)

        logf = ttk.LabelFrame(foot, text="Registo", padding=4)
        logf.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logf, height=9, wrap="none", font=("Consolas", 9), state="disabled",
                           background="#101820", foreground="#d7e3ef", insertbackground="#fff")
        lsb = ttk.Scrollbar(logf, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=lsb.set)
        self.log.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")
        self.log.tag_configure("err", foreground="#ff8a80")
        self.log.tag_configure("warn", foreground="#ffd479")
        self.log.tag_configure("ok", foreground="#8ee6a0")
        self.log.tag_configure("info", foreground="#d7e3ef")
        self.log.tag_configure("debug", foreground="#8a9aab")

    # ------------------------------------------------------------- utilidades
    def post(self, kind: str, payload) -> None:
        self.queue.put((kind, payload))

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                self._handle(kind, payload)
        except queue.Empty:
            pass
        self.after(120, self._drain_queue)

    @staticmethod
    def _dica_erro(panel, err: str) -> str:
        """Traduz os erros mais comuns do Firebird numa instrução prática."""
        texto = err or ""
        baixo = texto.lower()
        servidor = ""
        try:
            servidor = (panel.params().get("host") or "").strip()
        except Exception:
            pass
        if "-902" in texto or "unable to complete network request" in baixo:
            if servidor:
                return (f"O Firebird tentou ligar-se a um servidor chamado «{servidor}» e não "
                        "o encontrou.\n\n"
                        "• Se o banco é um FICHEIRO neste computador (ex.: C:\\Users\\...\\base.fdb), "
                        "APAGUE o texto do campo «Servidor» e teste outra vez — o programa abre o "
                        "ficheiro diretamente.\n"
                        "• Se o banco está mesmo num servidor, escreva o nome/IP desse servidor "
                        "(ou localhost, se o serviço do Firebird estiver neste computador) e "
                        "confirme a porta.")
            return ("O Firebird não conseguiu abrir o ficheiro localmente. Confirme o caminho "
                    "(copie-o do Explorador), as permissões da pasta e se a biblioteca "
                    "fbclient.dll está acessível.")
        if "-820" in texto or "unsupported on-disk structure" in baixo:
            return ("Esta base foi criada por OUTRA versão do Firebird (por exemplo 2.5) e o "
                    "motor atual não a consegue abrir.\n\n"
                    "Abra a aba «4 · Manutenção», escolha esta base e use «Backup + restauro»: "
                    "o backup tem de ser feito com o gbak da versão antiga e o restauro com o "
                    "gbak da versão atual. A base original não é alterada.")
        if "password" in baixo or "user name and password" in baixo:
            return "Confirme o utilizador e a senha do Firebird (normalmente SYSDBA)."
        if "-924" in texto or "character set" in baixo:
            return ("O motor do Firebird não conhece o charset pedido (por exemplo WIN1252), "
                    "porque falta a definição de charsets (ficheiro intl\\fbintl.conf).\n\n"
                    "• Mude o campo «Charset» para UTF8 e teste outra vez (o programa também "
                    "tenta UTF8 e NONE automaticamente).\n"
                    "• Ou reinstale o DBMover com o instalador 1.3.2 ou superior, que inclui "
                    "esse ficheiro.")
        if "icu" in baixo:
            return ("Faltam as bibliotecas de ICU ao motor Firebird que vem com o programa "
                    "(icudt52.dll, icuin52.dll, icuuc52.dll).\n\n"
                    "Reinstale o DBMover com o instalador mais recente (1.3.0 ou superior) — "
                    "estas DLLs vão na pasta fbclient. Não é preciso instalar o Firebird.")
        if "-901" in texto or "unable to open database" in baixo:
            return ("O Firebird encontrou o servidor mas não abriu o banco: confirme o caminho "
                    "(no servidor, não no seu PC), o alias e as permissões do ficheiro.\n\n"
                    "Se o banco é um ficheiro neste computador, deixe o campo «Servidor» vazio.")
        return ""

    def _oferecer_conversao(self, panel, err: str):
        """Base antiga (2.5) aberta pelo motor 3.0: oferece a conversão automática."""
        from . import fbupgrade
        try:
            if panel.current_class().name != "firebird":
                return
            params = panel.params()
        except Exception:
            return
        db = (params.get("database") or "").strip()
        if not db or not os.path.isfile(db) or not fbupgrade.precisa_converter(db):
            return
        if "-820" not in (err or "") and "unsupported on-disk structure" not in (err or "").lower():
            return
        if fbupgrade.encontrar_gbak25() is None:
            messagebox.showinfo(
                "Base de versão antiga",
                f"{os.path.basename(db)} é {fbupgrade.versao_texto(db)}, e o motor incluído "
                "é 3.0.\n\nO gbak do Firebird 2.5 não foi encontrado, por isso a conversão "
                "automática não está disponível.\n\nInstale o Firebird 2.5 (ou copie a pasta "
                "'fb25' para junto do programa) e tente de novo.", parent=self)
            return
        if not messagebox.askyesno(
                "Base de versão antiga",
                f"{os.path.basename(db)} é {fbupgrade.versao_texto(db)} e não abre no motor "
                "3.0 incluído.\n\nO DBMover pode convertê-la agora: faz backup com o gbak 2.5 "
                "e restaura numa base NOVA em 3.0 (a original não é alterada).\n\nConverter?",
                parent=self):
            return
        destino = filedialog.asksaveasfilename(
            parent=self, title="Guardar a base convertida como",
            defaultextension=os.path.splitext(db)[1] or ".fdb",
            initialdir=os.path.dirname(db) or ".",
            initialfile=os.path.basename(fbupgrade.nome_convertido(db)))
        if not destino:
            return
        panel.test_btn.state(["disabled"])
        panel.status.set("a converter a base para 3.0…")
        self.log_line("INFO", f"Conversão de {db} ({fbupgrade.versao_texto(db)}) → {destino}")
        user = params.get("user") or "SYSDBA"
        senha = params.get("password") or "masterkey"

        def work():
            try:
                novo = fbupgrade.converter(db, destino, user=user, password=senha,
                                           log=lambda lvl, msg: self.post("log", (lvl, msg)))
                self.post("conv_ok", (panel, novo))
            except Exception as exc:
                self.post("conv_fail", (panel, str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _handle(self, kind, payload):
        if kind == "upd_info":
            self._upd_info(*payload)
        elif kind == "upd_progresso":
            self._upd_progresso(*payload)
        elif kind == "upd_baixado":
            self._upd_baixado(payload)
        elif kind == "upd_erro":
            self._upd_erro(*payload)
        elif kind == "log":
            level, msg = payload
            self.log.configure(state="normal")
            self.log.insert("end", f"[{level:5}] {msg}\n", LEVEL_TAGS.get(level, "info"))
            self.log.see("end")
            self.log.configure(state="disabled")
        elif kind == "status":
            self.status_var.set(payload)
        elif kind == "progress":
            self.progress["value"] = payload
        elif kind == "test_ok":
            panel, info = payload
            panel.status.set(f"OK · {info}")
            panel.test_btn.state(["!disabled"])
        elif kind == "test_fail":
            panel, err = payload
            dica = self._dica_erro(panel, err)
            panel.status.set(f"Falhou · {err[:160]}")
            panel.test_btn.state(["!disabled"])
            self.log_line("ERROR", err)
            messagebox.showwarning("Ligação falhou", err + ("\n\n" + dica if dica else ""),
                                   parent=self)
            self._oferecer_conversao(panel, err)
        elif kind == "conv_ok":
            panel, destino = payload
            panel.test_btn.state(["!disabled"])
            panel.vars["database"].set(destino)
            self.log_line("OK", f"Base convertida para 3.0: {destino}")
            self.store.add_recente(destino)
            panel.status.set("base convertida — a testar…")
            panel.test()
        elif kind == "conv_fail":
            panel, err = payload
            panel.test_btn.state(["!disabled"])
            panel.status.set("conversão falhou")
            self.log_line("ERROR", err)
            messagebox.showerror("Conversão falhou", err, parent=self)
        elif kind == "tables":
            self.tables = payload
            if self.pending_tables is not None:
                self.selected = {t.name for t in self.tables
                                 if t.kind == "table" and t.name in self.pending_tables}
                self.pending_tables = None
            else:
                self.selected = {t.name for t in self.tables if t.kind == "table"}
            self._render_tables()
        elif kind == "finished":
            self._on_finished(payload)
        elif kind == "clean_tables":
            self.tab_clean.set_tables(payload)
        elif kind == "clean_preview":
            self.tab_clean.set_preview(payload)
        elif kind == "clean_done":
            self.tab_clean.show_result(*payload)
        elif kind == "error":
            messagebox.showerror("DBMover", payload)

    def log_line(self, level: str, msg: str) -> None:
        self.post("log", (level, msg))

    # ------------------------------------------------------------- conexões
    def _panels(self):
        return self.src_panel, self.dst_panel

    def load_tables(self):
        try:
            src = self.src_panel.dialect()
        except Exception as exc:
            messagebox.showerror("DBMover", f"Configuração da origem inválida:\n{exc}")
            return
        self.post("status", "a ler a lista de tabelas…")
        self.log_line("INFO", "A ligar à origem para listar tabelas…")

        def work():
            try:
                conn = src.connect()
                try:
                    tables = src.list_tables(conn)
                    for t in tables:
                        if t.kind != "table":
                            continue
                        try:
                            t.row_count = src.count_rows(conn, t)
                        except Exception:
                            t.row_count = None
                finally:
                    src.close(conn)
                self.post("tables", tables)
                self.post("status", f"{len(tables)} tabelas carregadas.")
                self.post("log", ("OK", f"{len(tables)} tabelas encontradas na origem."))
            except Exception as exc:
                self.post("log", ("ERROR", f"Falha ao listar tabelas: {exc}"))
                self.post("error", f"Não foi possível ler as tabelas:\n{exc}")

        threading.Thread(target=work, daemon=True).start()

    def _render_tables(self):
        flt = self.filter_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        shown = 0
        for t in self.tables:
            if flt and flt not in t.name.lower():
                continue
            sel = "☑" if t.name in self.selected else "☐"
            state = "vista — ignorada" if t.kind == "view" else ""
            rows = "" if t.row_count is None else f"{t.row_count:,}".replace(",", ".")
            self.tree.insert("", "end", iid=t.name, values=(sel, t.name, rows, state))
            shown += 1
        n = len(self.selected)
        self.count_var.set(f"{n} selecionada(s) de {shown} visível(is)")

    def _on_tree_click(self, event):
        item = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not item:
            return
        if col in ("#1", "#2"):
            self._toggle(item)

    def _toggle_focus(self):
        item = self.tree.focus()
        if item:
            self._toggle(item)

    def _toggle(self, item):
        if item in self.selected:
            self.selected.discard(item)
        else:
            self.selected.add(item)
        self._render_tables()
        self.tree.selection_set(item)

    def _select_all(self, value: bool):
        self.selected = {t.name for t in self.tables if t.kind == "table"} if value else set()
        self._render_tables()

    def _invert(self):
        visible = [t.name for t in self.tables if t.kind == "table"]
        self.selected = {n for n in visible if n not in self.selected}
        self._render_tables()

    # ---------------------------------------------------------------- opções
    def _json_field(self, widget: tk.Text, name: str) -> dict:
        text = widget.get("1.0", "end").strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{name}: JSON inválido ({exc})")

    def collect_options(self) -> TransferOptions:
        prefix = []
        for line in self.prefix_text.get("1.0", "end").splitlines():
            line = line.strip()
            if not line or "=" not in line:
                continue
            a, b = line.split("=", 1)
            prefix.append([a.strip(), b.strip()])
        try:
            batch = int(self.batch_var.get())
            maxerr = int(self.maxerr_var.get())
        except ValueError:
            raise ValueError("Lote e limite de erros devem ser números inteiros.")
        return TransferOptions(
            conflict=self.conflict_var.get(), batch_size=max(1, batch),
            create_missing_tables=self.opt_create.get(),
            disable_triggers=self.opt_triggers.get(),
            verify=self.opt_verify.get(), sync_sequences=self.opt_seqs.get(),
            stop_on_error=self.opt_stop.get(), max_errors=max(1, maxerr),
            dry_run=self.opt_dry.get(), include_views=self.opt_views.get(),
            prefix_map=prefix,
            column_map=self._json_field(self.map_text, "Renomear colunas"),
            fill_columns=self._json_field(self.fill_text, "Preencher colunas"),
        )

    # -------------------------------------------------------------- execução
    def start_run(self, dry: bool = False):
        if self._busy:
            return
        if not self.tables:
            messagebox.showinfo("DBMover", "Carregue primeiro as tabelas da origem (aba 2).")
            self.nb.select(1)
            return
        tables = sorted(self.selected)
        if not tables:
            messagebox.showinfo("DBMover", "Selecione pelo menos uma tabela.")
            self.nb.select(1)
            return
        try:
            src = self.src_panel.dialect()
            dst = self.dst_panel.dialect()
            opts = self.collect_options()
        except Exception as exc:
            messagebox.showerror("DBMover", f"Verifique as opções:\n{exc}")
            return
        opts.dry_run = opts.dry_run or dry
        modo = "SIMULAÇÃO (nada será gravado)" if opts.dry_run else "TRANSFERÊNCIA EFETIVA"
        if not messagebox.askokcancel(
                "Confirmar", f"{modo}\n\nOrigem: {self.src_panel.current_class().label}\n"
                             f"Destino: {self.dst_panel.current_class().label}\n"
                             f"Tabelas: {len(tables)}\n"
                             f"Conflitos: {dict((c[0], c[1]) for c in CONFLICTS)[opts.conflict]}\n\n"
                             "Continuar?"):
            return
        self._set_busy(True)
        self.cancel_event.clear()
        self.progress["value"] = 0
        self.report_paths = {}
        self.report_btn.state(["disabled"])
        self.log_line("INFO", f"=== Início {datetime.now():%H:%M:%S} · {len(tables)} tabela(s) · "
                              f"{'simulação' if opts.dry_run else 'gravação'} ===")

        def on_log(level, msg):
            self.post("log", (level, msg))

        def on_progress(table, pct, msg):
            try:
                idx = tables.index(table)
            except ValueError:
                idx = 0
            overall = (idx + max(0.0, min(1.0, pct))) / max(1, len(tables)) * 100
            self.post("progress", overall)
            self.post("status", f"{table}: {msg}")

        eng = Engine(src, dst, opts, log=on_log, progress=on_progress, cancel=self.cancel_event)
        self.engine = eng

        def work():
            try:
                result = eng.run(tables)
                self.post("finished", result)
            except Exception as exc:
                self.post("log", ("ERROR", f"Falha inesperada: {exc}"))
                self.post("log", ("DEBUG", traceback.format_exc()))
                self.post("finished", None)

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def cancel_run(self):
        if self._busy:
            self.cancel_event.set()
            self.status_var.set("a cancelar… (termina no fim do lote atual)")
            self.log_line("WARN", "Cancelamento pedido pelo utilizador.")

    def _set_busy(self, busy: bool):
        self._busy = busy
        state = ["disabled"] if busy else ["!disabled"]
        for btn in (self.run_btn, self.sim_btn):
            btn.state(state)
        self.cancel_btn.state(["!disabled"] if busy else ["disabled"])

    def _on_finished(self, result):
        self._set_busy(False)
        self.progress["value"] = 100 if result else 0
        if result is None:
            self.status_var.set("terminou com erro — ver registo")
            messagebox.showerror("DBMover", "A transferência terminou com erro. Consulte o registo.")
            return
        t = result.totals
        try:
            os.makedirs(REPORT_DIR, exist_ok=True)
            base = os.path.join(REPORT_DIR, f"relatorio_{datetime.now():%Y%m%d_%H%M%S}")
            self.report_paths = rep.write_all(result, base)
        except Exception as exc:
            self.log_line("WARN", f"Não foi possível gravar o relatório: {exc}")
        self.report_btn.state(["!disabled"])
        self.status_var.set(f"concluído: {t['inseridas']} inseridas, {t['falhadas']} falhadas")
        msg = (f"Tabelas: {t['tabelas']}\nLinhas na origem: {t['linhas_origem']}\n"
               f"Inseridas: {t['inseridas']}\nAtualizadas: {t['atualizadas']}\n"
               f"Ignoradas: {t['ignoradas']}\nFalhadas: {t['falhadas']}\n"
               f"Duração: {result.options.get('duracao_total')}s")
        if result.fatal:
            msg += f"\n\nFALHA: {result.fatal}"
        if result.cancelled:
            msg += "\n\n(cancelada pelo utilizador)"
        if result.verification:
            msg += "\n\nVerificação: " + ("sem discrepâncias." if result.verification.get("ok")
                                          else "há discrepâncias — ver relatório.")
        if self.report_paths:
            msg += f"\n\nRelatório: {self.report_paths.get('html', '')}"
        (messagebox.showwarning if result.fatal or t["falhadas"] else messagebox.showinfo)(
            "DBMover — resultado", msg)

    def open_report(self):
        path = self.report_paths.get("html") or self.report_paths.get("txt")
        if path and os.path.exists(path):
            webbrowser.open("file://" + os.path.abspath(path))
        else:
            messagebox.showinfo("DBMover", "Ainda não há relatório.")

    # ------------------------------------------------------------ ficheiros
    def save_config(self):
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("Configuração", "*.json")])
        if not path:
            return
        data = dict(
            version=__version__,
            src_type=self.src_panel.current_class().name,
            src=self.src_panel.params(),
            dst_type=self.dst_panel.current_class().name,
            dst=self.dst_panel.params(),
            tables=sorted(self.selected),
            conflict=self.conflict_var.get(),
            batch_size=self.batch_var.get(),
            create_missing_tables=self.opt_create.get(),
            disable_triggers=self.opt_triggers.get(),
            verify=self.opt_verify.get(),
            sync_sequences=self.opt_seqs.get(),
            stop_on_error=self.opt_stop.get(),
            prefix_map=[[a, b] for a, b in self.collect_options().prefix_map],
            column_map=self.collect_options().column_map,
            fill_columns=self.collect_options().fill_columns,
        )
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        self.log_line("OK", f"Configuração guardada em {path}")

    def load_config(self):
        path = filedialog.askopenfilename(filetypes=[("Configuração", "*.json"), ("Todos", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.src_panel.set_type(data.get("src_type", "firebird"))
            self.src_panel.set_params(data.get("src", {}))
            self.dst_panel.set_type(data.get("dst_type", "firebird"))
            self.dst_panel.set_params(data.get("dst", {}))
            self.conflict_var.set(data.get("conflict", "skip"))
            self.batch_var.set(str(data.get("batch_size", "500")))
            self.opt_create.set(bool(data.get("create_missing_tables")))
            self.opt_triggers.set(bool(data.get("disable_triggers")))
            self.opt_verify.set(bool(data.get("verify", True)))
            self.opt_seqs.set(bool(data.get("sync_sequences", True)))
            self.opt_stop.set(bool(data.get("stop_on_error")))
            self.prefix_text.delete("1.0", "end")
            self.prefix_text.insert("1.0", "\n".join(f"{a}={b}" for a, b in data.get("prefix_map", [])))
            self.map_text.delete("1.0", "end")
            self.map_text.insert("1.0", json.dumps(data.get("column_map", {}), ensure_ascii=False))
            self.fill_text.delete("1.0", "end")
            self.fill_text.insert("1.0", json.dumps(data.get("fill_columns", {}), ensure_ascii=False))
            self.log_line("OK", f"Configuração carregada de {path}")
        except Exception as exc:
            messagebox.showerror("DBMover", f"Não foi possível ler a configuração:\n{exc}")

    # ----------------------------------------------------- perfis de tarefa
    def _transfer_profile_data(self) -> dict:
        opts = self.collect_options()
        return dict(
            tipo="transferencia",
            origem=dict(sgbd=self.src_panel.current_class().name,
                        params=self.src_panel.params()),
            destino=dict(sgbd=self.dst_panel.current_class().name,
                         params=self.dst_panel.params()),
            tabelas=sorted(self.selected),
            conflict=self.conflict_var.get(), batch_size=self.batch_var.get(),
            max_errors=self.maxerr_var.get(),
            create_missing_tables=self.opt_create.get(),
            disable_triggers=self.opt_triggers.get(),
            verify=self.opt_verify.get(), sync_sequences=self.opt_seqs.get(),
            stop_on_error=self.opt_stop.get(), include_views=self.opt_views.get(),
            prefix_map=[[a, b] for a, b in opts.prefix_map],
            column_map=opts.column_map, fill_columns=opts.fill_columns)

    def save_transfer_profile(self):
        nome = simpledialog.askstring("Guardar perfil de transferência",
                                      "Nome do perfil:", parent=self)
        if not nome:
            return
        try:
            data = self._transfer_profile_data()
        except Exception as exc:
            messagebox.showerror("DBMover", f"Verifique as opções:\n{exc}")
            return
        self.store.put(nome.strip(), data)
        self.tprof_combo["values"] = self.store.names("transferencia")
        self.tprof_var.set(nome.strip())
        self.log_line("OK", f"Perfil de transferência '{nome.strip()}' guardado "
                            f"({len(data['tabelas'])} tabela(s), "
                            f"{len(data['fill_columns'])} tabela(s) com colunas a preencher).")

    def load_transfer_profile(self):
        p = self.store.get(self.tprof_var.get())
        if not p:
            return
        try:
            self.src_panel.set_type(p["origem"].get("sgbd", "firebird"))
            self.src_panel.set_params(p["origem"].get("params", {}))
            self.dst_panel.set_type(p["destino"].get("sgbd", "firebird"))
            self.dst_panel.set_params(p["destino"].get("params", {}))
            self.conflict_var.set(p.get("conflict", "skip"))
            self.batch_var.set(str(p.get("batch_size", 500)))
            self.maxerr_var.set(str(p.get("max_errors", 200)))
            self.opt_create.set(bool(p.get("create_missing_tables")))
            self.opt_triggers.set(bool(p.get("disable_triggers")))
            self.opt_verify.set(bool(p.get("verify", True)))
            self.opt_seqs.set(bool(p.get("sync_sequences", True)))
            self.opt_stop.set(bool(p.get("stop_on_error")))
            self.opt_views.set(bool(p.get("include_views")))
            self.prefix_text.delete("1.0", "end")
            self.prefix_text.insert("1.0", "\n".join(f"{a}={b}" for a, b in p.get("prefix_map", [])))
            self.map_text.delete("1.0", "end")
            self.map_text.insert("1.0", json.dumps(p.get("column_map", {}), ensure_ascii=False))
            self.fill_text.delete("1.0", "end")
            self.fill_text.insert("1.0", json.dumps(p.get("fill_columns", {}), ensure_ascii=False))
        except Exception as exc:
            messagebox.showerror("DBMover", f"Não foi possível aplicar o perfil:\n{exc}")
            return
        tabelas = set(p.get("tabelas") or [])
        if self.tables:
            self.selected = {t.name for t in self.tables if t.name in tabelas}
            self._render_tables()
            self.pending_tables = None
        else:
            self.pending_tables = tabelas
        self.log_line("OK", f"Perfil '{p['nome']}' carregado. "
                            "Se ainda não carregou as tabelas, faça-o na aba 2.")

    def delete_transfer_profile(self):
        nome = self.tprof_var.get()
        if not nome:
            return
        if messagebox.askyesno("Apagar perfil", f"Apagar o perfil '{nome}'?"):
            self.store.delete(nome)
            self.tprof_var.set("")
            self.tprof_combo["values"] = self.store.names("transferencia")

    # ----------------------------------------------------------- atualizações
    def _verificar_atualizacoes(self, manual: bool = True):
        from . import updater
        if self._upd_busy:
            if manual:
                messagebox.showinfo("Atualizações", "Já está a verificar atualizações.",
                                    parent=self)
            return
        self._upd_busy = True
        self._upd_manual = manual
        if manual:
            self.status_var.set("a procurar atualizações…")
        self.log_line("INFO", f"a procurar atualizações em {updater.repo()}…")

        def trabalhar():
            try:
                info = updater.consultar()
                self.queue.put(("upd_info", (info, manual)))
            except Exception as exc:  # rede, 404, JSON inválido
                self.queue.put(("upd_erro", (str(exc), manual)))

        threading.Thread(target=trabalhar, daemon=True).start()

    def _upd_info(self, info: dict, manual: bool):
        from . import updater
        self._upd_busy = False
        remota = info.get("versao") or info.get("tag") or "?"
        if not updater.ha_novidade(remota, __version__):
            self.status_var.set(f"{__app_name__} {__version__} — atualizado")
            self.log_line("OK", f"versão mais recente: {remota}")
            if manual:
                messagebox.showinfo(
                    "Atualizações",
                    f"Já tem a versão mais recente ({__version__}).\n\n"
                    f"Última publicada: {remota}", parent=self)
            return
        self.log_line("OK", f"nova versão disponível: {remota} (tem {__version__})")
        self.status_var.set(f"nova versão {remota} disponível")
        notas = (info.get("notas") or "").strip()
        if len(notas) > 700:
            notas = notas[:700] + "…"
        texto = (f"Há uma versão nova: {remota} (a sua é {__version__}).\n\n"
                 f"{notas}\n\nDescarregar e instalar agora?\n"
                 "O programa fecha, instala a nova versão e pode voltar a abrir.")
        if not messagebox.askyesno("Nova versão disponível", texto, parent=self):
            return
        escolhido = updater.escolher_instalador(info.get("assets") or [])
        if not escolhido:
            messagebox.showwarning(
                "Atualizações",
                "A versão publicada não tem instalador anexado.\n"
                f"Abra a página da Release: {info.get('pagina')}", parent=self)
            return
        nome, url, tamanho = escolhido
        destino = os.path.join(updater.pasta_destino(), nome)
        self._upd_busy = True
        self.status_var.set(f"a descarregar {nome}…")
        self.progress["value"] = 0

        def descarregar():
            try:
                updater.baixar(url, destino,
                               progresso=lambda lidos, total: self.queue.put(
                                   ("upd_progresso", (lidos, total))))
                self.queue.put(("upd_baixado", destino))
            except Exception as exc:
                self.queue.put(("upd_erro", (str(exc), True)))

        threading.Thread(target=descarregar, daemon=True).start()

    def _upd_progresso(self, lidos: int, total: int):
        if total:
            self.progress["value"] = min(100, int(lidos * 100 / total))
            self.status_var.set(f"a descarregar… {lidos // 1024} KB de {total // 1024} KB")
        else:
            self.status_var.set(f"a descarregar… {lidos // 1024} KB")

    def _upd_baixado(self, caminho: str):
        from . import updater
        self._upd_busy = False
        self.progress["value"] = 0
        self.status_var.set("atualização descarregada")
        if not messagebox.askyesno(
                "Instalar atualização",
                "A atualização foi descarregada.\n\n"
                "Instalar agora? O DBMover vai fechar e o instalador abre no modo silencioso.",
                parent=self):
            messagebox.showinfo("Atualizações",
                                f"O instalador ficou guardado em:\n{caminho}", parent=self)
            return
        try:
            updater.aplicar(caminho)
        except Exception as exc:
            messagebox.showwarning("Atualizações", str(exc), parent=self)
            return
        self.destroy()

    def _upd_erro(self, msg: str, manual: bool):
        self._upd_busy = False
        self.progress["value"] = 0
        self.log_line("AVISO", f"atualização: {msg}")
        self.status_var.set("não foi possível verificar atualizações")
        if manual:
            messagebox.showwarning("Atualizações", msg, parent=self)

    # ----------------------------------------------------------------- ajuda
    def show_dialects(self):
        st = driver_status()
        lines = []
        for cls in list_dialects():
            ok = "instalado" if st.get(cls.name) else "driver não instalado"
            lines.append(f"{cls.label:14} ({cls.name:9}) — {ok}\n    {cls.driver_hint}")
        messagebox.showinfo("SGBDs suportados", "\n\n".join(lines))

    def show_about(self):
        from . import updater
        messagebox.showinfo(
            "Sobre", f"{__app_name__} {__version__}\n\nTransferência de dados entre bancos SQL.\n"
                     "Copia apenas dados, tabela a tabela, casando as colunas pelo nome.\n\n"
                     "Firebird · PostgreSQL · MySQL/MariaDB · SQL Server · SQLite · ODBC\n\n"
                     f"Atualizações: {updater.repo()}  (Ajuda → Procurar atualizações)")

    def _on_close(self):
        if self._busy:
            if not messagebox.askyesno("DBMover", "Há uma transferência em curso. Sair mesmo assim?"):
                return
            self.cancel_event.set()
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
