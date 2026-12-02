# DBMover — registo de validação (1.1.1 a 1.4.0)

Registo do que foi **efetivamente executado** durante o desenvolvimento, com os números observados.
Onde algo não foi testado, está declarado como tal — nenhuma capacidade é dada como certa sem
evidência.

Ambiente dos testes: Ubuntu 24.04 arm64, Python 3.12, Firebird 3.0.11 (servidor local) e
Firebird 2.5.9 (x86_64 em emulação, porta 3051), SQLite 3.45.

---

## 1. Testes automáticos do motor — `tests/test_sqlite_sqlite.py`

Fonte SQLite com 50 clientes e 200 pedidos (chave estrangeira pedidos→clientes); destino com
0 ou 10 clientes conforme o cenário.

| # | Cenário | Resultado esperado | Observado | Estado |
|---|---|---|---|---|
| 1 | Destino vazio, `skip`, ordem por FK | 50 clientes + 200 pedidos, 0 falhas | 50 / 200, 0 falhas, verificação OK | ✅ |
| 2 | Destino com 10 clientes, `skip` | 40 inseridas, 10 ignoradas | 40 / 10, total 50 | ✅ |
| 3 | `update` | 10 atualizadas, 40 inseridas, dados antigos substituídos | 10 / 40, nome do id 3 = "Cliente 3" | ✅ |
| 4 | `insert` (duplicados geram erro) | 40 inseridas, 10 falhadas, estado "aviso" | 40 / 10, estado `warning` | ✅ |
| 5 | `replace` | registos antigos apagados e reinseridos | id 3 = "Cliente 3", 50 linhas | ✅ |
| 6 | Criar tabelas em falta + relatórios | 200 pedidos criados, 3 ficheiros de relatório | 200, json/txt/html gerados | ✅ |
| 7 | Cancelamento antes de começar | 0 linhas copiadas, estado cancelado | cancelada, 0 clientes | ✅ |

Saída: `RESULTADO: TODOS OS TESTES PASSARAM`.

## 2. Transferência real Firebird 2.5 → Firebird 3.0

Cenário equivalente ao trabalho de migração pedido: base `Copia (4).FDB` (Firebird 2.5.9,
434 clientes, 4 608 produtos) → `DBCIECF30.FDB` (Firebird 3.0.11), 8 tabelas incluindo as de apoio.

Opções usadas: `skip`, lote 500, triggers desativados, prefixo `PRD_=PRO_`,
renomeação `PRODUTOD: PRD_ID → PRO_CODIGO`.

| Tabela | Origem | Inseridas | Falhadas |
|---|---|---|---|
| CLIENTE | 434 | 434 | 0 |
| ENDERECO | 498 | 498 | 0 |
| GRUPO | 24 | 24 | 0 |
| SITRIBUTARIA | 10 | 10 | 0 |
| CLASSIFISCAL | 9 890 | 9 890 | 0 |
| PRODUTO | 4 608 | 4 608 | 0 |
| PRODUTOD | 4 610 | 4 610 | 0 |
| PRODUTOALT | 12 345 | 12 345 | 0 |
| **Total** | **32 419** | **32 404** (+15 já existentes ignoradas) | **0** |

Verificação final: *"sem discrepâncias"* — todas as tabelas com `processadas == origem`,
0 órfãos de chave estrangeira, sequências ajustadas. Duração 31 s.

Ensaios intermédios que validaram as opções (e que motivaram funcionalidades):

- Sem desativar triggers: 202 linhas de PRODUTO rejeitadas pela regra `BARRAS_COD_EXISTENTE`
  do trigger `BU_PRODUTO` → motivou a opção *desativar triggers*.
- Sem mapeamento `PRD_=PRO_`: PRODUTOD aparecia como "sem colunas em comum" → motivou as
  *regras de prefixo*.
- Sem renomear `PRD_ID`: todas as linhas de PRODUTOD falhavam por `PRO_CODIGO` nulo →
  motivou *renomear colunas* e *preencher colunas* (`@seq:GERADOR`).
- Faltando `SITRIBUTARIA`: violações de FK `FK_PRO_SITRIBUTARIA` → confirma que a ordem por
  dependências funciona e que as tabelas de apoio têm de ser selecionadas.

## 3. Firebird 3.0 → SQLite (sentido inverso, tipos diferentes)

