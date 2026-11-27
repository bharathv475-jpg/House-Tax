#!/usr/bin/env bash
# HouseTax - Universal Launcher for macOS and Linux

cd "$(dirname "$0")"

echo "==================================================================="
echo "  HouseTax - Digital Property Tax Management System"
echo "  Universal Launcher for macOS & Linux"
echo "==================================================================="

# Detect python3 or python
if command -v python3 &>/dev/null; then
    PY_CMD=python3
elif command -v python &>/dev/null; then
    PY_CMD=python
else
    echo "[ERROR] Python 3 is not installed on this machine!"
    echo "Please install Python 3 using your package manager or from python.org"
    exit 1
fi

echo "[1/2] Checking dependencies..."
$PY_CMD -m pip install -r requirements.txt --quiet

echo "[2/2] Starting server at http://127.0.0.1:5000 ..."
if command -v open &>/dev/null; then
    open http://127.0.0.1:5000 &
elif command -v xdg-open &>/dev/null; then
    xdg-open http://127.0.0.1:5000 &
fi

$PY_CMD app.py
