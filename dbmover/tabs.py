"""Abas de manutenção (SGBD) e de limpeza com preservação de registos."""
from __future__ import annotations

import os
import threading
import traceback
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .cleaner import Cleaner, CleanRule, write_clean_report
from .maintenance import Maintainer


class MaintenanceTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.maintainer: Maintainer | None = None

        from .app import ConnectionPanel
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.panel = ConnectionPanel(top, "Banco a manter", app)
        self.panel.pack(side="left", fill="both", expand=True)
        side = ttk.Frame(top)
        side.pack(side="left", fill="y", padx=(8, 0))
        ttk.Button(side, text="Usar o banco de destino", command=self.copy_dest).pack(fill="x")
        ttk.Button(side, text="Carregar operações", command=self.load_ops).pack(fill="x", pady=4)
        ttk.Button(side, text="Recomendadas para este SGBD", command=self.run_recommended).pack(fill="x")
        ttk.Separator(side).pack(fill="x", pady=8)
        ttk.Label(side, text="Perfil de manutenção:").pack(anchor="w")
        self.prof_var = tk.StringVar()
        self.prof_combo = ttk.Combobox(side, textvariable=self.prof_var, state="readonly",
                                       width=26, values=self.app.store.names("manutencao"))
        self.prof_combo.pack(fill="x", pady=(2, 4))
        ttk.Button(side, text="Guardar perfil…",
                   command=self.save_profile).pack(fill="x")
        ttk.Button(side, text="Carregar perfil",
                   command=self.load_profile).pack(fill="x", pady=2)
        ttk.Button(side, text="Apagar perfil",
                   command=self.delete_profile).pack(fill="x")

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, pady=(8, 0))
        left = ttk.LabelFrame(mid, text="Operações disponíveis", padding=6)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.tree = ttk.Treeview(left, columns=("op", "desc"), show="headings", selectmode="extended",
                                 height=8)
        self.tree.heading("op", text="Operação")
        self.tree.heading("desc", text="O que faz")
        self.tree.column("op", width=230, anchor="w")
        self.tree.column("desc", width=330, anchor="w")
        self.tree.pack(fill="both", expand=True)

        right = ttk.LabelFrame(mid, text="Ficheiros e execução", padding=8)
        right.pack(side="left", fill="both", expand=False)
        ttk.Label(right, text="Backup (.fbk) / ficheiro a restaurar:").pack(anchor="w")
        self.backup_var = tk.StringVar()
        row = ttk.Frame(right)
        row.pack(fill="x", pady=(2, 6))
        ttk.Entry(row, textvariable=self.backup_var, width=36).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="…", width=3, command=self._pick_backup).pack(side="left", padx=(4, 0))
        ttk.Label(right, text="Base nova (restauro / atualização de versão):").pack(anchor="w")
        self.restore_var = tk.StringVar()
        row2 = ttk.Frame(right)
        row2.pack(fill="x", pady=(2, 8))
        ttk.Entry(row2, textvariable=self.restore_var, width=36).pack(side="left", fill="x", expand=True)
        ttk.Button(row2, text="…", width=3, command=self._pick_restore).pack(side="left", padx=(4, 0))
        ttk.Button(right, text="Executar selecionadas", style="Accent.TButton",
                   command=self.run_selected).pack(fill="x")
        ttk.Label(right, text="A base é sempre a indicada acima;\noperações destrutivas estão "
                              "assinaladas.", style="Sub.TLabel",
                  wraplength=300).pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------------ util
    def copy_dest(self):
        d = self.app.dst_panel
        self.panel.set_type(d.current_class().name)
        self.panel.set_params(d.params())

    # --------------------------------------------------------------- perfis
    def refresh_profiles(self):
        try:
            self.prof_combo["values"] = self.app.store.names("manutencao")
        except Exception:
            pass

    def save_profile(self):
        from tkinter import simpledialog
        nome = simpledialog.askstring("Perfil de manutenção", "Nome do perfil:", parent=self)
        if not nome:
            return
        try:
            params = self.panel.params()
        except Exception as exc:
            messagebox.showerror("DBMover", str(exc))
            return
        self.app.store.put(nome.strip(), dict(
            tipo="manutencao",
            banco=dict(sgbd=self.panel.current_class().name, params=params),
            backup=self.backup_var.get().strip(),
            restauro=self.restore_var.get().strip()))
        self.refresh_profiles()
        self.prof_var.set(nome.strip())
        self.app.log_line("OK", f"Perfil de manutenção '{nome.strip()}' guardado.")

    def load_profile(self):
        p = self.app.store.get(self.prof_var.get())
        if not p:
            return
        banco = p.get("banco", {})
        self.panel.set_type(banco.get("sgbd", "firebird"))
        self.panel.set_params(banco.get("params", {}))
        self.backup_var.set(p.get("backup", ""))
        self.restore_var.set(p.get("restauro", ""))
        self.app.log_line("OK", f"Perfil de manutenção '{p['nome']}' carregado.")

    def delete_profile(self):
        nome = self.prof_var.get()
        if nome and messagebox.askyesno("Apagar perfil", f"Apagar o perfil '{nome}'?"):
            self.app.store.delete(nome)
            self.prof_var.set("")
            self.refresh_profiles()

    def _pick_backup(self):
        path = filedialog.asksaveasfilename(defaultextension=".fbk",
                                            filetypes=[("Backup Firebird", "*.fbk"), ("Todos", "*.*")])
        if path:
            self.backup_var.set(path)

    def _pick_restore(self):
        path = filedialog.asksaveasfilename(defaultextension=".fdb",
                                            filetypes=[("Base Firebird", "*.fdb"), ("Todos", "*.*")])
        if path:
            self.restore_var.set(path)

    def load_ops(self):
        try:
            m = Maintainer(self.panel.dialect(), log=self.app.log_line)
        except Exception as exc:
            messagebox.showerror("DBMover", f"Configuração inválida:\n{exc}")
            return
        self.maintainer = m
        self.tree.delete(*self.tree.get_children())
        rec = set(m.recommended())
        for op in m.operations():
            label = op.label + ("  ★" if op.key in rec else "")
            if op.destructive:
                label += "  ⚠"
            self.tree.insert("", "end", iid=op.key, values=(label, op.description))
        self.app.log_line("OK", f"{len(m.operations())} operações de manutenção carregadas "
                                f"para {self.panel.current_class().label} (★ = recomendadas).")

    def _run_async(self, keys: list[str]):
        if not self.maintainer:
            self.load_ops()
        if not self.maintainer or not keys:
            messagebox.showinfo("DBMover", "Carregue as operações e selecione pelo menos uma.")
            return
        names = ", ".join(keys)
        if not messagebox.askokcancel("Confirmar manutenção",
                                      f"Executar no banco:\n{self.panel.current_class().label} · "
                                      f"{self.panel.params().get('database')}\n\n{names}"):
            return
        backup = self.backup_var.get().strip()
        restore = self.restore_var.get().strip()

        def work():
            try:
                for k in keys:
                    self.app.post("status", f"manutenção: {k}…")
                    self.maintainer.run(k, backup_path=backup, restore_to=restore)
            except Exception as exc:
                self.app.post("log", ("ERROR", f"Manutenção falhou: {exc}"))
                self.app.post("log", ("DEBUG", traceback.format_exc()))
            finally:
                self.app.post("status", "manutenção concluída")
                res = getattr(self.maintainer, "results", [])
                if res:
                    self.app.post("log", ("OK" if all(r.ok for r in res) else "WARN",
                                          f"{sum(1 for r in res if r.ok)}/{len(res)} operações OK"))

        threading.Thread(target=work, daemon=True).start()

    def run_selected(self):
        keys = list(self.tree.selection())
        if not keys:
            messagebox.showinfo("DBMover", "Selecione uma ou mais operações na lista.")
            return
        self._run_async(keys)

    def run_recommended(self):
        if not self.maintainer:
            self.load_ops()
        if not self.maintainer:
            return
        self._run_async(self.maintainer.recommended())


class CleanTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.tables: list = []
        self.selected: set[str] = set()
        self.filters: dict[str, str] = {}
        self.cleaner: Cleaner | None = None
        self.pending = None

        from .app import ConnectionPanel
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.panel = ConnectionPanel(top, "Banco a limpar (a base original nunca é alterada)", app)
        self.panel.pack(side="left", fill="both", expand=True)
        side = ttk.Frame(top)
        side.pack(side="left", fill="y", padx=(8, 0))
        ttk.Button(side, text="Usar o banco de origem", command=self.copy_src).pack(fill="x")
        ttk.Button(side, text="Carregar tabelas", command=self.load_tables).pack(fill="x", pady=4)

        pbar = ttk.Frame(self)
        pbar.pack(fill="x", pady=(8, 0))
        ttk.Label(pbar, text="Perfil de limpeza:").pack(side="left")
        self.prof_var = tk.StringVar()
        self.prof_combo = ttk.Combobox(pbar, textvariable=self.prof_var, state="readonly",
                                       width=28, values=self.app.store.names("limpeza"))
        self.prof_combo.pack(side="left", padx=6)
        ttk.Button(pbar, text="Guardar perfil…",
                   command=self.save_profile).pack(side="left")
        ttk.Button(pbar, text="Carregar",
                   command=self.load_profile).pack(side="left", padx=4)
        ttk.Button(pbar, text="Apagar",
                   command=self.delete_profile).pack(side="left")
        ttk.Label(pbar, text="(banco, tabelas, filtros e caminho da cópia)",
                  style="Sub.TLabel").pack(side="left", padx=8)

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text="Selecionar todas", command=lambda: self._all(True)).pack(side="left")
        ttk.Button(bar, text="Limpar seleção", command=lambda: self._all(False)).pack(side="left", padx=4)
        ttk.Label(bar, text="Cópia limpa em:").pack(side="left", padx=(14, 4))
        self.copy_var = tk.StringVar()
        ttk.Entry(bar, textvariable=self.copy_var, width=40).pack(side="left")
        ttk.Button(bar, text="…", width=3, command=self._pick_copy).pack(side="left", padx=(4, 0))

        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True, pady=(6, 0))
        cols = ("sel", "tabela", "linhas", "apagar", "filtro")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse", height=8)
        for c, txt, w, anchor in (("sel", "", 36, "center"), ("tabela", "Tabela", 240, "w"),
                                  ("linhas", "Linhas", 90, "e"), ("apagar", "A apagar", 90, "e"),
                                  ("filtro", "Filtro (linhas a manter)", 420, "w")):
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c == "filtro"))
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._click)

        fbar = ttk.Frame(self)
        fbar.pack(fill="x", pady=(6, 0))
        ttk.Label(fbar, text="Linhas a MANTER na tabela selecionada:").pack(side="left")
        self.filter_var = tk.StringVar()
        ttk.Entry(fbar, textvariable=self.filter_var, width=52).pack(side="left", padx=6)
        ttk.Button(fbar, text="Aplicar", command=self._apply_filter).pack(side="left")
        ttk.Button(fbar, text="Apagar tudo", command=lambda: self._set_filter("")).pack(side="left", padx=4)
        ttk.Label(self, text="Exemplos: CLI_CODIGO IN (1,2) · DATA >= '2024-01-01' · "
                             "EMPRESA = 1 AND ATIVO = 1 · (vazio = apaga toda a tabela)",
                  style="Sub.TLabel").pack(anchor="w", pady=(4, 0))

        act = ttk.Frame(self)
        act.pack(fill="x", pady=(8, 0))
        ttk.Button(act, text="Pré-visualizar", command=self.preview).pack(side="left")
        ttk.Button(act, text="Criar cópia limpa", style="Accent.TButton",
                   command=self.run_clean).pack(side="left", padx=6)
        self.info = tk.StringVar(value="—")
        ttk.Label(act, textvariable=self.info, style="Sub.TLabel").pack(side="left", padx=10)

    # ------------------------------------------------------------------ util
    def copy_src(self):
        s = self.app.src_panel
        self.panel.set_type(s.current_class().name)
        self.panel.set_params(s.params())

    def _pick_copy(self):
        path = filedialog.asksaveasfilename(defaultextension=".fdb",
                                            filetypes=[("Firebird", "*.fdb"), ("SQLite", "*.db"),
                                                       ("Todos", "*.*")])
        if path:
            self.copy_var.set(path)

    # --------------------------------------------------------------- perfis
    def refresh_profiles(self):
        try:
            self.prof_combo["values"] = self.app.store.names("limpeza")
        except Exception:
            pass

    def save_profile(self):
        from tkinter import simpledialog
        nome = simpledialog.askstring("Perfil de limpeza", "Nome do perfil:", parent=self)
        if not nome:
            return
        try:
            params = self.panel.params()
        except Exception as exc:
            messagebox.showerror("DBMover", str(exc))
            return
        self.app.store.put(nome.strip(), dict(
            tipo="limpeza",
            banco=dict(sgbd=self.panel.current_class().name, params=params),
            tabelas=sorted(self.selected),
            filtros=dict(self.filters),
            copia=self.copy_var.get().strip()))
        self.refresh_profiles()
        self.prof_var.set(nome.strip())
        self.app.log_line("OK", f"Perfil de limpeza '{nome.strip()}' guardado "
                                f"({len(self.selected)} tabela(s), "
                                f"{sum(1 for f in self.filters.values() if f)} com filtro).")

    def load_profile(self):
        p = self.app.store.get(self.prof_var.get())
        if not p:
            return
        banco = p.get("banco", {})
        self.panel.set_type(banco.get("sgbd", "firebird"))
        self.panel.set_params(banco.get("params", {}))
        self.copy_var.set(p.get("copia", ""))
        tabelas = set(p.get("tabelas") or [])
        filtros = dict(p.get("filtros") or {})
        if self.tables:
            self.selected = {t.name for t in self.tables if t.name in tabelas}
            self.filters = {k: v for k, v in filtros.items()
                            if any(t.name == k for t in self.tables)}
            self.pending = None
            self._render()
        else:
            self.selected = tabelas
            self.filters = filtros
            self.pending = (tabelas, filtros)
        self.app.log_line("OK", f"Perfil de limpeza '{p['nome']}' carregado. "
                                "Se ainda não carregou as tabelas, clique em 'Carregar tabelas'.")

    def delete_profile(self):
        nome = self.prof_var.get()
        if nome and messagebox.askyesno("Apagar perfil", f"Apagar o perfil '{nome}'?"):
            self.app.store.delete(nome)
            self.prof_var.set("")
            self.refresh_profiles()

    def load_tables(self):
        try:
            d = self.panel.dialect()
        except Exception as exc:
            messagebox.showerror("DBMover", f"Configuração inválida:\n{exc}")
            return
        self.app.post("status", "a ler tabelas para limpeza…")

        def work():
            try:
                c = Cleaner(d, log=self.app.log_line)
                self.tables = c.tables()
                self.cleaner = c
                self.selected = set()
                self.filters = {}
                self.app.post("clean_tables", self.tables)
                self.app.post("status", f"{len(self.tables)} tabelas prontas para limpeza.")
            except Exception as exc:
                self.app.post("log", ("ERROR", f"Falha ao listar tabelas: {exc}"))
                self.app.post("error", f"Não foi possível ler as tabelas:\n{exc}")

        threading.Thread(target=work, daemon=True).start()

    def set_tables(self, tables):
        self.tables = tables
        if self.pending is not None:
            self.selected = {t.name for t in tables if t.name in self.pending[0]}
            self.filters = {k: v for k, v in self.pending[1].items()
                            if any(t.name == k for t in tables)}
            self.pending = None
        self._render()

    def _render(self):
        self.tree.delete(*self.tree.get_children())
        for t in self.tables:
            sel = "☑" if t.name in self.selected else "☐"
            filt = self.filters.get(t.name, "")
            rows = "" if t.row_count is None else f"{t.row_count:,}".replace(",", ".")
            self.tree.insert("", "end", iid=t.name, values=(sel, t.name, rows, "", filt or "(tudo)"))

    def _click(self, event):
        item = self.tree.identify_row(event.y)
        if item and self.tree.identify_column(event.x) in ("#1", "#2"):
            if item in self.selected:
                self.selected.discard(item)
            else:
                self.selected.add(item)
            self.filter_var.set(self.filters.get(item, ""))
            self._render()
            self.tree.selection_set(item)

    def _all(self, value: bool):
        self.selected = {t.name for t in self.tables} if value else set()
        self._render()

    def _apply_filter(self):
        item = self.tree.focus()
        if not item:
            messagebox.showinfo("DBMover", "Selecione a tabela na lista.")
            return
        self._set_filter(self.filter_var.get().strip())

    def _set_filter(self, value: str):
        item = self.tree.focus()
        if not item:
            return
        if value:
            self.filters[item] = value
            self.selected.add(item)
        else:
            self.filters.pop(item, None)
        self.filter_var.set(value)
        self._render()

    def _rules(self) -> list[CleanRule]:
        return [CleanRule(t, self.filters.get(t, "")) for t in sorted(self.selected)]

    # --------------------------------------------------------------- ações
    def preview(self):
        rules = self._rules()
        if not rules:
            messagebox.showinfo("DBMover", "Marque pelo menos uma tabela.")
            return
        try:
            cleaner = self.cleaner or Cleaner(self.panel.dialect(), log=self.app.log_line)
            self.cleaner = cleaner
        except Exception as exc:
            messagebox.showerror("DBMover", str(exc))
            return

        def work():
            try:
                prev = cleaner.preview(rules)
                for p in prev:
                    if p.error:
                        self.app.post("log", ("ERROR", f"{p.table}: {p.error}"))
                    else:
                        self.app.post("log", ("INFO", f"{p.table}: {p.total} linhas · manter "
                                                      f"{p.keep} · apagar {p.delete}"))
                self.app.post("clean_preview", prev)
            except Exception as exc:
                self.app.post("log", ("ERROR", f"Pré-visualização falhou: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    def set_preview(self, prev):
        by = {p.table: p for p in prev}
        for iid in self.tree.get_children():
            p = by.get(iid)
            vals = list(self.tree.item(iid, "values"))
            if p and not p.error:
                vals[3] = f"{p.delete:,}".replace(",", ".")
            self.tree.item(iid, values=vals)
        total = sum(p.delete for p in prev if not p.error)
        self.info.set(f"{total:,} linhas a apagar".replace(",", "."))
        self.app.log_line("OK", f"Pré-visualização: {total} linhas serão apagadas (nada foi alterado).")

    def run_clean(self):
        rules = self._rules()
        dest = self.copy_var.get().strip()
        if not rules:
            messagebox.showinfo("DBMover", "Marque pelo menos uma tabela.")
            return
        if not dest:
            messagebox.showinfo("DBMover", "Indique o caminho da cópia limpa.")
            return
        if os.path.exists(dest):
            if not messagebox.askyesno("DBMover", f"'{dest}' já existe. Substituir?"):
                return
            try:
                os.remove(dest)
            except OSError as exc:
                messagebox.showerror("DBMover", f"Não foi possível remover o ficheiro: {exc}")
                return
        if not messagebox.askokcancel(
                "Confirmar limpeza",
                "Será criada uma CÓPIA em:\n" + dest +
                "\n\nA base original não é alterada.\n\nTabelas:\n" +
                "\n".join(f"· {r.table}: {'apaga tudo' if not r.keep else 'mantém ' + r.keep}"
                          for r in rules)):
            return
        try:
            cleaner = self.cleaner or Cleaner(self.panel.dialect(), log=self.app.log_line)
            self.cleaner = cleaner
        except Exception as exc:
            messagebox.showerror("DBMover", str(exc))
            return
        self.app.post("status", "a criar a cópia limpa…")

        def work():
            try:
                rep = cleaner.run(rules, dest)
                paths = {}
                if rep.results or rep.preview:
                    os.makedirs(self.app.REPORT_DIR, exist_ok=True)
                    base = os.path.join(self.app.REPORT_DIR,
                                        f"limpeza_{datetime.now():%Y%m%d_%H%M%S}")
                    paths = write_clean_report(rep, base)
                self.app.post("clean_done", (rep, paths))
            except Exception as exc:
                self.app.post("log", ("ERROR", f"Limpeza falhou: {exc}"))
                self.app.post("log", ("DEBUG", traceback.format_exc()))

        threading.Thread(target=work, daemon=True).start()

    def show_result(self, rep, paths):
        t = rep.totals
        self.app.log_line("OK" if not rep.fatal else "ERROR",
                          f"Limpeza: {t['apagadas']} apagadas, {t['mantidas']} mantidas "
                          f"em {t['tabelas']} tabela(s).")
        msg = (f"Cópia limpa: {rep.copy}\nMétodo: {rep.copy_method}\n\n"
               f"Linhas antes: {t['linhas_antes']}\nApagadas: {t['apagadas']}\n"
               f"Mantidas: {t['mantidas']}\n\nA base original não foi alterada.")
        if rep.fatal:
            msg += f"\n\nFALHA: {rep.fatal}"
        bad = [r for r in rep.results if not r.ok]
        if bad:
            msg += "\n\nTabelas com problema:\n" + "\n".join(f"· {r.table}: {r.error[:160]}"
                                                            for r in bad)
        if paths.get("html"):
            msg += f"\n\nRelatório: {paths['html']}"
        self.app.report_paths = paths
        self.app.report_btn.state(["!disabled"])
        (messagebox.showwarning if bad or rep.fatal else messagebox.showinfo)("DBMover — limpeza", msg)