Tabelas CLIENTE (153 colunas) e PRODUTO (201 colunas, com BLOBs), com criação automática das
tabelas no destino: 5 043 linhas inseridas, 0 falhas, verificação OK.

## 4. Interface gráfica

`tests/gui_smoke.py` sob Xvfb (1400×900): carregou 475 tabelas da base Firebird 3.0, transferiu
CLIENTE, ENDERECO, GRUPO e SITRIBUTARIA para um SQLite novo, escreveu os três relatórios e
mostrou o resumo; na aba de manutenção executou `integrity_check` no SQLite; na aba de limpeza
limpou uma cópia da base Firebird 3.0 (ENDERECO com `END_ID <= 50`, PRODUTOALT inteira) com
12 796 linhas apagadas e 50 mantidas, confirmando o original intacto. Capturas em
`docs/capturas/` (1 a 8). O executável empacotado (captura 5) abre e mantém-se estável.

## 5. Executável e linha de comandos

- `dist/DBMover/DBMover` (PyInstaller, onedir, sem consola) — abre a janela.
- `dist/DBMover-CLI/dbmover-cli --list-dialects` — lista os 6 dialetos e o estado dos drivers.
- `dist/DBMover-CLI/dbmover-cli --src-type firebird … --dst-type sqlite … --tables CLIENTE,SITRIBUTARIA
  --create-missing-tables --report …` — 444 linhas, 0 falhas, relatórios json/txt/html escritos.
- `--list-ops` (SQLite e Firebird) — lista as operações com as recomendadas marcadas.
- `--maintain --ops sweep,stats` no Firebird 3.0.11 — ambas concluídas (0,2 s e 0,1 s).
- `--clean --clean-tables endereco --keep "ENDERECO=END_ID <= 5"` no SQLite — 495 apagadas,
  5 mantidas, cópia com 5 linhas, original com 500, relatórios escritos.

## 6. Manutenção de SGBD — `dbmover/maintenance.py`

Executado no Firebird 3.0.11 (servidor local) sobre a base migrada e numa base criada de raiz:

| Operação | Ferramenta / SQL | Observado | Estado |
|---|---|---|---|
| sweep | `gfix -sweep` | concluído, 0,2 s | ✅ |
| validar estrutura | `gfix -v -full` | sem erros reportados | ✅ |
| estatísticas | `gstat` (ou `MON$DATABASE` quando não existe) | cabeçalho com ODS 13 / 12 | ✅ |
| backup | `gbak -b -g` | `.fbk` de 44 MB criado | ✅ |
| restauro | `gbak -c` (base criada pelo servidor) | base nova com ODS 12, dados iguais | ✅ |
| atualização de versão | backup + restauro FB3 → base nova | base nova na versão do motor | ✅ |
| atualização a partir de FB2.5 | idem, com o `gbak` do motor novo | erro -820 com dica: usar o `gbak` 2.5 | ✅ (mensagem) |
| só leitura / leitura-escrita | `gfix -mode` | mensagem de permissão com dica quando a pasta não é do `firebird` | ✅ |

SQLite: `integrity_check`, `foreign_key_check`, `VACUUM`, `ANALYZE` e `REINDEX` executados em
`tests/test_clean_maintenance.py` (12 verificações, todas OK).
Nota: o `gstat` não está instalado neste ambiente; o programa recorre às tabelas de monitorização
`MON$` e isso foi o caminho efetivamente testado.

## 7. Limpeza com preservação — `dbmover/cleaner.py`

| Cenário | Resultado | Estado |
|---|---|---|
| SQLite: apagar tudo numa tabela | 0 linhas na cópia | ✅ |
| SQLite: manter com `id IN (...)` | mantidas exatamente as indicadas | ✅ |
| SQLite: filtro com NULL | linhas com NULL não são mantidas por engano | ✅ |
| SQLite: original intacto | contagem igual à de antes | ✅ |
| Firebird: cópia de ficheiro local | cópia criada com permissão de escrita | ✅ |
| Firebird: filtro e ordem filhos→pais | filhos antes dos pais, sem erros de FK | ✅ |
| Relatório | `.json`, `.txt` e `.html` com antes/apagadas/mantidas | ✅ |
| MySQL / SQL Server | operação recusada com mensagem clara (sem cópia automática) | ✅ (recusa) |

