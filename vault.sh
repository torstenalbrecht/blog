#!/usr/bin/env bash
# vault.sh – turns secret/ into an encrypted APFS image (AES-256).
# The password comes from 1Password (op), never from the macOS keychain.
#
#   ./vault.sh create   once: create the image, move the existing secret/ into it
#   ./vault.sh open     mount the image at secret/ (for writing / encrypt.py)
#   ./vault.sh close    unmount – after that secret/ is empty, the data only encrypted
#   ./vault.sh status
#
# Configuration via environment variables:
#   BLOG_VAULT_IMAGE   path to the image  (default: ~/Vaults/blog-secret.sparsebundle)
#   BLOG_VAULT_OP_REF  1Password reference (default: op://Private/Blog Vault/password)
set -euo pipefail
cd "$(dirname "$0")"

IMAGE="${BLOG_VAULT_IMAGE:-$HOME/Vaults/blog-secret.sparsebundle}"
OP_REF="${BLOG_VAULT_OP_REF:-op://personal/Blog Vault/password}"
MNT="secret"

pass()    { op read --no-newline "$OP_REF"; }
mounted() { [[ -d "$MNT" && "$(stat -f %d "$MNT")" != "$(stat -f %d .)" ]]; }

open_vault() {
  if mounted; then echo "✓ $MNT/ is already open."; return; fi
  [[ -e "$IMAGE" ]] || { echo "❌ No image at $IMAGE – first run ./vault.sh create"; exit 1; }
  mkdir -p "$MNT"
  if [[ -n "$(ls -A "$MNT")" ]]; then
    echo "❌ $MNT/ is not empty (unencrypted files?). Please check before mounting."; exit 1
  fi
  pass | hdiutil attach "$IMAGE" -stdinpass -mountpoint "$MNT" -nobrowse -owners on >/dev/null
  echo "🔓 $MNT/ opened. Afterwards: ./vault.sh close"
}

close_vault() {
  if ! mounted; then echo "✓ $MNT/ is already closed."; return; fi
  hdiutil detach "$MNT" >/dev/null || { echo "❌ Unmounting failed – is a file still open (editor, terminal in $MNT/)?"; exit 1; }
  echo "🔒 $MNT/ closed."
}

case "${1:-status}" in
  create)
    [[ -e "$IMAGE" ]] && { echo "❌ Image already exists: $IMAGE"; exit 1; }
    command -v op >/dev/null || { echo "❌ 1Password CLI (op) is missing."; exit 1; }
    pass >/dev/null || { echo "❌ No password at $OP_REF – see the instructions."; exit 1; }
    mkdir -p "$(dirname "$IMAGE")"
    pass | hdiutil create -size 2g -type SPARSEBUNDLE -fs APFS -encryption AES-256 \
                          -stdinpass -volname BlogSecret "$IMAGE" >/dev/null
    echo "✓ Image created: $IMAGE"

    # Park existing plain-text files, mount the image, copy them in
    STAGE=""
    if [[ -d "$MNT" && -n "$(ls -A "$MNT")" ]] && ! mounted; then
      STAGE="$(mktemp -d)"; mv "$MNT"/{*,.[!.]*} "$STAGE"/ 2>/dev/null || true
    fi
    open_vault
    touch "$MNT/.metadata_never_index"            # no Spotlight index of the plain text
    if [[ -n "$STAGE" ]]; then
      cp -Rp "$STAGE"/. "$MNT"/ && rm -rf "$STAGE"
      echo "✓ Existing posts moved into the encrypted image."
    fi
    ;;
  open)   open_vault ;;
  close)  close_vault ;;
  status) if mounted; then echo "🔓 open ($IMAGE)"; else echo "🔒 closed"; fi ;;
  *) echo "Usage: $0 create|open|close|status"; exit 2 ;;
esac
