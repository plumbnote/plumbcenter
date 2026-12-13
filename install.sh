#!/bin/sh
# PlumbCenter one-line installer for macOS and Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.sh | sh
#
# Installs PlumbCenter with pipx when available, then uv, then a private venv.
# It never uses sudo, never edits your shell startup files, and never executes
# a downloaded binary. Overrides: PLUMBCENTER_REF, PLUMBCENTER_PYTHON,
# PLUMBCENTER_INSTALL_DIR, PLUMBCENTER_BIN_DIR, PLUMBCENTER_SOURCE,
# PLUMBCENTER_ARCHIVE_URL. PLUMBCENTER_INSTALL_DRY_RUN=1 prints the plan only.
set -eu

REPO="${PLUMBCENTER_REPO:-plumbnote/plumbcenter}"
REF="${PLUMBCENTER_REF:-v1.3.1}"   # the release; PLUMBCENTER_REF=main for the development branch
ASSET_URL="${PLUMBCENTER_ARCHIVE_URL:-https://github.com/${REPO}/archive/${REF}.tar.gz}"
SOURCE="${PLUMBCENTER_SOURCE:-}"
DRY_RUN="${PLUMBCENTER_INSTALL_DRY_RUN:-0}"

say() {
    printf '%s\n' "$*"
}

die() {
    printf 'plumbcenter install: %s\n' "$*" >&2
    exit 1
}

run() {
    if [ "$DRY_RUN" = "1" ]; then
        say "dry-run: $*"
        return 0
    fi
    "$@"
}

if [ -n "$SOURCE" ]; then
    SPEC="$SOURCE"
    say "Source: $SPEC"
else
    SPEC="plumbcenter @ $ASSET_URL"
    say "Source: $ASSET_URL"
fi

if command -v pipx >/dev/null 2>&1; then
    say "Installing PlumbCenter with pipx..."
    run pipx install --force "$SPEC"
    say "Done. First run: plumbcenter status"
    exit 0
fi

if command -v uv >/dev/null 2>&1; then
    say "Installing PlumbCenter with uv tool..."
    run uv tool install --force "$SPEC"
    say "Done. First run: plumbcenter status"
    exit 0
fi

PYTHON="${PLUMBCENTER_PYTHON:-}"
if [ -z "$PYTHON" ]; then
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
                PYTHON="$candidate"
                break
            fi
        fi
    done
fi
[ -n "$PYTHON" ] || die "Python 3.11 or newer is required (https://www.python.org/downloads/)"

BASE="${PLUMBCENTER_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/plumbcenter}"
VENV="$BASE/venv"
BIN_DIR="${PLUMBCENTER_BIN_DIR:-$HOME/.local/bin}"

say "Installing PlumbCenter into $VENV ..."
run "$PYTHON" -m venv "$VENV"
run "$VENV/bin/python" -m pip install --disable-pip-version-check --upgrade "$SPEC"

if [ "$DRY_RUN" = "1" ]; then
    say "dry-run: write $BIN_DIR/plumbcenter and $BIN_DIR/plumbcenter-gui"
else
    mkdir -p "$BIN_DIR"
    cat > "$BIN_DIR/plumbcenter" <<EOF
#!/bin/sh
exec "$VENV/bin/python" -m plumbcenter "\$@"
EOF
    cat > "$BIN_DIR/plumbcenter-gui" <<EOF
#!/bin/sh
exec "$VENV/bin/python" -m plumbcenter.gui "\$@"
EOF
    chmod 755 "$BIN_DIR/plumbcenter" "$BIN_DIR/plumbcenter-gui"
fi

case ":${PATH:-}:" in
    *":$BIN_DIR:"*) ;;
    *) say "Add $BIN_DIR to PATH, then run: plumbcenter status" ;;
esac
say "Done. First run: plumbcenter status"
