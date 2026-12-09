#!/bin/zsh
set -euo pipefail
python3 - "${1:-phone}" "${2:-}" <<'PY'
import json, subprocess, sys, uuid
kind = sys.argv[1]
if kind not in ('phone', 'pad') or sys.argv[2] not in ('', '--fresh'):
    raise SystemExit('Usage: tools/mobile-simulator.sh [phone|pad] [--fresh]')
fresh = sys.argv[2] == '--fresh'
types = json.loads(subprocess.check_output(['xcrun', 'simctl', 'list', 'devicetypes', '-j']))['devicetypes']
runtimes = json.loads(subprocess.check_output(['xcrun', 'simctl', 'list', 'runtimes', '-j']))['runtimes']
runtime = next((r for r in reversed(runtimes) if r.get('isAvailable') and r.get('platform') == 'iOS'), None)
if runtime is None:
    raise SystemExit('Install an iOS Simulator runtime in Xcode first.')
preferred = 'iPhone 17 Pro' if kind == 'phone' else 'iPad Pro 11-inch (M5)'
supported = runtime.get('supportedDeviceTypes', types)
device_type = next((t for t in supported if t['name'] == preferred), None)
if device_type is None:
    family = 'iPhone' if kind == 'phone' else 'iPad'
    device_type = next(t for t in supported if t.get('productFamily') == family)
name = '智了 v0.4.1 · ' + ('iPhone' if kind == 'phone' else 'iPad')
if fresh:
    name += ' · 测试 ' + uuid.uuid4().hex[:8]
rows = json.loads(subprocess.check_output(['xcrun', 'simctl', 'list', 'devices', 'available', '-j']))['devices']
existing = None if fresh else next((v for v in rows.get(runtime['identifier'], []) if v['name'] == name and v.get('deviceTypeIdentifier') == device_type['identifier']), None)
if existing:
    print(existing['udid'])
else:
    print(subprocess.check_output(['xcrun', 'simctl', 'create', name, device_type['identifier'], runtime['identifier']], text=True).strip())
PY
