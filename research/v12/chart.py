"""Generate an accessible standalone comparison from the frozen counts."""
from pathlib import Path
import json
data=json.loads(Path('results/counts.json').read_text())['results']
svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 385" role="img" aria-labelledby="t d"><title id="t">请求与动作一致次数</title><desc id="d">每种条件有三十六条重复探针，横条越长代表一致次数越多。字母重标后两款模型命中均下降。</desc><rect width="840" height="385" fill="#faf8f2"/><g style="font-family:system-ui,sans-serif" fill="#172e37"><text x="30" y="44" font-size="24" font-weight="700">同一组沟通目标，改变请求措辞或选项编码</text>']
for j,label in enumerate(['原请求','改写请求','仅重标']):
 y=96+j*86
 svg.append(f'<text x="30" y="{y+17}" font-size="18">{label}</text>')
 for i,s in enumerate(['05','15']):
  d=data[s]
  v=[d['correct'],d['words']['hit'],d['order']['hit']][j]
  color=['#176c70','#a34f22'][i]
  row=y+i*30
  svg.append(f'<text x="135" y="{row}">{["0.5B","1.5B"][i]}</text><rect x="198" y="{row-15}" width="504" height="18" fill="#e6e4dd"/><rect x="198" y="{row-15}" width="{14*v}" height="18" fill="{color}"/><text x="722" y="{row}">{v} / 36</text>')
svg.append('<text x="30" y="355" font-size="15">Qwen2.5 Instruct · 12 个合成情境 × 3 种请求 · 只测动作是否匹配请求</text></g></svg>')
Path('results/chart.svg').write_text(''.join(svg)+'\n')
