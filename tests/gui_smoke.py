"""Teste de fumo da GUI: abre a janela, carrega tabelas, faz uma transferência e tira capturas."""
import os
import sys
import tempfile
import time
import tkinter.messagebox as mb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import ImageGrab                       # noqa: E402

from dbmover import app as app_mod               # noqa: E402
from dbmover.profiles import ProfileStore       # noqa: E402

OUT = os.environ.get("SHOTS", "/home/ubuntu/work/dbmover/docs/capturas")
os.makedirs(OUT, exist_ok=True)

# caixas de diálogo automáticas
mb.askokcancel = lambda *a, **k: True
mb.askyesno = lambda *a, **k: True
mb.showinfo = lambda *a, **k: print("[info]", a[1] if len(a) > 1 else "")
mb.showwarning = lambda *a, **k: print("[aviso]", a[1] if len(a) > 1 else "")
mb.showerror = lambda *a, **k: print("[erro]", a[1] if len(a) > 1 else "")

NOME = {"valor": ""}
app_mod.simpledialog.askstring = lambda *a, **k: NOME["valor"]


def pump(app, seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def shot(name):
    img = ImageGrab.grab()
    path = os.path.join(OUT, name)
    img.save(path)
    print("captura:", path)


def wait_for(app, cond, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.05)
    return False


def main():
    app = app_mod.App()
    # perfis num ficheiro temporário para não mexer nos do utilizador
    app.store = ProfileStore(os.path.join(tempfile.mkdtemp(prefix="gui_perfis_"), "perfis.json"))
    app.refresh_all_profiles()
    app.update()
    app.src_panel.set_type("firebird")
    app.src_panel.set_params(dict(host="localhost", port="3050",
                                  database="/tmp/fbtest/destino30.fdb",
                                  user="SYSDBA", password="7030c04d", charset="WIN1252"))
    app.dst_panel.set_type("sqlite")
    app.dst_panel.set_params(dict(database="/tmp/fbtest/gui_destino.db"))
    pump(app, 0.5)
    shot("1_conexoes.png")

    app.load_tables()
    ok = wait_for(app, lambda: len(app.tables) > 0, 60)
    print("tabelas carregadas:", len(app.tables), "ok" if ok else "TIMEOUT")
    app.nb.select(1)
    pump(app, 0.6)
    shot("2_tabelas.png")

    # seleciona poucas tabelas para a demonstração
    app.selected = {"CLIENTE", "ENDERECO", "GRUPO", "SITRIBUTARIA"}
    app._render_tables()
    pump(app, 0.3)

    # ---- arrastar ficheiro + perfis de ligação ----------------------------
    app.dst_panel.on_file_dropped("/tmp/fbtest/gui_destino.db")
    print("arrastar .db ->", app.dst_panel.current_class().name,
          app.dst_panel.vars["database"].get())
    NOME["valor"] = "CIEC 3.0 (localhost)"
    app.src_panel.save_profile()
    NOME["valor"] = "SQLite de teste"
    app.dst_panel.save_profile()
    app.src_panel.set_params(dict(database="/x.fdb", password="errada"))
    app.src_panel.profile_var.set("CIEC 3.0 (localhost)")
    app.src_panel.load_profile()
    print("perfil de ligação recarregado:", app.src_panel.vars["database"].get(),
          "senha ok" if app.src_panel.vars["password"].get() == "7030c04d" else "SENHA ERRADA")
    print("arrastar ativo:", app.dnd_ok, app.src_panel.drop.dnd_ativo)
    app.nb.select(0)
    pump(app, 0.4)
    shot("9_perfis_ligacao.png")

    # ---- perfil de transferência (com campos a preencher) ----------------
    app.prefix_text.insert("1.0", "PRD_=PRO_")
    app.fill_text.delete("1.0", "end")
    app.fill_text.insert("1.0", '{"CLIENTE": {"EMPRESA_ID": "1", "SINCRONIZADO": "0"}}')
    app.conflict_var.set("update")
    NOME["valor"] = "CIEC 2.5 -> 3.0 (clientes)"
    app.save_transfer_profile()
    app.fill_text.delete("1.0", "end")
    app.prefix_text.delete("1.0", "end")
    app.selected = set()
    app._render_tables()
    app.tprof_var.set("CIEC 2.5 -> 3.0 (clientes)")
    app.load_transfer_profile()
    print("perfil de transferência:", sorted(app.selected),
          "preencher:", app.fill_text.get("1.0", "end").strip()[:40],
          "conflito:", app.conflict_var.get())

    app.nb.select(2)
    pump(app, 0.4)
    shot("3_opcoes.png")

    app.conflict_var.set("skip")
    app.opt_create.set(True)
    app.start_run(dry=False)
    done = wait_for(app, lambda: not app._busy and app.engine is not None and
                    app.engine.report.finished != "", 180)
    pump(app, 0.5)
    print("execução terminada:", done)
    shot("4_execucao.png")

    r = app.engine.report
    print("totais:", r.totals, "fatal:", r.fatal)
    print("relatórios:", app.report_paths)

    # ---- manutenção -------------------------------------------------------
    app.nb.select(app.tab_maint)
    app.tab_maint.panel.set_type("firebird")
    app.tab_maint.panel.set_params(dict(host="localhost", port="3050",
                                        database="/tmp/fbtest/gui_destino.db",
                                        user="SYSDBA", password="7030c04d", charset="WIN1252"))
    # a base do teste é SQLite; aponta-se para o Firebird usado na transferência
    app.tab_maint.panel.set_type("sqlite")
    app.tab_maint.panel.set_params(dict(database="/tmp/fbtest/gui_destino.db"))
    app.tab_maint.load_ops()
    pump(app, 0.4)
    app.tab_maint.tree.selection_set(["integrity"])
    app.tab_maint.run_selected()
    wait_for(app, lambda: bool(app.tab_maint.maintainer and app.tab_maint.maintainer.results), 60)
    pump(app, 0.4)
    shot("6_manutencao.png")
    print("manutenção:", [(r.key, r.ok) for r in app.tab_maint.maintainer.results])

    # ---- limpeza ----------------------------------------------------------
    app.nb.select(app.tab_clean)
    app.tab_clean.panel.set_type("firebird")
    app.tab_clean.panel.set_params(dict(host="localhost", port="3050",
                                        database="/tmp/fbtest/destino30.fdb",
                                        user="SYSDBA", password="7030c04d", charset="WIN1252"))
    app.tab_clean.copy_var.set("/tmp/fbtest/gui_limpo.fdb")
    if os.path.exists("/tmp/fbtest/gui_limpo.fdb"):
        os.remove("/tmp/fbtest/gui_limpo.fdb")
    app.tab_clean.load_tables()
    ok_t = wait_for(app, lambda: len(app.tab_clean.tables) > 0, 90)
    print("tabelas para limpeza:", len(app.tab_clean.tables), ok_t)
    app.tab_clean.selected = {"ENDERECO", "PRODUTOALT"}
    app.tab_clean.filters = {"ENDERECO": "END_ID <= 50"}
    app.tab_clean._render()
    pump(app, 0.3)
    NOME["valor"] = "Limpar CIEC (manter END_ID<=50)"
    app.tab_clean.save_profile()
    app.tab_clean.selected = set()
    app.tab_clean.filters = {}
    app.tab_clean.copy_var.set("")
    app.tab_clean.prof_var.set("Limpar CIEC (manter END_ID<=50)")
    app.tab_clean.load_profile()
    pump(app, 0.3)
    print("perfil de limpeza:", sorted(app.tab_clean.selected), app.tab_clean.filters,
          app.tab_clean.copy_var.get())
    shot("10_perfis_limpeza.png")
    app.tab_clean.preview()
    wait_for(app, lambda: any(app.tab_clean.tree.item(i, "values")[3] for i in
                              app.tab_clean.tree.get_children()), 60)
    pump(app, 0.3)
    shot("7_limpeza.png")
    app.tab_clean.run_clean()
    done2 = wait_for(app, lambda: bool(app.tab_clean.cleaner and app.tab_clean.cleaner.report.finished), 180)
    pump(app, 0.5)
    rep = app.tab_clean.cleaner.report
    print("limpeza:", done2, rep.totals, rep.fatal)
    print("cópia:", rep.copy, os.path.exists(rep.copy))
    shot("8_limpeza_resultado.png")

    # ---- conversão de base antiga (opcional; precisa do gbak 2.5) ----------
    ok_conv = True
    if os.environ.get("DBMOVER_GBAK25") and os.path.exists("/tmp/conv/small25.fdb"):
        destino = "/tmp/conv/gui_conv_FB3.fdb"
        if os.path.exists(destino):
            os.remove(destino)
        app_mod.filedialog.asksaveasfilename = lambda **k: destino
        app.nb.select(0)
        app.src_panel.set_type("firebird")
        # no sandbox o motor embutido partilha /tmp/firebird com o servidor (permissões);
        # aqui liga-se ao servidor, que é o que um utilizador com Firebird instalado faria
        app.src_panel.set_params(dict(host="localhost", port="3050",
                                      database="/tmp/conv/small25.fdb",
                                      user="SYSDBA", password="7030c04d", charset="WIN1252"))
        pump(app, 0.3)
        app._oferecer_conversao(app.src_panel,
                                "unsupported on-disk structure for file x; found 11.3, "
                                "support 12.0 -820")
        ok_conv = wait_for(app, lambda: os.path.exists(destino) and
                           app.src_panel.vars["database"].get() == destino, 300)
        pump(app, 0.8)
        shot("11_conversao.png")
        print("conversão pela janela:", ok_conv, "→", app.src_panel.vars["database"].get(),
              "·", app.src_panel.status.get()[:60])
        app.load_tables()
        ok_tab = wait_for(app, lambda: any(t.name == "T" for t in app.tables), 60)
        print("tabelas na base convertida:", [t.name for t in app.tables][:5], ok_tab)
        ok_conv = ok_conv and ok_tab
        app.src_panel.set_type("firebird")
        app.src_panel.set_params(dict(host="localhost", port="3050",
                                      database="/tmp/fbtest/destino30.fdb",
                                      user="SYSDBA", password="7030c04d", charset="WIN1252"))

    app.destroy()
    return 0 if done and not r.fatal and done2 and not rep.fatal and ok_conv else 1


if __name__ == "__main__":
    sys.exit(main())
