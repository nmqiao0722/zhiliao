"""Run with --live for fresh OpenAlex counts. Default uses /tmp cache from collection."""
import json, subprocess,sys,pathlib
rows=[]
for w in ['W4402667122','W4391805882','W1979752357','W2013222348']:
 for key in ('cites','cited_by'):
  url=f'https://api.openalex.org/works?filter={key}:{w}&per_page=100&select=id,title,doi'
  p=pathlib.Path('/tmp/'+w+key+'.json')
  data=json.loads(subprocess.check_output(['curl','-fsSL','--max-time','60',url]) if '--live' in sys.argv else p.read_bytes())
  for item in data['results']:
   rows.append('\t'.join([w,key,item['id'],item['doi'] or '-']))
print('seed\tfilter\twork\tdoi')
print('\n'.join(rows))
