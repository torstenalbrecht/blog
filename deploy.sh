#!/usr/bin/env bash
# deploy.sh – Blog bauen und deployen
#
# Verwendung:
#   ./deploy.sh              → Nur bauen
#   ./deploy.sh lxd          → Bauen + auf LXD-Server hochladen
#   ./deploy.sh gitlab       → Bauen + GitLab Pages (git push)
#   ./deploy.sh cloudflare   → Bauen + Cloudflare Pages (wrangler)
#   ./deploy.sh all          → Bauen + alle drei Ziele
#
# LXD_METHOD in deploy.env steuert die Upload-Methode:
#   LXD_METHOD=rsync  (Standard) – schnell, nur Änderungen übertragen
#   LXD_METHOD=scp               – einfach, kein rsync nötig
#
# Konfiguration: deploy.env (wird nicht eingecheckt)

set -euo pipefail

# ── Farben ────────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; BOLD='\033[1m'; RESET='\033[0m'

info()    { echo -e "${BLUE}▸${RESET} $*"; }
success() { echo -e "${GREEN}✓${RESET} $*"; }
warn()    { echo -e "${YELLOW}⚠${RESET} $*"; }
error()   { echo -e "${RED}✗${RESET} $*" >&2; exit 1; }
header()  { echo -e "\n${BOLD}$*${RESET}"; }

# ── Konfiguration laden ───────────────────────────────────────────────────────
DEPLOY_ENV="${DEPLOY_ENV:-deploy.env}"

if [[ -f "$DEPLOY_ENV" ]]; then
    # shellcheck disable=SC1090
    source "$DEPLOY_ENV"
    info "Konfiguration geladen aus $DEPLOY_ENV"
else
    warn "Keine $DEPLOY_ENV gefunden – Standardwerte werden verwendet."
    warn "Kopiere deploy.env.example zu deploy.env und passe sie an."
fi

# Standardwerte (werden durch deploy.env überschrieben)
: "${BUILD_DIR:=site}"
: "${PYTHON:=python3}"

# LXD / SSH
: "${LXD_HOST:=user@mein-server.example.com}"
: "${LXD_PATH:=/var/www/blog}"
: "${LXD_SSH_KEY:=~/.ssh/id_ed25519}"
: "${LXD_METHOD:=rsync}"   # rsync | scp

# GitLab Pages
: "${GITLAB_BRANCH:=gl-pages}"
: "${GITLAB_REMOTE:=origin}"

# Cloudflare Pages
: "${CF_PROJECT:=mein-blog}"
: "${CF_BRANCH:=main}"

TARGET="${1:-build}"

# ── Schritt 1: Blog bauen ─────────────────────────────────────────────────────
header "🔨 Blog bauen"

command -v "$PYTHON" &>/dev/null || error "Python nicht gefunden: $PYTHON"
"$PYTHON" build.py --output "$BUILD_DIR"
success "Build abgeschlossen → $BUILD_DIR/"

[[ "$TARGET" == "build" ]] && { echo -e "\n${GREEN}Fertig.${RESET}"; exit 0; }

# ── Schritt 2: Deployen ───────────────────────────────────────────────────────

deploy_lxd() {
    header "🚀 Deploy → LXD Server ($LXD_HOST) via $LXD_METHOD"

    SSH_ARGS=(-i "$LXD_SSH_KEY" -o StrictHostKeyChecking=accept-new)

    case "$LXD_METHOD" in

        rsync)
            command -v rsync &>/dev/null || error "rsync ist nicht installiert (apt install rsync)."
            info "rsync: $BUILD_DIR/ → $LXD_HOST:$LXD_PATH/"
            rsync -avz --delete \
                -e "ssh ${SSH_ARGS[*]}" \
                "$BUILD_DIR/" \
                "$LXD_HOST:$LXD_PATH/"
            ;;

        scp)
            command -v scp &>/dev/null || error "scp ist nicht installiert."
            info "scp: Lösche altes Verzeichnis auf Server …"
            ssh "${SSH_ARGS[@]}" "$LXD_HOST" "rm -rf '$LXD_PATH' && mkdir -p '$LXD_PATH'"
            info "scp: Kopiere $BUILD_DIR/ → $LXD_HOST:$LXD_PATH/"
            scp "${SSH_ARGS[@]}" -r "$BUILD_DIR/." "$LXD_HOST:$LXD_PATH/"
            ;;

        *)
            error "Unbekannte LXD_METHOD: '$LXD_METHOD'. Gültig: rsync | scp"
            ;;
    esac

    success "LXD-Deploy abgeschlossen."
}