## 8. Instalador autónomo Windows (`DBMover_Setup_<versão>_offline.exe`)

Compilado em Linux com **NSIS 3.09** por `scripts/criar_instalador_offline.sh`; leva
Python 3.13 (WinPython dot), Tkinter, os wheels Windows de `fdb`, `psycopg2-binary`,
`pymysql`, `pyodbc` e `tkinterdnd2` (arrastar ficheiros), e o cliente Firebird 3.0.11 (`fbclient.dll`, `gbak`, `gfix`,
`gstat`, `isql`, plugins com `engine12.dll` e `intl`).

| Verificação | Como | Observado | Estado |
|---|---|---|---|
| Compilação | `makensis` | 4 230 ficheiros, 95 MB, exe de 22,9 MB | ✅ |
| Conteúdo | `7z l` no exe | `python/python.exe`, `fbclient/fbclient.dll`, `app/main.py`, `Uninstall.exe` presentes | ✅ |
| Runtime Windows | Python 3.13.18 sob Wine (x86_64 emulado) | arranca | ✅ |
| Tkinter | `import tkinter` + `Tk()` sob Wine/Xvfb | janela criada, ecrã 1400×900 | ✅ |
| Drivers | `import fdb, psycopg2, pymysql, pyodbc, sqlite3` | todos importam | ✅ |
| `fbclient.dll` | `fdb.connect` com a pasta incluída no PATH | biblioteca carregada e pedido de ligação enviado ao servidor FB3 | ✅ (carga) |
| Script reproduzível | `bash scripts/criar_instalador_offline.sh 1.1.1` (e 1.2.0) | mesmos exes (22,9 MB e 23,2 MB) | ✅ |

Limitação do ambiente de teste (Wine sobre qemu): a ligação Firebird termina com
`-901 Wrong file for memory mapping` (memória partilhada do Firebird não funciona em
Wine) e a GUI do Python pode falhar com `init_sys_streams`/`Invalid handle`; são
limitações do Wine, não do pacote. O próprio `Setup.exe` não foi executado: o stub
do NSIS é 32 bits e o `wine64` deste ambiente não corre executáveis WoW64.

## 8.1 Versão 1.2.0 — arrastar ficheiros, perfis e repetição de tarefas

O que mudou: arrastar o ficheiro da base para os painéis Origem/Destino (TkDND via
`tkinterdnd2`), perfis guardados em `~/.dbmover/perfis.json` (ligação, transferência com
colunas a preencher, limpeza com filtros, manutenção) e as opções `--profile`,
`--clean-profile` e `--list-profiles` na linha de comandos.

### Perfis — `tests/test_profiles.py` (25 verificações)

| Cenário | Resultado | Estado |
|---|---|---|
| Senha guardada ofuscada (`enc:`) | `7030c04d` não aparece no ficheiro; é recuperada | ✅ |
| Ficheiro em disco sem senhas em claro | nem `masterkey` nem `7030c04d` no JSON | ✅ |
| Quatro tipos de perfil separados | `names("ligacao")` não devolve limpeza/manutenção | ✅ |
| Perfil de transferência | tabelas, conflito, prefixos, renomeações e `fill_columns` lidos de volta | ✅ |
| Perfil de limpeza | tabelas, filtros e caminho da cópia lidos de volta | ✅ |
| Perfil de manutenção | backup e restauro lidos de volta | ✅ |
| Apagar perfil | removido do ficheiro; segunda tentativa devolve `False` | ✅ |
| Bancos recentes | sem duplicados e persistentes entre execuções | ✅ |
| Ficheiro corrompido | não rebenta, guarda `perfis.json.corrompido`, começa vazio | ✅ |
| Nome vazio | recusado com `ValueError` | ✅ |
| `limpar()` | apaga perfis e recentes | ✅ |

### Linha de comandos — `tests/test_cli_profiles.py` (8 verificações)

| Cenário | Resultado | Estado |
|---|---|---|
| `--list-profiles` | lista os quatro tipos e o caminho do ficheiro | ✅ |
| `--profile` (SQLite→SQLite) | 50 clientes transferidos, saída 0 | ✅ |
| Coluna só do destino | preenchida com o valor do perfil (`origem_fill = importado`); colunas comuns copiadas | ✅ |
| Perfil inexistente | mensagem clara e código 2 | ✅ |
| `--clean-profile` | cópia com 10 linhas mantidas, original com 50 | ✅ |

