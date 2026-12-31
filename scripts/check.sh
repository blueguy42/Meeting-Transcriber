#!/bin/bash
# The checks CI runs, on this Mac: the fast test tier, the helper's Swift tests and a scan of the installed packages for
# known vulnerabilities.
#   ./scripts/check.sh          fast tier (no windows open, ~20 s)
#   ./scripts/check.sh --gui    also the tests that drive real windows and WebKit views (~2 min; windows appear on screen)
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "✗ No .venv here: run ./scripts/build_app.sh first." >&2; exit 1; }

echo "→ is the built app up to date with the sources?"
APP=MeetingTranscriber.app
if [ -d "$APP" ]; then
  # (what goes into the app: not the build folder's generated files, nor the helper's tests)
  newer=$(find native -name "*.swift" -not -path "*/.build/*" -not -path "*/Tests/*" -newer "$APP/Contents/Resources/sck-audio" 2>/dev/null)
  if [ -n "$newer" ]; then
    echo "✗ The app was built before these Swift files changed, so it runs old native code:" >&2
    echo "$newer" | sed 's/^/    /' >&2
    echo "  Rebuild it with: ./scripts/build_app.sh" >&2
    exit 1
  fi
  # The app runs its own installed copy of the Python code: after a change here it runs the old code until rebuilt.
  # (Only a note: the tests below check the code in this folder.)
  newer=$(find src -type f \( -name "*.py" -o -path "*/web/*" -o -path "*/resources/*" \) -not -path "*/__pycache__/*" \
          -newer "$APP/Contents/Resources/sck-audio" 2>/dev/null | head -5)
  if [ -n "$newer" ]; then
    echo "  Note: the app still runs the Python code from its last build; these (and maybe more) changed since:"
    echo "$newer" | sed 's/^/    /'
    echo "  To try them in the app, rebuild it: ./scripts/build_app.sh"
  fi
else
  echo "  (no MeetingTranscriber.app here yet)"
fi

if [ "${1:-}" = "--gui" ]; then export MT_GUI_TESTS=1; fi
echo "→ tests${MT_GUI_TESTS:+ (including the window tests)}"
"$PY" -m unittest discover -s tests

echo "→ the system-audio helper's own tests (Swift: arguments and the line protocol)"
# The Command Line Tools ship Swift Testing but not where the build looks for its macros; Xcode finds them itself.
PLUGINS=/Library/Developer/CommandLineTools/usr/lib/swift/host/plugins/testing
extra=()
if [ "$(xcode-select -p 2>/dev/null)" = /Library/Developer/CommandLineTools ] && [ -d "$PLUGINS" ]; then
  extra=(-Xswiftc -plugin-path -Xswiftc "$PLUGINS")
fi
if ! out=$(cd native/sck-audio && swift test ${extra[@]+"${extra[@]}"} 2>&1); then
  echo "$out" | sed 's/\x1b\[[0-9;]*m//g' | grep -vE "^\[|Compiling|Emitting|Linking|Write|Planning" | tail -40 >&2
  echo "✗ the Swift tests failed" >&2
  exit 1
fi
echo "$out" | sed 's/\x1b\[[0-9;]*m//g' | grep -E "Test run with" | sed 's/^/  /'

echo "→ known vulnerabilities in the installed packages"
if "$PY" -m pip_audit --version >/dev/null 2>&1; then
  # CVE-2026-137940 (Pillow 13.0.0): a crafted TIFF can crash an ImageMath divide, which the app does not use. No fixed
  # Pillow is out yet: remove --ignore-vuln once there is one.
  "$PY" -m pip_audit --skip-editable --ignore-vuln CVE-2026-137940  # (the app itself is installed editable and is not on PyPI, so it is skipped)
else
  echo "✗ pip-audit is not installed, so this check did not run. Install it once with:" >&2
  echo "    $PY -m pip install pip-audit" >&2
  exit 1
fi
