#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec "$HOME/.cache/zhiliao-v11/env/bin/python" -B app.py --open
