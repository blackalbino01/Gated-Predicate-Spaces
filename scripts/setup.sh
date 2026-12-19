#!/usr/bin/env bash
# One command to get a working checkout: Python deps, plus the LaTeX toolchain the
# paper needs. Both have a habit of vanishing between container runs.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m pip install -r requirements.txt

if ! command -v pdflatex >/dev/null 2>&1; then
  echo "pdflatex missing; installing TeX Live (Debian/Ubuntu)"
  sudo apt-get update -qq
  sudo apt-get install -y -qq texlive-latex-extra poppler-utils
fi

echo "ready: python deps + pdflatex. Try: python -m pytest tests -q"
