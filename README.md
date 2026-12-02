# DBMover

**Copie dados entre bancos SQL** — escolha a origem, veja as tabelas, escolha o destino e transfira.
Foi feito para o caso real de levar clientes, produtos e tabelas de apoio de uma base antiga para
uma base nova, sem mexer na estrutura do destino.

Além da transferência, o DBMover **age como administrador de SGBD** (validação, sweep,
estatísticas, backup, restauro e atualização de estrutura) e **limpa uma cópia do banco**,
mantendo apenas os registos que indicar — a base original nunca é tocada.

![Ecrã de ligações](docs/capturas/1_conexoes.png)

SGBDs suportados: **Firebird** (2.5, 3, 4, 5 — servidor ou ficheiro local), **PostgreSQL**,
**MySQL/MariaDB**, **SQL Server**, **SQLite** e qualquer banco com **driver ODBC**
(Oracle, Access, Informix, …).

---

## 1. O que o programa faz

- Liga a dois bancos **ao mesmo tempo** (origem e destino) e lista as tabelas da origem com a
  contagem de linhas.
- Copia **apenas dados**: não recria índices, triggers nem procedimentos do destino.
- Casa as colunas **pelo nome** (sem diferenciar maiúsculas/minúsculas), ignorando colunas
  calculadas; avisa quando há colunas da origem que não existem no destino.
- Trata registos que já existem, à sua escolha: **ignorar**, **atualizar**, **substituir** ou
  **inserir tudo**.
- Copia em lotes, com barra de progresso, registo em tempo real e botão **Cancelar**
  (o lote em curso é desfeito, o que já foi confirmado fica).
- No fim **verifica** contagens e órfãos de chave estrangeira e gera **relatório**
  (HTML, TXT e JSON).
- Opções de migração: **desativar triggers** (Firebird) durante a cópia, **criar tabelas em
  falta**, **ajustar geradores/auto-incremento**, **mapear nomes de colunas** e **preencher
  colunas obrigatórias** sem origem.
- **Manutenção (SGBD)**: validação, sweep, estatísticas, backup `.fbk`, restauro e atualização
  de versão (ODS) no Firebird; `VACUUM`, `ANALYZE`, `integrity_check` no SQLite; `VACUUM`,
  `ANALYZE`, `REINDEX` no PostgreSQL; `CHECK/ANALYZE/OPTIMIZE/REPAIR` no MySQL; `DBCC` no SQL
  Server. As operações recomendadas para cada versão estão marcadas com ★.
- **Limpeza com preservação**: escolhe as tabelas, escreve um filtro SQL com as linhas a
  **manter** (ex.: `CLI_CODIGO IN (1,2)`), pré-visualiza, e o programa cria uma **cópia** do banco,
  limpa só a cópia e gera relatório. A base de origem fica intacta.
- **Arrastar e largar**: leve o ficheiro da base do Explorador para dentro do painel Origem ou
  Destino — o tipo de SGBD é detetado e o campo preenchido.
- **Duas versões do Firebird incluídas**: bases 2.5 são detetadas pela versão (ODS) e
  convertidas para 3.0 numa base nova, com um clique — sem instalar o Firebird no PC.
- **Perfis guardados**: ligação (com senha), transferência (com as colunas a preencher no
  destino), limpeza (com os filtros de preservação) e manutenção, para repetir a mesma tarefa
  com dois cliques.
- Tem **linha de comandos** equivalente, para automatizar.

![Lista de tabelas](docs/capturas/2_tabelas.png)

---

## 2. Instalação

### 2.1 Windows (recomendado)

1. Instale o **Python 3.10 ou superior** em <https://www.python.org/downloads/windows/>
   (marque *"Add python.exe to PATH"*).
2. Descompacte a pasta `DBMover` em qualquer lugar (ex.: `C:\DBMover`).
3. Execute **`scripts\instalar_windows.bat`** (duplo clique). Ele cria um ambiente virtual em
   `%USERPROFILE%\.dbmover\venv`, instala as dependências, copia a biblioteca `fbclient.dll` para
   a pasta do programa (se encontrar uma instalação do Firebird) e cria um atalho **DBMover** no
   Menu Iniciar.
