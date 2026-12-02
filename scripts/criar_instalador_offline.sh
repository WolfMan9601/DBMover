#!/usr/bin/env bash
# Cria o DBMover_Setup_<versão>_offline.exe (Windows 64 bits) a partir de Linux.
#
# O instalador leva tudo: Python 3.13 + Tkinter (WinPython), os drivers
# fdb / psycopg2 / pymysql / pyodbc e o cliente Firebird (fbclient.dll,
# gbak, gfix, gstat, isql, plugins e intl). No destino basta duplo clique;
# não é preciso internet, Python, pip nem Firebird.
#
# Requisitos: makensis (apt install nsis), unzip, curl, 7z, python3+pip.
# Uso:  bash scripts/criar_instalador_offline.sh [versão]
# Saída: dist_instalador/DBMover_Setup_<versão>_offline.exe

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-$(grep -oP '(?<=__version__ = ")[^"]+' "$ROOT/dbmover/__init__.py")}"
WORK="${WORK:-/tmp/dbmover_offline_build}"
CACHE="${CACHE:-$HOME/.cache/dbmover_offline}"
OUT="${OUT:-$ROOT/dist_instalador}"

WP_URL="https://github.com/winpython/winpython/releases/download/2026-04/WinPython64-3.13.18.0dot.zip"
FB_URL="https://github.com/FirebirdSQL/firebird/releases/download/v3.0.11/Firebird-3.0.11.33703-0_x64.zip"
FB25_URL="https://github.com/FirebirdSQL/firebird/releases/download/R2_5_9/Firebird-2.5.9.27139-0_x64.zip"
FB25E_URL="https://github.com/FirebirdSQL/firebird/releases/download/R2_5_9/Firebird-2.5.9.27139-0_x64_embed.zip"

echo "DBMover $VERSION — instalador offline"
command -v makensis >/dev/null || { echo "Falta o makensis: sudo apt install nsis" >&2; exit 1; }
mkdir -p "$CACHE" "$OUT"
rm -rf "$WORK"
mkdir -p "$WORK"

# 1. descarregar (com cache) ------------------------------------------------
dl() {  # url ficheiro
  local url="$1" dst="$2"
  if [[ ! -s "$dst" ]]; then
    echo "  a descarregar $(basename "$dst") ..."
    curl -fsSL -o "$dst.part" "$url" && mv "$dst.part" "$dst"
  else
    echo "  em cache: $(basename "$dst")"
  fi
}
dl "$WP_URL" "$CACHE/winpython.zip"
dl "$FB_URL" "$CACHE/firebird.zip"
dl "$FB25_URL" "$CACHE/fb25.zip"
dl "$FB25E_URL" "$CACHE/fb25embed.zip"

# 2. runtime Python + wheels ------------------------------------------------
echo "A montar o Python..."
mkdir -p "$WORK/payload"
unzip -q "$CACHE/winpython.zip" -d "$WORK/wp"
WPDIR="$(find "$WORK/wp" -maxdepth 1 -type d -name 'WPy64-*' | head -1)"
mv "$WPDIR/python" "$WORK/payload/python"
rm -rf "$WORK/wp"

echo "A instalar os drivers (wheels Windows)..."
python3 -m pip download --quiet --dest "$WORK/wheels" --only-binary=:all: \
  --platform win_amd64 --python-version 313 --abi cp313 --abi none \
  fdb pymysql psycopg2-binary pyodbc tkinterdnd2
