"""Use the phase-3 WebKit host in a disposable directory."""
import json
import subprocess
import tempfile
from pathlib import Path
from cases import ROOT
host=(ROOT.parent/'p01a'/'verify.swift').read_text()
masks=(ROOT/'replay.txt').read_text().splitlines()
js=(ROOT/'check.js').read_text().replace('let runs=', 'const replay='+json.dumps(masks)+';let runs=')
start=host.index('(()=>')
end=host.index('"""',start)
host=(host[:start]+js+host[end:]).replace('256','1280')
with tempfile.TemporaryDirectory() as d:
    (Path(d)/'prototype.html').write_bytes((ROOT/'lab.html').read_bytes())
    (Path(d)/'check.swift').write_text(host)
    subprocess.run(['swift','check.swift'],cwd=d,check=True)
