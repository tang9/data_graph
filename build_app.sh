#!/usr/bin/env sh
# Build DataGraph into dist/DataGraph/ (and dist/DataGraph.app on macOS).
# The build runs in its own virtual environment (.venv-build) that holds only the packages in
# build-requirements.txt, so nothing else installed on this computer ends up in the app.
# It is created with python3 from PATH; set PYTHON to use another, e.g.  PYTHON=python3.12
set -e
cd "$(dirname "$0")"

if [ -z "$PYTHON" ]; then
    if command -v python3 >/dev/null 2>&1; then PYTHON=python3; else PYTHON=python; fi
fi
VENV=.venv-build
VPY="$VENV/bin/python"

if [ ! -x "$VPY" ]; then
    "$PYTHON" -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10+ needed'" || {
        echo "Python 3.10 or newer not found. Put it on PATH or set PYTHON, e.g.  PYTHON=python3.12"
        exit 1; }
    echo "Creating build environment $VENV ..."
    # On Debian/Ubuntu this needs the python3-venv package.
    "$PYTHON" -m venv "$VENV"
    "$VPY" -m pip install --upgrade pip
fi

# Fast when everything is already installed; installs what build-requirements.txt added.
"$VPY" -m pip install -r build-requirements.txt

"$VPY" -m PyInstaller --noconfirm --clean DataGraph.spec

echo
if [ "$(uname)" = "Darwin" ]; then
    echo "Built: $(pwd)/dist/DataGraph.app"
else
    echo "Built: $(pwd)/dist/DataGraph/DataGraph"
    echo "Copy the whole dist/DataGraph folder to distribute the app."
fi