### Interface gráfica — `tests/gui_smoke.py` (corrido em Xvfb, saída 0)

| Cenário | Resultado | Estado |
|---|---|---|
| Arrastar `.db` (SQLite) | painel passa a SQLite e preenche o banco | ✅ (chamada direta à função de receção) |
| Guardar/carregar perfil de ligação | banco e senha recuperados ("senha ok") | ✅ |
| Guardar/carregar perfil de transferência | 4 tabelas, `fill_columns` e conflito `update` repostos | ✅ |
| Guardar/carregar perfil de limpeza | `ENDERECO`, `PRODUTOALT`, filtro `END_ID <= 50` e caminho da cópia repostos | ✅ |
| Capturas 9 e 10 | `9_perfis_ligacao.png`, `10_perfis_limpeza.png` | ✅ |
| Transferência e limpeza continuam a funcionar | 1 032 linhas (4 tabelas); limpeza 12 796 apagadas / 50 mantidas | ✅ |

### TkDND e executável compilado

| Verificação | Como | Observado | Estado |
|---|---|---|---|
| TkDND no ambiente de desenvolvimento | `TkinterDnD._require(root)` | `dnd_ativo = True` | ✅ |
| PyInstaller com `tkinterdnd2` | `pyinstaller build/dbmover.spec` | `_internal/tkinterdnd2/tkdnd/linux-arm64/libtkdnd2.10.3.so` presente | ✅ |
| Executável compilado | arranque em Xvfb + captura | janela abre, zonas mostram "Arraste o ficheiro…" (TkDND ativo) | ✅ |
| Wheel Windows no instalador offline | `7z l` no exe | 123 entradas `tkinterdnd2` | ✅ |
| `import tkinterdnd2` com o Python do payload | Python 3.13.18 sob Wine | `DND-OK 3.13.18` | ✅ |
| Instalador 1.2.0 | `bash scripts/criar_instalador_offline.sh 1.2.0` | 23,2 MB | ✅ |

### Não testado nesta versão

| Item | Motivo |
|---|---|
| Arrastar com o rato a partir do Explorador/gestor de ficheiros | Não é simulável em Xvfb; foi testada a função de receção (`on_file_dropped`) e a ativação do TkDND |
| Instalação do `DBMover_Setup_1.2.0_offline.exe` num Windows real | Mesma limitação WoW64 descrita acima |
| Abertura do `perfis.json` por outra conta da máquina | A chave de ofuscação depende de utilizador + máquina; as senhas seriam lidas como texto inválido |

## 8.2 Versão 1.3.0 — motor 2.5 incluído e conversão automática

O DBMover passa a trazer os dois motores: o Firebird 3.0 (cliente + motor embutido) e o
`gbak` do Firebird 2.5 (com o motor embutido `fbembed.dll` renomeado para `fbclient.dll`).
Bases antigas são detetadas pelo ODS do cabeçalho e convertidas numa base nova, sem
instalar nada no PC.

| Cenário | Resultado | Estado |
|---|---|---|
| Leitura do ODS | base 2.5 → `(11, 3)`; base 3.0 → `(12, 3)`; texto "Firebird 2.1 / 2.5 (ODS 11.3)" | ✅ |
| Ficheiro que não é base | não é confundido (`None`), não pede conversão | ✅ |
| Conversão 2.5 → 3.0 (CLI) | base de 106 MB convertida; abre como Firebird 3.0.11 | ✅ |
| Conversão 2.5 → 3.0 (teste automático) | `tests/test_fbupgrade.py`: 8 verificações OK, ODS 12, 2 linhas preservadas, original intacto | ✅ |
| Senha do motor 2.5 | tenta a senha indicada e, se recusada, SYSDBA/masterkey (padrão embutido) | ✅ |
| Conversão pela janela | diálogo → base nova → campo Banco atualizado → ligação testada → tabelas listadas | ✅ (captura 11) |
| `gbak` 2.5 do instalador sob Wine | backup de uma base 2.5 criado (2 KB) com `fbembed.dll`→`fbclient.dll` | ✅ |
| Restauro com o `gbak` 3.0 embutido sob Wine | falha `-901` (memória partilhada não funciona em Wine); restauro validado no Linux | ⚠️ limitação Wine |

