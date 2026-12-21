from pathlib import Path
import json
def read(n):return json.loads(Path(n+'.json').read_text())
Path('client/data.js').write_text('const stories='+json.dumps(read('scenes'),ensure_ascii=False)+';\nconst models='+json.dumps({s:read('results/qwen'+s) for s in ['05','15']},ensure_ascii=False)+';\n')