SP="$WORK/payload/python/Lib/site-packages"
for w in "$WORK"/wheels/*.whl; do unzip -qo "$w" -d "$SP"; done
# wheels com bibliotecas nativas (delvewheel) guardam-nas em .data/platlib
for d in "$SP"/*.data/platlib; do
  [[ -d "$d" ]] && cp -a "$d"/. "$SP"/ && rm -rf "${d%/platlib}"
done

# 3. cliente Firebird --------------------------------------------------------
echo "A copiar o cliente Firebird..."
mkdir -p "$WORK/fb" "$WORK/payload/fbclient/plugins" "$WORK/payload/fbclient/intl"
unzip -q "$CACHE/firebird.zip" -d "$WORK/fb"
cp "$WORK/fb"/{fbclient.dll,firebird.msg,gbak.exe,gfix.exe,gstat.exe,isql.exe} \
   "$WORK/payload/fbclient/"
cp "$WORK/fb"/plugins/*.dll "$WORK/payload/fbclient/plugins/"
cp "$WORK/fb"/intl/fbintl.dll "$WORK/payload/fbclient/intl/"
# sem fbintl.conf o módulo não conhece o WIN1252 (-924 "CHARACTER SET WIN1252 is not defined")
cp "$WORK/fb"/intl/fbintl.conf "$WORK/payload/fbclient/intl/"
# ICU (sem estas DLLs o motor 3 falha com -901 "Cannot find acceptable ICU library")
cp "$WORK/fb"/icu*.dll "$WORK/payload/fbclient/"
[ -f "$WORK/fb/icudt52l.dat" ] && cp "$WORK/fb/icudt52l.dat" "$WORK/payload/fbclient/"
# runtime do Visual C++ usado pelo build oficial
for d in msvcp100.dll msvcr100.dll msvcp140.dll vcruntime140.dll; do
    [ -f "$WORK/fb/$d" ] && cp "$WORK/fb/$d" "$WORK/payload/fbclient/"
done

# 3b. motor Firebird 2.5 (só o gbak + motor embutido) — converte bases antigas
echo "A copiar o gbak do Firebird 2.5..."
mkdir -p "$WORK/fb25" "$WORK/fb25e" "$WORK/payload/fb25/intl"
unzip -qo "$CACHE/fb25.zip" -d "$WORK/fb25"
unzip -qo "$CACHE/fb25embed.zip" -d "$WORK/fb25e"
cp "$WORK/fb25"/bin/{gbak.exe,ib_util.dll,icudt30.dll,icuin30.dll,icuuc30.dll,msvcp80.dll,msvcr80.dll} \
   "$WORK/payload/fb25/"
# o gbak 2.5 usa o motor embutido (fbembed.dll) quando este se chama fbclient.dll
cp "$WORK/fb25e/fbembed.dll" "$WORK/payload/fb25/fbclient.dll"
cp "$WORK/fb25e/firebird.msg" "$WORK/payload/fb25/"
cp "$WORK/fb25e/intl/fbintl.dll" "$WORK/fb25e/intl/fbintl.conf" "$WORK/payload/fb25/intl/"

# 4. aplicação ---------------------------------------------------------------
echo "A copiar o programa..."
mkdir -p "$WORK/payload/app" "$WORK/payload/scripts"
cp -a "$ROOT/dbmover" "$WORK/payload/app/"
cp "$ROOT/main.py" "$ROOT/README.md" "$ROOT/VALIDACAO.md" \
   "$ROOT/LEIA-ME_RAPIDO.txt" "$WORK/payload/app/"
find "$WORK/payload/app" -name __pycache__ -prune -exec rm -rf {} +
cp "$ROOT/scripts/dbmover.ico" "$WORK/payload/scripts/"
cat > "$WORK/payload/app/dbmover-cli.bat" <<'EOF'
@echo off
"%~dp0..\python\python.exe" "%~dp0main.py" --cli %*
EOF

# 5. compilar ----------------------------------------------------------------
echo "A compilar o instalador (pode demorar 1-2 minutos)..."
mkdir -p "$OUT"
makensis -V2 \
  -DVERSION="$VERSION" -DVERSION4="$VERSION.0" \
  -DPAYLOAD="$WORK/payload" \
  -DICON="$ROOT/scripts/dbmover.ico" \
  -DOUTFILE="$OUT/DBMover_Setup_${VERSION}_offline.exe" \
  "$ROOT/scripts/dbmover_offline.nsi"

ls -la "$OUT/DBMover_Setup_${VERSION}_offline.exe"
echo "Pronto: $OUT/DBMover_Setup_${VERSION}_offline.exe"
