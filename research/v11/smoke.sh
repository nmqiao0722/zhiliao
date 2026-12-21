#!/bin/sh
set -eu
cd "$(dirname "$0")"
ZPORT=18762 "$HOME/.cache/zhiliao-v11/env/bin/python" app.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$pid"
swift WebCheck.swift
