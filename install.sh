#!/bin/sh
# Louvre's installer: a personal instance on this machine, in one line.
#
#   curl -LsSf https://raw.githubusercontent.com/eddieland/louvre/main/install.sh | sh
#
# It installs uv if the machine has none, installs louvre with it as a tool of the user's own, and runs `louvre up`,
# which starts Louvre as a service and connects Claude Code and OpenCode to it. Nothing needs root. Arguments go to
# `louvre up`: `... | sh -s -- --port 9000`. Run it again to upgrade.
#
#   LOUVRE_VERSION  a release's tag, such as v0.2.0, or `main` to build from source (needs git, and Node 22.12+)
#                   [default: the latest release]
#   LOUVRE_SOURCE   a wheel of louvre's, by its path or URL, in place of a release: for a machine that cannot reach
#                   GitHub, and for the tests
#   NO_COLOR        set, for plain output

set -eu

REPO="eddieland/louvre"
PYTHON="3.12"

# In a function, called on the last line: a download cut short runs nothing.
main() {
    colors
    printf '\n  %slouvre%s  %sinstalling, for you alone%s\n\n' "$ACCENT" "$RESET" "$DIM" "$RESET"

    case "$(uname -s)" in
        Linux | Darwin) ;;
        *) fail "System" "louvre runs on Linux and macOS; on Windows, use WSL" ;;
    esac
    [ "$(id -u)" -ne 0 ] || fail "System" "run this as yourself, not as root: Louvre is installed for one user"

    ensure_uv
    install_louvre
    louvre="$(uv tool dir --bin)/louvre"
    [ -x "$louvre" ] || fail "louvre" "uv installed it, but $louvre is not there"

    # exec leaves no shell behind to run the trap.
    rm -rf "$SCRATCH"
    exec "$louvre" up "$@"
}

ensure_uv() {
    # Where uv's own installer puts it, for a shell that has not been restarted since.
    PATH="$HOME/.local/bin:$PATH"
    if ! command -v uv >/dev/null 2>&1; then
        need curl
        quietly "uv" curl -LsSf https://astral.sh/uv/install.sh -o "$SCRATCH/uv-install.sh"
        quietly "uv" env UV_PRINT_QUIET=1 sh "$SCRATCH/uv-install.sh"
        command -v uv >/dev/null 2>&1 || fail "uv" "installed, but not on PATH: open a new shell and run this again"
    fi
    ok "uv" "$(uv --version | cut -d' ' -f2)"
}

install_louvre() {
    if [ -n "${LOUVRE_SOURCE:-}" ]; then
        quietly "louvre" uv tool install --quiet --force --python "$PYTHON" "$LOUVRE_SOURCE"
        ok "louvre" "from $LOUVRE_SOURCE"
        return
    fi
    version="${LOUVRE_VERSION:-}"
    if [ -z "$version" ]; then
        # The latest release's page redirects to its tag; with no release yet, it does not.
        need curl
        latest="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest" || true)"
        case "$latest" in
            */releases/tag/v*) version="${latest##*/}" ;;
            *) version="main" ;;
        esac
    fi
    case "$version" in
        v*)
            # A release's wheel carries the web UI built, so the machine needs no Node.
            source="https://github.com/$REPO/releases/download/$version/louvre-${version#v}-py3-none-any.whl"
            from="$version"
            ;;
        *)
            need git
            node_for_source
            source="git+https://github.com/$REPO@$version"
            from="$version, built from source"
            ;;
    esac
    quietly "louvre" uv tool install --quiet --force --python "$PYTHON" "$source"
    ok "louvre" "$from"
}

# Building from source builds the web UI, which needs Node (ui/package.json's engines).
node_for_source() {
    if command -v node >/dev/null 2>&1; then
        major="$(node --version | sed 's/^v\([0-9]*\).*/\1/')"
        [ "$major" -lt 22 ] || return 0
    fi
    fail "louvre" "building $version from source needs Node 22.12 or later, to build the web UI. Install it, or set \
LOUVRE_VERSION to a release's tag (https://github.com/$REPO/releases)"
}

# Runs a command, keeping what it says for when it fails.
quietly() {
    title="$1"
    shift
    if ! "$@" >"$SCRATCH/output" 2>&1; then
        sed 's/^/    /' "$SCRATCH/output" >&2
        fail "$title" "\`$*\` failed"
    fi
}

need() {
    command -v "$1" >/dev/null 2>&1 || fail "$1" "not found: install $1 and run this again"
}

ok() {
    printf '  %s✓%s %-15s %s%s%s\n' "$GREEN" "$RESET" "$1" "$DIM" "$2" "$RESET"
}

fail() {
    printf '  %s✗%s %-15s %s%s%s\n\n' "$RED" "$RESET" "$1" "$RED" "$2" "$RESET" >&2
    exit 1
}

colors() {
    if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != "dumb" ]; then
        ACCENT="$(printf '\033[1;35m')" GREEN="$(printf '\033[1;32m')" RED="$(printf '\033[1;31m')"
        DIM="$(printf '\033[2m')" RESET="$(printf '\033[0m')"
    else
        ACCENT="" GREEN="" RED="" DIM="" RESET=""
    fi
}

SCRATCH="$(mktemp -d)"
trap 'rm -rf "$SCRATCH"' EXIT
main "$@"
