#!/usr/bin/env bash
# vault.sh – macht secret/ zu einem verschlüsselten APFS-Image (AES-256).
# Das Passwort kommt aus 1Password (op), nie aus dem macOS-Schlüsselbund.
#
#   ./vault.sh create   einmalig: Image anlegen, bestehendes secret/ hineinverschieben
#   ./vault.sh open     Image unter secret/ einhängen (zum Schreiben / encrypt.py)
#   ./vault.sh close    aushängen – danach ist secret/ leer, die Daten nur verschlüsselt
#   ./vault.sh status
#
# Konfiguration per Umgebungsvariable:
#   BLOG_VAULT_IMAGE   Pfad zum Image   (Standard: ~/Vaults/blog-secret.sparsebundle)
#   BLOG_VAULT_OP_REF  1Password-Referenz (Standard: op://Private/Blog Vault/password)
set -euo pipefail
cd "$(dirname "$0")"

IMAGE="${BLOG_VAULT_IMAGE:-$HOME/Vaults/blog-secret.sparsebundle}"
OP_REF="${BLOG_VAULT_OP_REF:-op://personal/Blog Vault/password}"
MNT="secret"

pass()    { op read --no-newline "$OP_REF"; }
mounted() { [[ -d "$MNT" && "$(stat -f %d "$MNT")" != "$(stat -f %d .)" ]]; }

open_vault() {
  if mounted; then echo "✓ $MNT/ ist schon offen."; return; fi
  [[ -e "$IMAGE" ]] || { echo "❌ Kein Image unter $IMAGE – erst ./vault.sh create"; exit 1; }
  mkdir -p "$MNT"
  if [[ -n "$(ls -A "$MNT")" ]]; then
    echo "❌ $MNT/ ist nicht leer (unverschlüsselte Dateien?). Bitte prüfen, bevor eingehängt wird."; exit 1
  fi
  pass | hdiutil attach "$IMAGE" -stdinpass -mountpoint "$MNT" -nobrowse -owners on >/dev/null
  echo "🔓 $MNT/ geöffnet. Danach: ./vault.sh close"
}

close_vault() {
  if ! mounted; then echo "✓ $MNT/ ist bereits geschlossen."; return; fi
  hdiutil detach "$MNT" >/dev/null || { echo "❌ Aushängen fehlgeschlagen – ist noch eine Datei offen (Editor, Terminal in $MNT/)?"; exit 1; }
  echo "🔒 $MNT/ geschlossen."
}

case "${1:-status}" in
  create)
    [[ -e "$IMAGE" ]] && { echo "❌ Image existiert schon: $IMAGE"; exit 1; }
    command -v op >/dev/null || { echo "❌ 1Password-CLI (op) fehlt."; exit 1; }
    pass >/dev/null || { echo "❌ Kein Passwort unter $OP_REF – siehe Anleitung."; exit 1; }
    mkdir -p "$(dirname "$IMAGE")"
    pass | hdiutil create -size 2g -type SPARSEBUNDLE -fs APFS -encryption AES-256 \
                          -stdinpass -volname BlogSecret "$IMAGE" >/dev/null
    echo "✓ Image angelegt: $IMAGE"

    # Bestehende Klartext-Dateien zwischenparken, Image einhängen, hineinkopieren
    STAGE=""
    if [[ -d "$MNT" && -n "$(ls -A "$MNT")" ]] && ! mounted; then
      STAGE="$(mktemp -d)"; mv "$MNT"/{*,.[!.]*} "$STAGE"/ 2>/dev/null || true
    fi
    open_vault
    touch "$MNT/.metadata_never_index"            # kein Spotlight-Index des Klartexts
    if [[ -n "$STAGE" ]]; then
      cp -Rp "$STAGE"/. "$MNT"/ && rm -rf "$STAGE"
      echo "✓ Bestehende Posts ins verschlüsselte Image verschoben."
    fi
    ;;
  open)   open_vault ;;
  close)  close_vault ;;
  status) if mounted; then echo "🔓 offen ($IMAGE)"; else echo "🔒 geschlossen"; fi ;;
  *) echo "Benutzung: $0 create|open|close|status"; exit 2 ;;
esac
