#!/usr/bin/env bash
# DBMover — instalação rápida no Linux/macOS a partir de uma Release do GitHub.
#
# Uso:
#   bash instalar_rapido.sh                  # última versão
#   bash instalar_rapido.sh v1.1.0           # versão específica
#   REPO=utilizador/repo bash instalar_rapido.sh
#
# Descarrega o pacote da Release, extrai para ~/.local/share/DBMover e cria
# o comando "dbmover" em ~/.local/bin e (no Linux) um atalho no menu.

set -euo pipefail

REPO="${REPO:-SEU_USUARIO/DBMover}"
VERSAO="${1:-latest}"

if [[ "$REPO" == SEU_USUARIO/* ]]; then
  echo "Antes de usar, defina REPO=utilizador/repo (ou edite este ficheiro)." >&2
  exit 1
fi

case "$(uname -s)" in
  Linux)  SISTEMA="linux_x86_64"; EXT="tar.gz" ;;
  Darwin) SISTEMA="macos";        EXT="zip" ;;
  *) echo "Sistema não suportado por este script: $(uname -s)" >&2; exit 1 ;;
esac
if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "Aviso: este pacote é para x86_64; a máquina é $(uname -m)." >&2
fi

if [[ "$VERSAO" == "latest" ]]; then
  API="https://api.github.com/repos/$REPO/releases/latest"
else
  API="https://api.github.com/repos/$REPO/releases/tags/$VERSAO"
fi

echo "A procurar a versão em $REPO ..."
JSON="$(curl -fsSL -H 'User-Agent: DBMover-installer' "$API")"
TAG="$(printf '%s' "$JSON" | grep -oP '"tag_name":\s*"\K[^"]+' | head -1)"
echo "Versão encontrada: $TAG"

URL="$(printf '%s' "$JSON" |
  grep -oP '"browser_download_url":\s*"\K[^"]+' |
  grep -E "DBMover_.*_${SISTEMA}\.${EXT}$" | head -1)"
if [[ -z "$URL" ]]; then
  echo "A Release $TAG não tem pacote para $SISTEMA." >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FICHEIRO="$TMP/$(basename "$URL")"
echo "A descarregar $(basename "$URL") ..."
curl -fL --progress-bar -o "$FICHEIRO" "$URL"

DESTINO="$HOME/.local/share/DBMover"
rm -rf "$DESTINO"
mkdir -p "$DESTINO"
if [[ "$EXT" == "zip" ]]; then
  unzip -q "$FICHEIRO" -d "$DESTINO"
else
  tar -xzf "$FICHEIRO" -C "$DESTINO"
fi

EXE="$(find "$DESTINO" -type f -name DBMover -perm -u+x | head -1)"
if [[ -z "$EXE" ]]; then
  echo "Pacote sem executável DBMover." >&2
  exit 1
fi
chmod +x "$EXE"

mkdir -p "$HOME/.local/bin"
ln -sf "$EXE" "$HOME/.local/bin/dbmover"
echo "Comando criado: ~/.local/bin/dbmover"

if [[ "$SISTEMA" == "linux_x86_64" ]]; then
  APPS="$HOME/.local/share/applications"
  mkdir -p "$APPS"
  cat > "$APPS/dbmover.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DBMover
Comment=Copiar, manter e limpar bancos SQL
Exec=$EXE
Icon=$DESTINO/scripts/dbmover.ico
Terminal=false
Categories=Development;Database;
EOF
  echo "Atalho no menu criado: $APPS/dbmover.desktop"
fi

echo "Instalado em $DESTINO. Execute: dbmover"