Notas de ambiente: neste sandbox o motor embutido e o servidor partilham `/tmp/firebird`
(ficheiros do utilizador `firebird`), pelo que os testes usam um wrapper que corre o `gbak`
com `sudo` e repõe as permissões; no Windows cada utilizador tem a sua pasta temporária e
o problema não existe. No teste da janela a ligação após a conversão é feita por
`localhost` pelo mesmo motivo.

## 9. Não testado (declarado)

| Item | Motivo |
|---|---|
| PostgreSQL, MySQL/MariaDB, SQL Server | Sem servidores disponíveis no ambiente de desenvolvimento. O código dos dialetos (metadados via catálogo, `information_schema`, `sys.*`; DDL; `ON CONFLICT`/IDENTITY) **não foi executado ao vivo**. |
| ODBC genérico (Oracle/Access) | Idem; depende do driver do fornecedor. |
| Manutenção em PostgreSQL/MySQL/SQL Server | Os comandos (`VACUUM`, `CHECK TABLE`, `DBCC CHECKDB`…) foram escritos e revistos, mas não executados contra servidores. |
| Cópia de limpeza PostgreSQL (`CREATE DATABASE … TEMPLATE`) | Não executada ao vivo. |
| Scripts `.bat` (instalação e criação do `.exe`) | Ambiente de desenvolvimento é Linux; os scripts foram escritos e revistos mas **não executados em Windows**. |
| Build do `.exe` Windows | PyInstaller não gera binários Windows a partir de Linux; incluído `build/dbmover.spec` e o workflow GitHub Actions para o gerar num runner Windows. |
| macOS | Não testado. |
| Workflow `build-instaladores.yml` | O YAML foi validado (parsing) e os passos revistos, mas **não foi executado num runner GitHub** neste ambiente. |
| `scripts/DBMover.iss` (Inno Setup) | Escrito e revisto; **não compilado** aqui (o ISCC só existe em Windows). |
| `scripts/instalar_rapido.ps1` / `.sh` | O `.sh` passou `bash -n`; o `.ps1` não foi executado (sem PowerShell). |
| Execução do `DBMover_Setup_1.1.1_offline.exe` / `..._1.2.0_offline.exe` | Não foi corrido num Windows real (nem no Wine, por limitação WoW64); a instalação foi validada pelo conteúdo extraído. |
| Instalação do `DBMover_Setup_1.3.0_offline.exe` num Windows real | Mesma limitação; a pasta `fb25` foi verificada dentro do `.exe` com `7z l`. |
| Restauro 2.5→3.0 feito pelo próprio `.exe` sob Wine | O `gbak` 3.0 embutido falha sob Wine (`-901`); o fluxo completo (2.5 → 3.0 com dados) foi validado no Linux com os mesmos comandos. |
| Ligações Firebird/PostgreSQL/MySQL/SQL Server a partir do Windows | Não testadas em Windows; só a carga da `fbclient.dll` foi confirmada. |

## 10. Limitações conhecidas

- Copia dados, não estrutura (sem índices, FKs, triggers ou procedures no destino).
- Colunas da origem inexistentes no destino não são transferidas (listadas no relatório).
- FKs para tabelas não selecionadas fazem falhar as linhas dependentes.
- Tipos exóticos (arrays, geometria, JSON nativo) podem exigir ajuste manual.
- A chave usada para detetar duplicados é a PK do destino; sem PK, a estratégia degrada para inserção.
- A limpeza só cria cópia automática em Firebird, PostgreSQL e SQLite; MySQL e SQL Server recusam.
- O filtro de preservação é SQL escrito pelo utilizador: um filtro errado mantém ou apaga mais
  do que o esperado — a pré-visualização e a contagem final servem para o detetar.

## 8.3 Versão 1.3.1 — correções da ligação local (ICU e servidor)

| Cenário | Resultado | Estado |
|---|---|---|
| Base 3.0 aberta com o instalador 1.3.0 | erro `-901 Cannot find acceptable ICU library` (faltavam icu*.dll na pasta fbclient) | ❌ → corrigido |
| Pasta fbclient do instalador 1.3.1 | `icudt52.dll`, `icuin52.dll`, `icuuc52.dll`, `icudt52l.dat`, `msvcp100.dll`, `msvcr100.dll` | ✅ |
| `Servidor = Teste` + `.fdb` existente neste PC | `dsn()` passa a ser o caminho local; o servidor é ignorado e indicado no estado | ✅ (5 verificações) |
| `Servidor = Teste` + ficheiro ausente | mantém a tentativa pelo servidor (o erro -902 continua a explicar) | ✅ |
| Servidor remoto com caminho remoto | mantém `servidor/porta:caminho` | ✅ |
| Instalação real em Windows | não executada neste ambiente | ⚠️ declarado |

