# DBMover — notas de estado (v1.2.0 entregue)

## Pedido do utilizador (2026-12-01, ~20:45 UTC)
- Arrastar/copiar o ficheiro da base para dentro da aplicação (em vez de escrever caminhos).
- Guardar configurações/perfis: ligação (servidor, utilizador, senha), limpeza (tabelas/filtros)
  e transferência (com os campos adicionais a preencher no destino).

## Feito nesta ronda
- dbmover/profiles.py — ProfileStore (~/.dbmover/perfis.json): tipos ligacao/transferencia/
  manutencao/limpeza, senhas ofuscadas (base64+XOR, chave máquina), recentes, pasta de bancos,
  copiar_banco().
- dbmover/dnd.py — DropZone com tkinterdnd2 (opcional; TkinterDnD._require(root)).
- app.py — ConnectionPanel: combobox de perfil + Guardar/Apagar; DropZone (arrastar ficheiro);
  on_file_dropped (.fdb/.gdb→firebird, .sqlite→sqlite, .db→sqlite se assinatura SQLite);
  _browse_database; _browse corrigido (fbclient abre diálogo de DLL).
  App: self.store, dnd_ativar, pending_tables, refresh_all_profiles; barra de perfil de
  transferência na aba 3; save/load/delete_transfer_profile; pending_tables em _handle("tables").
- tabs.py — MaintenanceTab: barra "Perfil de manutenção" (banco+backup/restauro);
  CleanTab: barra "Perfil de limpeza" (banco+tabelas+filtros+cópia), pending em set_tables.

## Concluído (1.2.0)
- tkinterdnd2 0.7.0 no venv; spec recolhe os dados do TkDND; exigido em requirements e nos
  scripts (instalar_windows.bat, instalar_linux.sh, criar_exe.bat, workflow, instalador offline).
- CLI: --profile NOME, --clean-profile NOME, --list-profiles (mapeia origem/destino/tabelas).
- Testes: test_profiles (25), test_cli_profiles (8), gui_smoke ampliado (perfis + drop, saída 0).
- Capturas 9 e 10; README/VALIDACAO/LEIA-ME/guia atualizados; PDF 20 págs.
- Executável congelado testado em Xvfb (TkDND ativo) e import tkinterdnd2 no payload Win OK.
- Entregáveis em /home/ubuntu/work/output/dbmover/: DBMover_Setup_1.2.0_offline.exe (23,2 MB,
  sha256 5e8dea69...), DBMover_v1.2.0.zip (19,2 MB, sha256 ceebedc1...), Guia_DBMover_v1.2.0.pdf.

## Falta / limitações
- Arrastar com o rato não é simulável (testada a função de receção e o TkDND).
- Instalador não executado em Windows real (limitação WoW64 do Wine).

## Ambiente
- venv /home/ubuntu/venv; tkinterdnd2 a instalar (pip install tkinterdnd2).
- FB3 localhost:3050 SYSDBA/7030c04d; FB2.5 chroot porta 3051; bases /tmp/fbtest.
- Wine amd64 no chroot /home/ubuntu/fb25/amd64 (/usr/lib/wine/wine64), WINEPREFIX=/root/wp;
  NSIS exe não corre (stub 32-bit); payload Python 3.13 testado OK.
- Instalador offline v1.1.1 em /home/ubuntu/work/output/dbmover/ (sha256 26f0616e...);
  scripts/criar_instalador_offline.sh + scripts/dbmover_offline.nsi.

## v1.3.0 — motores 2.5 + 3.0 e conversão automática (em curso)
Pedido: "tem como fazer o app rodar o db e a versão nele mesmo?" (o utilizador não quer instalar Firebird).
- dbmover/fbupgrade.py: ods_versao (cabeçalho offset 18-19 com bit 0x8000, minor em 20-21),
  versao_texto, precisa_converter (ODS<=11), encontrar_gbak25 (env DBMOVER_GBAK25, pasta fb25
  junto ao programa, C:\Program Files\Firebird\Firebird_2_5\bin, /usr/lib/firebird/2.5/bin),
  encontrar_gbak_atual (env DBMOVER_GBAK, fbclient/gbak), converter() com fallback de senha
  para SYSDBA/masterkey, parâmetro servidor="" (restauro via servidor) e nome_convertido().
- app.py: _dica_erro (-902/-820/-901), _oferecer_conversao (diálogo + thread + conv_ok/conv_fail,
  testa a base nova automaticamente), versão mostrada ao largar o .fdb.
- cli.py: --converter, --saida, --guardar-backup (usa DBMOVER_FB_SERVER se definido).
- Instalador: payload/fb25 = gbak.exe + fbclient.dll (fbembed.dll renomeado) + firebird.msg +
  intl/fbintl.dll + icu/msvc/ib_util. Zips em ~/.cache/dbmover_offline/fb25.zip e fb25embed.zip.
  criar_instalador_offline.sh e workflow windows atualizados.
- Testes: tests/test_fbupgrade.py (8 ok, com wrapper), gui_smoke ganhou bloco de conversão
  (opcional, env DBMOVER_GBAK25; liga por localhost por causa das permissões do sandbox).
  Wrappers de teste: /tmp/gbak25 (chroot FB2.5), /tmp/gbak3 (sudo gbak + chmod).
  Sandbox: o motor embutido e o servidor partilham /tmp/firebird (ficheiros 660 do firebird) —
  limpar com: sudo rm -f /tmp/firebird/fb_init /tmp/firebird/fb12_trace* ; sudo chmod 777 /tmp/firebird.
- Evidência Windows: gbak 2.5 (fbembed→fbclient.dll) fez backup sob Wine (/tmp/conv/fb25win);
  o gbak 3 embutido sob Wine falha com -901 (limitação Wine), restauro validado no Linux.
- Captura nova: docs/capturas/11_conversao.png.
- Falta: secção VALIDACAO 1.3.0, guia+PDF, LEIA-ME, rebuild exe/instalador/zip, entrega.

## v1.3.1 — correção ICU (-901) e servidor em ficheiros locais
- O instalador 1.3.0 não copiava as ICU do Firebird 3: base 3.0 dava -901 "Cannot find
  acceptable ICU library". Agora copia icu*.dll, icudt52l.dat e msvc*100.dll (script e workflow).
- firebird.py: se o .fdb existe neste PC, o "Servidor" é ignorado (evita -902 com "Teste")
  e o estado mostra "servidor ignorado (ficheiro local)". Teste tests/test_fb_local.py (5 ok).
- app.py: dica específica para falta de ICU.

## v1.4.0 — GitHub + atualização automática
- dbmover/updater.py: consultar() (API releases/latest, User-Agent), comparar versões,
  escolher_instalador (prefere *_offline.exe), baixar() com progresso e verificação MZ,
  aplicar() com /S. Repo configurável (DBMOVER_REPO / ~/.dbmover/updater.json), padrão
  WolfMan9601/DBMover.
- app.py: menu Ajuda → Procurar atualizações…, verificação automática 3 s após abrir,
  diálogo com notas, progresso na barra, instalação silenciosa e fecho.
- cli.py: --check-update, --update, --repo.
- tests/test_updater.py: 16 verificações (GitHub simulado, sem rede).
- Repositório criado com gh (conta WolfMan9601) e Release v1.4.0 com o instalador offline.
