#!/bin/sh
# Louvre's installer: a personal instance on this machine, in one line.
#
#   curl -LsSf https://raw.githubusercontent.com/eddieland/louvre/main/install.sh | sh
#
# It needs uv (https://docs.astral.sh/uv/), and installs nothing else of its own accord but a Node, with the user's own
# nvm, when a build from source needs one: louvre, from PyPI with uv, as a tool of the user's own; then it runs
# `louvre up`, which starts Louvre as a service and connects OpenCode, Copilot, and Claude Code to it. Nothing needs
# root.
# Arguments go to `louvre up`: `... | sh -s -- --port 9000`. Run it again to upgrade.
#
#   LOUVRE_VERSION  a release's tag, such as v0.2.0, or `main` to build from source (needs git, and Node 22.12+,
#                   which nvm, where the user has it, provides) [default: the latest release]
#   LOUVRE_SOURCE   a wheel of louvre's, by its path or URL, in place of a release: for a machine that cannot reach
#                   GitHub, and for the tests
#   NO_COLOR        set, for plain output

set -eu

REPO="eddieland/louvre"
# louvre's name on PyPI, where `louvre` is another project's.
PACKAGE="eddieland-louvre"
PYTHON="3.12"
# The Node a build from source needs: ui/package.json's engines.
NODE_MAJOR=22
NODE_MINOR=12

# In a function, called on the last line: a download cut short runs nothing.
main() {
    colors
    printf '\n  %slouvre%s  %sinstalling, for you alone%s\n\n' "$ACCENT" "$RESET" "$DIM" "$RESET"

    case "$(uname -s)" in
        Linux | Darwin) ;;
        *) fail "System" "louvre runs on Linux and macOS; on Windows, use WSL" ;;
    esac
    [ "$(id -u)" -ne 0 ] || fail "System" "run this as yourself, not as root: Louvre is installed for one user"

    require_uv
    install_louvre
    louvre="$(uv tool dir --bin)/louvre"
    [ -x "$louvre" ] || fail "louvre" "uv installed it, but $louvre is not there"

    # exec leaves no shell behind to run the trap.
    rm -rf "$SCRATCH"
    exec "$louvre" up "$@"
}

# uv is the one thing the machine must have already: this script installs nothing but louvre.
require_uv() {
    # Where uv's own installer puts it, for a shell that has not been restarted since.
    PATH="$HOME/.local/bin:$PATH"
    command -v uv >/dev/null 2>&1 ||
        fail "uv" "not found: install uv (https://docs.astral.sh/uv/getting-started/installation/) and run this again"
    ok "uv" "$(uv --version | cut -d' ' -f2)"
}

install_louvre() {
    if [ -n "${LOUVRE_SOURCE:-}" ]; then
        forget_old_name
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
            # From PyPI, where its wheel carries the web UI built, so the machine needs no Node. A release is on PyPI
            # before it is on GitHub.
            source="$PACKAGE==${version#v}"
            from="$version"
            ;;
        *)
            need git
            node_for_source
            source="git+https://github.com/$REPO@$version"
            from="$version, built from source"
            ;;
    esac
    forget_old_name
    # Refreshed, so a release published since uv last asked PyPI is found.
    quietly "louvre" uv tool install --quiet --force --refresh-package "$PACKAGE" --python "$PYTHON" "$source"
    ok "louvre" "$from"
}

# Before it was on PyPI, louvre was installed as a tool named `louvre`, which also has the `louvre` command. `louvre up`
# moves its service to the new one.
forget_old_name() {
    if uv tool list 2>/dev/null | grep -q '^louvre '; then
        quietly "louvre" uv tool uninstall louvre
    fi
}

# Building from source builds the web UI, which needs Node (ui/package.json's engines). With nvm, a Node too old or
# missing is one nvm puts right: the newest it has, or else the newest Node 22 it installs. Either goes on this
# script's PATH alone, for the build: the user's shells keep the Node they had, and nvm's default alias is left as it
# was, unless this was nvm's first Node.
node_for_source() {
    node_is_new_enough && return 0
    if use_nvm; then
        ok "node" "$(node --version), with nvm"
        return 0
    fi
    fail "louvre" "building $version from source needs Node $NODE_MAJOR.$NODE_MINOR or later, to build the web UI. \
Install it (or nvm), or set LOUVRE_VERSION to a release's tag (https://github.com/$REPO/releases)"
}

node_is_new_enough() {
    command -v node >/dev/null 2>&1 || return 1
    found="$(node --version 2>/dev/null)" || return 1
    major="$(echo "$found" | sed -n 's/^v\([0-9]*\)\.\([0-9]*\).*/\1/p')"
    minor="$(echo "$found" | sed -n 's/^v\([0-9]*\)\.\([0-9]*\).*/\2/p')"
    [ -n "$major" ] && [ -n "$minor" ] || return 1
    [ "$major" -gt "$NODE_MAJOR" ] || { [ "$major" -eq "$NODE_MAJOR" ] && [ "$minor" -ge "$NODE_MINOR" ]; }
}

# nvm is a shell function, so it is loaded into this shell, not run. nvm.sh is not written for `set -eu`, so it runs
# without them, and they come back after. Loading it puts nvm's default Node on PATH, if there is one; sh's `.` takes no
# arguments, so not even `--no-use` can stop it, and the next line replaces it anyway.
use_nvm() {
    # Exported: nvm.sh finds its own directory only in bash, and in sh would take the working directory for it.
    export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
    nvm_sh="$NVM_DIR/nvm.sh"
    [ -s "$nvm_sh" ] || return 1
    set +eu
    # shellcheck disable=SC1090 # The user's own nvm, wherever NVM_DIR puts it.
    . "$nvm_sh" >/dev/null 2>&1
    nvm use --silent node >/dev/null 2>&1
    if ! node_is_new_enough; then
        printf '  %s…%s %-15s %s%s%s\n' "$DIM" "$RESET" "node" "$DIM" "installing Node $NODE_MAJOR with nvm" "$RESET"
        nvm install --no-progress "$NODE_MAJOR" >"$SCRATCH/output" 2>&1 || sed 's/^/    /' "$SCRATCH/output" >&2
    fi
    set -eu
    node_is_new_enough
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