4. Abra pelo atalho ou por **`scripts\executar.bat`**.

Para gerar um **`DBMover.exe`** autónomo (sem precisar de Python no computador de destino),
execute uma vez **`scripts\criar_exe.bat`**: o executável fica em `dist\DBMover\DBMover.exe`.
A pasta `dist\DBMover` inteira é o programa — pode copiá-la para outro PC e criar um atalho.

> Se o Windows Defender/SmartScreen avisar, é normal em executáveis sem assinatura digital:
> escolha *"Mais informações → Executar mesmo assim"*.

### 2.2 Linux / macOS

```bash
cd DBMover
bash scripts/instalar_linux.sh     # cria .venv e o comando 'dbmover'
dbmover                            # ou: .venv/bin/python main.py
```

No macOS, o Tkinter vem com o Python de python.org; no Debian/Ubuntu instale `python3-tk`.
Para o Firebird é preciso a biblioteca cliente (`libfbclient.so.2` — pacote `libfbclient2`).

### 2.3 Dependências por SGBD

| SGBD | Pacote Python | Biblioteca do sistema |
|---|---|---|
| Firebird | `fdb` | `fbclient.dll` / `libfbclient.so.2` (vem com o Firebird) |
| PostgreSQL | `psycopg2-binary` | — |
| MySQL / MariaDB | `pymysql` | — |
| SQL Server | `pyodbc` | *Microsoft ODBC Driver 17/18 for SQL Server* |
| SQLite | (nativo do Python) | — |
| ODBC genérico | `pyodbc` | driver ODBC do SGBD (ex.: Oracle Instant Client) |

O instalador já traz Firebird e SQLite. Os restantes podem ser acrescentados depois:
`pip install psycopg2-binary pymysql pyodbc` dentro da pasta do programa
(`.venv\Scripts\pip` no Windows). O menu **Ajuda → SGBDs suportados** mostra o que está ativo.

### 2.4 Instalação rápida noutros computadores (GitHub Actions)

O ficheiro **`.github/workflows/build-instaladores.yml`** compila o programa em três sistemas e
publica instaladores prontos a usar — sem Python no computador de destino.

| Sistema | Ficheiro produzido | Como se instala |
|---|---|---|
| Windows | `DBMover_Setup_<versão>.exe` | duplo clique, *Seguinte → Seguinte*; atalhos no Menu Iniciar e (opcional) no Ambiente de Trabalho |
| Windows | `DBMover_Setup_<versão>_offline.exe` | **igual, mas com tudo incluído**: Python 3.13, Tkinter, drivers e cliente Firebird — funciona sem internet |
| Windows | `DBMover_<versão>_portatil_windows.zip` | descompactar e executar `DBMover\DBMover.exe` |
| Linux x86_64 | `DBMover_<versão>_linux_x86_64.tar.gz` | `tar -xzf …` e executar `DBMover/DBMover` |
| macOS | `DBMover_<versão>_macos.zip` | descompactar e executar `DBMover/DBMover` |

Como usar:

1. Publique esta pasta num repositório GitHub (pode ser privado).
2. Abra **Actions → Instaladores → Run workflow**. Ao fim de ~5 minutos há três artefactos
   (`DBMover-windows`, `DBMover-linux`, `DBMover-macos`) para descarregar.
3. Para criar uma versão oficial, faça push de uma tag: `git tag v1.2.0 && git push origin v1.2.0`.
   A *Release* aparece com todos os ficheiros anexados.

O instalador Windows é gerado pelo **Inno Setup** a partir de `scripts/DBMover.iss`; o número de
versão vem de `dbmover/__init__.py`, por isso basta alterá-lo num sítio.