O erro -901 é impossível de reproduzir no Linux (o motor 3.0 Windows não corre aqui); a
correção foi verificada pelo conteúdo do instalador (`7z l`) e pela lista de DLLs do zip oficial
do Firebird 3.0.11, que inclui exatamente as ICU copiadas.

## 8.4 Versão 1.3.2 — charsets (-924 "CHARACTER SET WIN1252 is not defined")

Causa: o instalador copiava `intl/fbintl.dll` mas **não** o `intl/fbintl.conf`, onde estão
declarados os charsets (49 entradas, incluindo WIN1252). Sem esse ficheiro só ficam
disponíveis os charsets embutidos (UTF8, NONE, ASCII, OCTETS).

| Cenário | Resultado | Estado |
|---|---|---|
| `fbclient/intl/fbintl.conf` no instalador | 7,5 KB, copiado do zip oficial 3.0.11 | ✅ |
| `fb25/intl/fbintl.conf` (motor 2.5) | idem, para o gbak 2.5 | ✅ |
| Ligação pede WIN1252 e o motor responde -924 | tenta UTF8 e depois NONE; regista `charset_usado` | ✅ (teste com driver falso) |
| Outro erro (ex.: -901 ICU) | não repete tentativas, mostra a mensagem original | ✅ |
| `tests/test_fb_local.py` | 8 verificações OK | ✅ |
| Ligação real com WIN1252 usando o instalador | não testada em Windows real | ⚠️ declarado |

A hipótese (falta do `fbintl.conf`) é sustentada pelo conteúdo do `fbintl.conf` do zip oficial
(`intl_module = fbintl` + definição de cada charset) e pela mensagem exata do Firebird; o
fallback UTF8/NONE garante que, mesmo numa instalação antiga, a ligação não fica bloqueada.

## 8.5 Versão 1.4.0 — GitHub e atualização pelo próprio programa

Repositório: `github.com/WolfMan9601/DBMover` (público, para que a consulta de Releases funcione
sem credenciais em qualquer computador).

| Cenário | Resultado | Estado |
|---|---|---|
| `versao_tupla` / `comparar` / `ha_novidade` | 1.3.10 > 1.3.9; 1.4 == 1.4.0; igual → falso | ✅ |
| Escolha do ficheiro | prefere `*_Setup_*_offline.exe`; sem `.exe` devolve `None` | ✅ |
| `consultar()` | lê tag, notas, página e assets (GitHub simulado) | ✅ |
| `baixar()` | grava, reporta progresso e recusa ficheiros que não são `MZ` | ✅ |
| `aplicar()` fora do Windows | recusa com mensagem clara | ✅ |
| `repo()` | respeita `DBMOVER_REPO` | ✅ |
| `dbmover-cli --check-update` | mostra instalada/publicada e devolve 0 | ✅ |
| Janela | menu Ajuda → Procurar atualizações…; verificação automática 3 s após abrir | ✅ (teste da janela) |
| Consulta real à API do GitHub | `gh api repos/WolfMan9601/DBMover/releases/latest` devolve a Release v1.4.0 | ✅ |
| Instalação silenciosa (`/S`) num Windows real | não executada neste ambiente | ⚠️ declarado |
| Descarregar o instalador real da Release | 28 503 977 bytes, sha256 igual ao publicado | ✅ |
| Ação `Instaladores` (execução 46980343240) | `versao`, `windows`, `windows-offline`, `linux` e `macos` com sucesso | ✅ |

`tests/test_updater.py`: 16 verificações OK.

Notas: a primeira execução da Ação falhou só no macOS porque o `pyodbc` precisa do
`unixodbc`; o workflow passou a fazer `brew install unixodbc` antes do `pip install`.
O job `release` só corre quando é enviada uma etiqueta `v*` (numa execução manual é
saltado de propósito), por isso os ficheiros da Release v1.4.0 não foram substituídos.
