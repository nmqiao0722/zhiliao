import subprocess,hashlib,collections,re
base='1e2d704c31bdb8a2bfaee42fd1c6530a109aa81f'
def git(*a):return subprocess.check_output(['git','-C','../..',*a])
paths=git('ls-tree','-r','--name-only',base,'research').decode().splitlines()
with open('results/archive.tsv','w') as out:
 for path in paths:
  b=git('show',base+':'+path)
  s=b.decode()
  print(path,len(b),hashlib.sha256(b).hexdigest(),len(s.splitlines()),len(re.findall('独立|迁移|无辅助|transfer|unaided',s)),sep='\t',file=out)
print(len(paths))