**Instalador autónomo (offline).** O `DBMover_Setup_<versão>_offline.exe` é a opção para "clicar
duas vezes e ter tudo": leva dentro o **Python 3.13 com Tkinter** (WinPython), os drivers
`fdb`, `psycopg2`, `pymysql` e `pyodbc`, e o **cliente Firebird** completo (`fbclient.dll`,
`gbak`, `gfix`, `gstat`, `isql`, plugins e `intl`). No computador de destino não é preciso
Python, `pip`, internet nem instalar o Firebird — mesmo para abrir ficheiros `.fdb` localmente
(o motor embutido `engine12.dll` vai incluído). O instalador pesa cerca de 23 MB, instala em
`C:\Program Files\DBMover` e cria os atalhos. É compilado com **NSIS** por
`scripts/criar_instalador_offline.sh` (corre em Linux ou no job `windows-offline` da Ação).

Para quem não quer passar pelo GitHub, há dois scripts que descarregam a última versão publicada
e instalam sozinhos (troque `SEU_USUARIO/DBMover` pelo seu repositório):

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy Bypass `
  -File scripts\instalar_rapido.ps1 -Repo SEU_USUARIO/DBMover
```

```bash
# Linux / macOS
REPO=SEU_USUARIO/DBMover bash scripts/instalar_rapido.sh
```

O script Windows instala o `Setup.exe` em silêncio (`/VERYSILENT`) ou, se a Release não tiver
instalador, extrai o pacote portátil para `%LOCALAPPDATA%\Programs\DBMover` e cria um atalho. O
script Linux/macOS instala em `~/.local/share/DBMover`, cria o comando `dbmover` em `~/.local/bin`
e um atalho no menu de aplicações.

---

### 2.5 Atualizações pelo próprio programa

