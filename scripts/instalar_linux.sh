#!/usr/bin/env bash
# Instalação da DBMover em Linux/macOS: cria .venv, instala dependências e o comando 'dbmover'.
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
echo "== DBMover — instalação =="
$PY -c "import tkinter" 2>/dev/null || { echo "[ERRO] Tkinter ausente. Debian/Ubuntu: sudo apt install python3-tk"; exit 1; }
if [ ! -d .venv ]; then
    echo "A criar ambiente virtual em .venv ..."
    $PY -m venv .venv
fi
. .venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet fdb tkinterdnd2
pip install --quiet psycopg2-binary pymysql pyodbc || echo "[AVISO] drivers opcionais não instalados (Firebird/SQLite continuam a funcionar)."
cat > dbmover <<SH
#!/usr/bin/env bash
cd "$(cd "$(dirname "\$0")" && pwd)"
exec "$(pwd)/.venv/bin/python" main.py "\$@"
SH
chmod +x dbmover
echo
echo "Instalação concluída."
echo "  ./dbmover            abre a interface"
echo "  ./dbmover --cli …    linha de comandos"
echo "Opcional (no PATH): sudo ln -s \"$(pwd)/dbmover\" /usr/local/bin/dbmover"