deploy_gitlab() {
    header "🚀 Deploy → GitLab Pages (Branch: $GITLAB_BRANCH)"

    command -v git &>/dev/null || error "git ist nicht installiert."

    WORK_TREE=$(mktemp -d)
    trap "rm -rf $WORK_TREE" EXIT

    info "Erstelle temporären Git-Worktree für Branch '$GITLAB_BRANCH' …"

    # Branch anlegen falls noch nicht vorhanden
    if ! git show-ref --quiet "refs/heads/$GITLAB_BRANCH"; then
        info "Branch '$GITLAB_BRANCH' existiert nicht – wird erstellt."
        git worktree add --orphan -b "$GITLAB_BRANCH" "$WORK_TREE"
    else
        git worktree add "$WORK_TREE" "$GITLAB_BRANCH"
    fi

    info "Kopiere Build-Ausgabe in Worktree …"
    rsync -a --delete --exclude='.git' "$BUILD_DIR/" "$WORK_TREE/"

    # GitLab Pages erwartet die Dateien im public/-Unterordner
    # Falls dein .gitlab-ci.yml artifacts: paths: [public] verwendet,
    # setze GITLAB_SUBDIR=public in deploy.env
    if [[ -n "${GITLAB_SUBDIR:-}" ]]; then
        mkdir -p "$WORK_TREE/$GITLAB_SUBDIR"
        rsync -a --delete "$BUILD_DIR/" "$WORK_TREE/$GITLAB_SUBDIR/"
    fi

    pushd "$WORK_TREE" > /dev/null
    git add -A
    if git diff --cached --quiet; then
        warn "Keine Änderungen – nichts zu committen."
    else
        git commit -m "deploy: $(date '+%Y-%m-%d %H:%M:%S')"
        git push "$GITLAB_REMOTE" "$GITLAB_BRANCH"
        success "GitLab Pages Deploy abgeschlossen."
    fi
    popd > /dev/null

    git worktree remove "$WORK_TREE" --force
    trap - EXIT
}

deploy_cloudflare() {
    header "🚀 Deploy → Cloudflare Pages (Projekt: $CF_PROJECT)"

    if command -v wrangler &>/dev/null; then
        info "Nutze wrangler …"
        wrangler pages deploy "$BUILD_DIR" \
            --project-name "$CF_PROJECT" \
            --branch "$CF_BRANCH"
        success "Cloudflare Pages Deploy abgeschlossen."

    elif command -v npx &>/dev/null; then
        info "wrangler nicht global installiert – nutze npx …"
        npx wrangler pages deploy "$BUILD_DIR" \
            --project-name "$CF_PROJECT" \
            --branch "$CF_BRANCH"
        success "Cloudflare Pages Deploy abgeschlossen."

    else
        error "wrangler nicht gefunden. Installieren mit: npm install -g wrangler"
    fi
}

# ── Ziele ausführen ───────────────────────────────────────────────────────────
case "$TARGET" in
    lxd)        deploy_lxd ;;
    gitlab)     deploy_gitlab ;;
    cloudflare) deploy_cloudflare ;;
    all)
        deploy_lxd
        deploy_gitlab
        deploy_cloudflare
        ;;
    *)
        error "Unbekanntes Ziel: '$TARGET'\nGültig: build | lxd | gitlab | cloudflare | all"
        ;;
esac

echo -e "\n${GREEN}${BOLD}Alle gewählten Deployments abgeschlossen.${RESET}"
