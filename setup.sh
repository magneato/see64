#!/usr/bin/env bash
# ============================================================================
# C64FS setup script
#
#   ./setup.sh          full setup + verification
#   ./setup.sh --check  verification only (assumes venv exists)
#
# What it does:
#   1. Finds a suitable python3 (>= 3.9)
#   2. Creates ./.venv if missing and installs requirements.txt into it
#   3. Makes the launchers executable
#   4. Generates demo.d64 if missing
#   5. Runs smoke tests: core imports, PETSCII codec, every CLI command,
#      all disk formats (D64 full; D71/D81/DNP/DHD partial), and a headless
#      run of the Textual TUI
# ============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &>/dev/null && pwd)"
cd "$SCRIPT_DIR"

VENV=".venv"
PY="$VENV/bin/python"
CHECK_ONLY="${1:-}"

info()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()    { printf '\033[1;32m ✓ \033[0m %s\n' "$*"; }
fail()  { printf '\033[1;31m ✗ \033[0m %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# 1. Locate python
# ---------------------------------------------------------------------------
find_python() {
    for cand in python3.13 python3.12 python3.11 python3.10 python3.9 python3; do
        if command -v "$cand" &>/dev/null; then
            if "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
                echo "$cand"
                return 0
            fi
        fi
    done
    return 1
}

if [[ "$CHECK_ONLY" != "--check" ]]; then
    info "Locating Python >= 3.9"
    SYS_PY="$(find_python)" || fail "No python3 >= 3.9 found on PATH"
    ok "Using $("$SYS_PY" --version) at $(command -v "$SYS_PY")"

    # -----------------------------------------------------------------------
    # 2. Virtual environment + dependencies
    # -----------------------------------------------------------------------
    if [[ ! -x "$PY" ]]; then
        info "Creating virtual environment in $VENV"
        "$SYS_PY" -m venv "$VENV" || fail "venv creation failed (need python3-venv package?)"
    else
        info "Virtual environment already exists"
    fi

    info "Installing dependencies from requirements.txt"
    "$PY" -m pip install --quiet --upgrade pip
    "$PY" -m pip install --quiet -r requirements.txt
    ok "Dependencies installed: $("$PY" -m pip list --format=freeze 2>/dev/null | grep -Ei '^(click|rich|textual)=' | tr '\n' ' ')"

    # -----------------------------------------------------------------------
    # 3. Launchers
    # -----------------------------------------------------------------------
    chmod +x c64fs c64fs_cli.py c64fs_tui.py setup.sh 2>/dev/null || true
    ok "Launchers are executable"
fi

[[ -x "$PY" ]] || fail "No venv found - run ./setup.sh without --check first"

# ---------------------------------------------------------------------------
# 4. Demo disk image
# ---------------------------------------------------------------------------
if [[ ! -f demo.d64 ]]; then
    info "Generating demo.d64"
    "$PY" create_sample_d64.py >/dev/null
fi
# Regenerate if it's not a standard-geometry image (683 blocks = 174,848 bytes)
if [[ "$(stat -c%s demo.d64 2>/dev/null || stat -f%z demo.d64)" != "174848" ]]; then
    info "demo.d64 has non-standard geometry - regenerating"
    "$PY" create_sample_d64.py >/dev/null
fi
ok "demo.d64 present (standard 1541 geometry)"

# ---------------------------------------------------------------------------
# 5. Smoke tests
# ---------------------------------------------------------------------------
info "Verifying core module and PETSCII codec"
"$PY" -c "
import c64fs_core
assert 'HELLO'.encode('petscii').decode('petscii') == 'HELLO'
from c64fs_core import DiskImageFactory
assert DiskImageFactory.supported_formats() == ['.d64', '.d71', '.d81', '.dhd', '.dnp']
print('core + codec OK, formats:', ', '.join(DiskImageFactory.supported_formats()))
" || fail "Core module verification failed"
ok "Core module and codec"

info "Exercising CLI commands against demo.d64"
./c64fs list demo.d64          >/dev/null || fail "c64fs list failed"
./c64fs info demo.d64          >/dev/null || fail "c64fs info failed"
./c64fs stats demo.d64         >/dev/null || fail "c64fs stats failed"
./c64fs hexdump demo.d64 18 0  >/dev/null || fail "c64fs hexdump failed"
EXTRACT_OUT="$(mktemp -d)"
./c64fs extract demo.d64 README.TXT -o "$EXTRACT_OUT" >/dev/null || fail "c64fs extract failed"
[[ -s "$EXTRACT_OUT/README.TXT" ]] || fail "extracted file is empty"
rm -rf "$EXTRACT_OUT"
ok "CLI: list / info / stats / hexdump / extract"

info "Running disk-format smoke tests (D64 + partial D71/D81/DNP/DHD)"
"$PY" tests/smoke_formats.py || fail "Format smoke tests failed"
ok "All disk formats"

info "Running headless TUI smoke test (Textual test pilot)"
"$PY" tests/smoke_tui.py || fail "TUI smoke test failed"
ok "TUI works in this venv"

echo
ok "Setup complete."
echo
echo "  Activate the venv:   source $VENV/bin/activate"
echo "  Or just run:         ./c64fs list demo.d64      (auto-uses the venv)"
echo "  Interactive TUI:     ./c64fs interactive demo.d64"
echo
echo "  Formats: D64 (complete) | D71, D81, DNP, DHD (partial - read/inspect)"