O DBMover verifica sozinho, ao abrir, se há uma versão nova no repositório
[WolfMan9601/DBMover](https://github.com/WolfMan9601/DBMover). Se houver, mostra as novidades e
pergunta se quer instalar; a descarga, a substituição e o fecho do programa são automáticos
(instalador NSIS em modo silencioso). Também se pode pedir a verificação em
**Ajuda → Procurar atualizações…** ou na linha de comandos:

```bash
dbmover-cli --check-update     # versão instalada vs. publicada
dbmover-cli --update           # descarrega e instala
```

O repositório é configurável com `DBMOVER_REPO=utilizador/repo` ou `~/.dbmover/updater.json`.
Os perfis ficam intactos porque vivem em `~/.dbmover/perfis.json`, fora da pasta de instalação.
A Ação **Instaladores** publica uma Release com o `.exe` sempre que é enviada uma etiqueta `v*`.

## 3. Como usar

### Passo 1 — Bancos de dados

Preencha o painel **Origem** e o painel **Destino** e clique em **Testar ligação** em cada um.

No Firebird:

| Campo | O que pôr |
|---|---|
| Servidor | `localhost` (ou o IP/nome do servidor). **Vazio** = abre o ficheiro diretamente (embutido). |
| Porta | `3050` (padrão) |
| Banco | Caminho `.fdb`, alias ou `C:\dados\base.fdb` |
| Utilizador / Senha | `SYSDBA` / a senha da instalação |
| Charset | `WIN1252` (bases antigas em português) ou `UTF8` |
| fbclient | opcional — só se a DLL não for encontrada automaticamente |

**Não precisa de escrever o caminho.** Arraste o ficheiro da base do Explorador de Ficheiros
para a caixa "Arraste o ficheiro da base para aqui" de cada painel — ou clique na caixa para
escolher o ficheiro. O programa reconhece o SGBD pela extensão (`.fdb`/`.gdb` → Firebird,
`.sqlite`/`.sqlite3` → SQLite; um `.db` é identificado pela assinatura do ficheiro) e preenche
o campo **Banco**. Depois basta indicar utilizador e senha e testar a ligação.

![Arrastar e perfis de ligação](docs/capturas/9_perfis_ligacao.png)

O arrastar usa o pacote `tkinterdnd2`, que já vem nos instaladores. Se faltar, a caixa continua
a funcionar como botão de escolha de ficheiro (o texto muda para "Clique para escolher…").

### Bases antigas: o programa converte sozinho

O DBMover inclui **dois motores Firebird**: o 3.0 (para bases atuais) e o `gbak` do
**2.5** (pasta `fb25`), usado só para ler bases antigas. Quando abre uma base 2.5 com o
motor 3.0, o Firebird responde `-820 unsupported on-disk structure`; em vez de deixar o
utilizador a instalar versões, o programa oferece a conversão:

1. Ao tentar ligar a uma base 2.5 (servidor vazio), aparece a janela *"Base de versão
   antiga"* com a versão detetada (`Firebird 2.1 / 2.5 (ODS 11.3)`).
2. Ao aceitar, escolhe onde guardar a base nova (por omissão `<nome>_FB3.fdb`).
3. O programa faz backup com o `gbak` 2.5 e restaura numa base **nova** com o `gbak` 3.0,
   mostrando o progresso no registo; no fim preenche o campo **Banco** com a base nova e
   testa a ligação.

A base original nunca é alterada. A versão é lida do cabeçalho do ficheiro (ODS), por isso
a deteção é imediata e não precisa de ligar ao banco.

![Conversão de base antiga](docs/capturas/11_conversao.png)

Pela linha de comandos: `dbmover-cli --converter "Copia (4).FDB"` (cria `Copia (4)_FB3.fdb`;
use `--saida` para escolher o nome e `--guardar-backup` para manter o `.fbk`).

Se o `gbak` 2.5 não estiver disponível (por exemplo no pacote Linux, que não inclui o motor
2.5), o programa explica como o indicar: instalar o Firebird 2.5, copiar a pasta `fb25` para
junto do programa ou definir a variável `DBMOVER_GBAK25`.

### Erros comuns ao ligar (e o que fazer)

| Mensagem do Firebird | Causa | Solução |
|---|---|---|
| `-902 Unable to complete network request to host "Teste"` | o campo **Servidor** tem um nome que não é um servidor (ex.: "Teste") | **apague** o campo Servidor para abrir o ficheiro local, ou escreva `localhost`/o IP do servidor |
| `-902 … Permission denied` | modo embutido sem permissão de escrita no ficheiro ou na pasta | copie o `.fdb` para uma pasta sua (Documentos, Desktop) e tente de novo |
| `-820 unsupported on-disk structure` | a base é de **outra versão** (ex.: 2.5 aberta com motor 3) | aba **4 · Manutenção** → *Backup + restauro* (gbak da versão antiga + gbak atual) |
| `-901 user name and password are not defined` | utilizador/senha errados | `SYSDBA` e a senha definida na instalação |


### Passo 2 — Tabelas

Clique em **Carregar tabelas da origem**. A lista mostra o nome e o número de linhas.
Clique numa linha (ou na caixa ☐) para marcar/desmarcar; use o filtro para achar nomes.
Comece com **poucas tabelas** para conferir o resultado e só depois faça o resto.

### Passo 3 — Opções e transferência

Escolha o tratamento de duplicados, marque as opções e clique em **Simular (sem gravar)**
para ver o plano sem alterar nada, ou em **Transferir dados** para gravar.

![Opções](docs/capturas/3_opcoes.png)

No fim aparece o resumo, o relatório abre no navegador e o registo fica visível:

![Execução](docs/capturas/4_execucao.png)

> **Ordem das tabelas**: o programa ordena automaticamente as tabelas pelas chaves estrangeiras
> (pai antes do filho). Se uma tabela depende de outra que **não** foi selecionada, as linhas
> órfãs falham — transfira também a tabela de apoio (ex.: `SITRIBUTARIA`, `GRUPO`).

### Passo 4 — Guardar perfis (fazer a mesma tarefa outra vez com 2 cliques)

As configurações ficam num único ficheiro, `~/.dbmover/perfis.json` (no Windows:
`C:\Users\<nome>\.dbmover\perfis.json`), com quatro tipos de perfil:

| Perfil | Onde se guarda | O que fica registado |
|---|---|---|
| **Ligação** | Aba 1, em cada painel ("Perfil guardado:") | SGBD, servidor, porta, banco, utilizador, senha, charset |
| **Transferência** | Aba 3, barra "Perfil de transferência" | Origem, destino, tabelas marcadas, duplicados, opções, prefixos, renomeações e **colunas a preencher** |
| **Limpeza** | Aba 5, barra "Perfil de limpeza" | Banco, tabelas a limpar, filtros "manter" e caminho da cópia |
| **Manutenção** | Aba 4, barra "Perfil de manutenção" | Banco, ficheiro de backup e base de restauro |

Exemplo do dia a dia:

1. Guarde uma ligação por banco (vários bancos podem usar o mesmo utilizador/senha — a senha
   fica guardada em cada perfil, ofuscada no ficheiro).
2. Guarde o perfil de transferência "CIEC 2.5 → 3.0" com as tabelas e, na caixa de colunas a
   preencher, por exemplo `{"CLIENTE": {"EMPRESA_ID": "1", "SINCRONIZADO": "0"}}`. Amanhã, em
   vez de configurar tudo, escolhe o perfil e clica em **Transferir dados**.
3. Guarde o perfil de limpeza "Limpar CIEC" com as tabelas marcadas e os filtros que preservam
   os clientes 1 e 2 — a cópia limpa é sempre criada no caminho indicado, sem tocar no original.

![Perfis de limpeza](docs/capturas/10_perfis_limpeza.png)

Na linha de comandos os mesmos perfis funcionam com `--list-profiles`, `--profile NOME`
e `--clean-profile NOME` (ver secção 8). As senhas são apenas ofuscadas (base64 + chave da
máquina), não cifradas: proteja o ficheiro como protege qualquer configuração com credenciais.

---

## 4. Recursos de migração (casos reais)

### 4.1 Tratamento de duplicados

| Estratégia | O que faz |
|---|---|
| Ignorar duplicados | só insere o que ainda não existe (padrão) |
| Atualizar existentes | atualiza os registos com a mesma chave e insere os novos |
| Substituir existentes | apaga e volta a inserir os registos com a mesma chave |
| Inserir tudo | insere sem verificar; duplicados ficam como erro no relatório |

A chave usada é a **chave primária** do destino, desde que as suas colunas venham da origem.
Tabelas sem chave primária são copiadas em modo inserção (o programa avisa).

### 4.2 Triggers (Firebird)

Bases antigas costumam ter triggers que validam unicidade, calculam totais ou geram códigos.
Durante uma migração em massa isso atrapalha. Marque **"Firebird: desativar triggers durante a
cópia"** para que o programa faça `ALTER TRIGGER … INACTIVE` antes e `… ACTIVE` depois de cada
tabela (mesmo que haja erro ou cancelamento).

### 4.3 Nomes de colunas diferentes

Se a base nova usa outros prefixos (`PRD_` → `PRO_`), escreva a regra em **Regras de prefixo**:

```
PRD_=PRO_
```

Para renomear uma coluna específica, use **Renomear colunas** (JSON):

```json
{"PRODUTOD": {"PRD_ID": "PRO_CODIGO"}}
```

### 4.4 Colunas obrigatórias que a origem não tem

Se o destino tem uma coluna `NOT NULL` sem origem (ex.: um código novo), preencha em
**Preencher colunas sem origem**:

```json
{"PRODUTOD": {"PRO_CODIGO": "@seq:PRODUTOD"}}
```

`@seq:NOME` usa `NEXT VALUE FOR NOME` (Firebird) ou `nextval()` (PostgreSQL); qualquer outro
valor é gravado como constante.

### 4.5 Sequências / auto-incremento

No fim, o programa ajusta geradores Firebird (`SET GENERATOR`), `sqlite_sequence`,
`AUTO_INCREMENT` (MySQL) ou `IDENTITY` (SQL Server) para o maior valor copiado, para que novos
registos não colidam.

---

## 5. Manutenção — o programa a agir como SGBD

A aba **4 · Manutenção** liga ao banco escolhido e mostra as operações que aquele SGBD e aquela
versão suportam. As recomendadas aparecem com ★; as destrutivas (só leitura, restauro) com **!**.

![Manutenção](docs/capturas/6_manutencao.png)

| SGBD | Operações |
|---|---|
| Firebird | sweep, validar estrutura (`gfix -v -full`), estatísticas (`gstat` ou tabelas `MON$`), backup `.fbk` (`gbak -b -g`), restauro para base nova, **atualização de estrutura (ODS)**, só leitura / leitura-escrita |
| SQLite | `integrity_check`, `foreign_key_check`, `VACUUM`, `ANALYZE`, `REINDEX` |
| PostgreSQL | `VACUUM`, `VACUUM FULL`, `ANALYZE`, `REINDEX` |
| MySQL / MariaDB | `CHECK TABLE`, `ANALYZE TABLE`, `OPTIMIZE TABLE`, `REPAIR TABLE` |
| SQL Server | `DBCC CHECKDB`, atualizar estatísticas, `DBCC SHRINKDATABASE` |

**Atualização de versão (Firebird).** Uma base FB2.5 aberta num motor FB3 dá o erro *"unsupported
on-disk structure"* (-820). O botão **Backup + restauro** cria o `.fbk` com o `gbak` do servidor
atual e restaura-o para uma **base nova** na versão atual; a antiga não é alterada. Se o motor não
conseguir ler a base antiga (o caso FB2.5 → FB3), o programa explica que o backup tem de ser feito
com o `gbak` 2.5 e o restauro com o `gbak` 3.

No restauro escolha o ficheiro `.fbk` e a **base nova** a criar; o programa liga-se ao servidor
para criar o ficheiro, por isso o caminho é do ponto de vista do servidor.

---

## 6. Limpeza com preservação

A aba **5 · Limpeza** deixa um banco "a zeros" para arrancar uma instalação nova, mas com a
liberdade de **manter registos concretos** (tabelas de configuração, clientes de teste, etc.).

1. Escolha o banco a limpar (Firebird, PostgreSQL ou SQLite) e clique em **Carregar tabelas**.
2. Marque com ☑ as tabelas a limpar (clique na caixa ou no nome). A coluna *Filtro* mostra
   `(tudo)` quando a tabela é apagada por inteiro. Para preservar registos, selecione a tabela,
   escreva a condição em **Linhas a MANTER** e clique em **Aplicar**; a tabela fica marcada
   automaticamente e passa a apagar tudo exceto o que casar com o filtro.
3. Escolha o **ficheiro da cópia limpa** (campo *Cópia limpa em*).
4. Clique em **Pré-visualizar** (conta linhas, não altera nada) e depois em **Criar cópia limpa**.

![Limpeza](docs/capturas/7_limpeza.png)

O filtro é SQL normal, aplicado sobre as colunas da tabela:

| Exemplo | Mantém |
|---|---|
| *(vazio)* | nada — apaga a tabela toda |
| `CLI_CODIGO IN (1,2)` | os clientes 1 e 2 |
| `DATA >= '2024-01-01'` | registos a partir dessa data |
| `EMPRESA = 1 AND ATIVO = 1` | só os ativos da empresa 1 |

O programa apaga com `DELETE FROM tabela WHERE NOT (<filtro>)`, de modo que valores `NULL` não
são mantidos por engano. As tabelas são limpas **filhos antes dos pais**; se uma chave estrangeira
bloquear, a mensagem diz quais tabelas dependentes incluir.

![Resultado da limpeza](docs/capturas/8_limpeza_resultado.png)

**A cópia.** A base indicada é apenas lida:

- SQLite e Firebird local — cópia de ficheiro (`shutil.copy2`) para o destino indicado;
- Firebird servidor — `gbak -b` (sem lixo) + `gbak -c` para a base nova;
- PostgreSQL — `CREATE DATABASE nova TEMPLATE original`;
- MySQL e SQL Server — ainda não suportam cópia automática (a limpeza é recusada em vez de
  arriscar alterar o original).

Só a cópia é limpa. No fim é gerado um relatório (`limpeza_*.html/.txt/.json`) com linhas antes,
apagadas, mantidas e o estado de cada tabela; se as linhas mantidas não baterem com a
pré-visualização, a tabela é marcada como erro para revisão.

---

## 7. Relatório

Cada execução grava três ficheiros em `~/.dbmover/relatorios/` (Windows:
`C:\Users\<você>\.dbmover\relatorios`):

- `.html` — versão visual, abre no navegador;
- `.txt` — tabela alinhada, para imprimir ou anexar;
- `.json` — todos os detalhes (útil para auditoria ou para reexecutar a partir do registo).

Contém: origem, destino, opções, por tabela (linhas na origem, inseridas, atualizadas,
ignoradas, falhadas, tempo), verificação (contagens e órfãos) e os erros com a chave da linha.

---

## 8. Linha de comandos

```bash
# ver SGBDs e drivers disponíveis
dbmover-cli --list-dialects

# listar tabelas da origem com contagem
dbmover-cli --src-type firebird --src-opt host=localhost --src-opt database=C:\dados\velha.fdb \
            --src-opt password=masterkey --list-tables

# transferir tabelas escolhidas, com relatório
dbmover-cli \
  --src-type firebird --src-opt host=localhost --src-opt database=C:\dados\velha.fdb \
  --src-opt password=masterkey \
  --dst-type firebird --dst-opt host=localhost --dst-opt database=C:\dados\nova.fdb \
  --dst-opt password=masterkey \
  --tables CLIENTE,PRODUTO,PRODUTOD --conflict skip --disable-triggers \
  --prefix-map PRD_=PRO_ --column-map PRODUTOD:PRD_ID=PRO_CODIGO \
  --report C:\temp\migracao
```

Outras opções: `--all-tables`, `--create-missing-tables`, `--batch-size 1000`, `--dry-run`,
`--no-verify`, `--stop-on-error`, `--fill PRODUTOD:PRO_CODIGO=@seq:PRODUTOD`, `--json`,
`--config ficheiro.json`. Veja `dbmover-cli --help`.

Manutenção e limpeza também estão na linha de comandos:

```bash
# operações recomendadas para o banco (as marcadas com ★)
dbmover-cli --src-type firebird --src-opt host=localhost \
            --src-opt database=/dados/base.fdb --src-opt password=masterkey --list-ops

# sweep + estatísticas
dbmover-cli --src-type firebird ... --maintain --ops sweep,stats

# backup e atualização de versão
dbmover-cli --src-type firebird ... --maintain --ops backup --backup-file /dados/base.fbk
dbmover-cli --src-type firebird ... --maintain --ops upgrade \
            --backup-file /dados/base.fbk --restore-to /dados/base_nova.fdb

# limpar uma cópia, mantendo os clientes 1 e 2
dbmover-cli --src-type firebird ... --clean --clean-tables CLIENTE,PRODUTO \
            --keep "CLIENTE=CLI_CODIGO IN (1,2)" --copy-to /dados/base_limpa.fdb \
            --report /tmp/limpeza
```

Perfis guardados na interface (incluindo senhas e colunas a preencher):

```bash
# listar o que está guardado (~/.dbmover/perfis.json)
dbmover-cli --list-profiles

# repetir a transferência "CIEC 2.5 -> 3.0" tal como ficou configurada na janela
dbmover-cli --profile "CIEC 2.5 -> 3.0" --report /dados/migracao

# repetir a limpeza "Limpar CIEC" (banco, tabelas, filtros e cópia)
dbmover-cli --clean-profile "Limpar CIEC"
```

As opções escritas na linha de comandos têm sempre prioridade sobre o perfil.

---

## 9. Limitações conhecidas

- **Copia dados, não estrutura.** Com "criar tabelas em falta" cria a tabela com as colunas da
  origem, mas sem índices, chaves estrangeiras, triggers ou procedimentos.
- Colunas da origem que não existem no destino **não são transferidas** (o relatório lista-as).
- **Views** são ignoradas por padrão (a opção "Incluir vistas" tenta copiá-las como tabelas).
- Chaves estrangeiras que apontam para tabelas **não selecionadas** fazem falhar as linhas
  dependentes — selecione também as tabelas de apoio.
- Colunas `BLOB` binárias copiam bytes tal como vêm do driver; tipos exóticos (arrays, JSON
  nativo, `GEOMETRY`) podem precisar de ajuste manual.
- Sem controlo de concorrência: não use o destino enquanto a transferência corre.
- A limpeza só cria cópia automática em Firebird, PostgreSQL e SQLite; em MySQL/SQL Server
  a função recusa a operação.
- O "atualizar estrutura" do Firebird depende do `gbak` conseguir ler a base; bases muito
  antigas (FB2.5) precisam do `gbak` da versão antiga para o backup.
- O **arrastar** do ficheiro para a janela não pode ser simulado automaticamente (é uma ação do
  gestor de janelas); os testes chamam a função que recebe o ficheiro e confirmam que o painel
  fica preenchido. O TkDND foi carregado com sucesso na versão compilada (Linux e Wine).
- As senhas dos perfis são **ofuscadas**, não cifradas: quem tiver o ficheiro `perfis.json` e a
  conta da máquina pode recuperá-las.
- Drivers PostgreSQL, MySQL e SQL Server estão implementados mas **não foram testados ao vivo**
  nesta versão (não havia servidores disponíveis no ambiente de desenvolvimento) — ver
  `VALIDACAO.md`.

---

## 10. Estrutura do projeto

```
DBMover/
├─ main.py                 ponto de entrada (GUI ou --cli)
├─ dbmover/
│  ├─ app.py               interface gráfica (Tkinter)
│  ├─ cli.py               linha de comandos
│  ├─ engine.py            motor: lotes, conflitos, cancelamento, verificação
│  ├─ planner.py           casamento de colunas, validação e ordenação por FK
│  ├─ report.py            relatórios HTML/TXT/JSON
│  ├─ maintenance.py       operações de SGBD por dialeto (sweep, backup, vacuum…)
│  ├─ cleaner.py           cópia + limpeza com filtro de preservação
│  ├─ profiles.py          perfis guardados (~/.dbmover/perfis.json) e bancos recentes
│  ├─ fbupgrade.py         versão (ODS) das bases e conversão 2.5 → 3.0 com gbak
│  ├─ dnd.py               arrastar ficheiros para a janela (tkinterdnd2, opcional)
│  ├─ tabs.py              abas 4 (Manutenção) e 5 (Limpeza)
│  ├─ model.py             modelos de dados
│  └─ dialects/            um módulo por família de SGBD
├─ build/dbmover.spec      empacotamento PyInstaller
├─ scripts/                instalação e execução (Windows/Linux), DBMover.iss (Inno Setup)
├─ .github/workflows/      build-instaladores.yml (Windows/Linux/macOS + Release)
├─ tests/                  testes automáticos (SQLite e GUI)
└─ docs/capturas/          imagens deste README
```

Recompilar o executável:

```bash
pyinstaller --noconfirm --clean build/dbmover.spec     # gera dist/DBMover
```

O workflow `.github/workflows/build-instaladores.yml` gera o `.exe` e o `Setup.exe` Windows, o
pacote Linux e o pacote macOS num runner de cada sistema (Actions → Instaladores → Artifacts),
para quem não quiser compilar na própria máquina.

---

## 11. Testes

```bash
python tests/test_sqlite_sqlite.py     # 7 cenários do motor (sem drivers externos)
python tests/test_clean_maintenance.py # 12 verificações de manutenção e limpeza
python tests/test_profiles.py          # 25 verificações dos perfis guardados
python tests/test_cli_profiles.py      # 8 verificações da CLI com perfis
python tests/test_fbupgrade.py         # deteção de versão e conversão 2.5 → 3.0
xvfb-run python tests/gui_smoke.py     # GUI: arrastar, perfis, tabelas, transferência, capturas
```

Resultados das versões 1.3.0 a 1.4.0 em `VALIDACAO.md`.
