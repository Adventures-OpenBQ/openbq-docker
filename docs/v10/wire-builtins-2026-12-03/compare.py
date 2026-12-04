"""Counter-free direct/store snapshot CPU; alternating sizes and AB/BA order."""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
p=argparse.ArgumentParser()
for name in ('reference','candidate','kdb-root','output'):p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--pairs',type=int,default=12);p.add_argument('--control',action='store_true');a=p.parse_args();a.output.mkdir()
worker=Path(__file__).with_name('profile-worker.py');roots={'A':a.reference,'B':a.reference if a.control else a.candidate}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(root):return [{'path':str(p.relative_to(root)),'sha256':sha(p)}for p in sorted((root/'app').rglob('*'))if p.is_file()and p.suffix in('.py','.json')]
identity={'roots':{k:{'root':str(v),'files':manifest(v)}for k,v in roots.items()},'workerSha256':sha(worker),'collectorSha256':sha(Path(__file__)),'pairs':a.pairs,'control':a.control}
(a.output/'identity.json').write_text(json.dumps(identity,indent=2));records=[]
for provider in ('direct','store'):
 for pair in range(-1,a.pairs):
  for n in ([8000,2000]if pair%2 else[2000,8000]):
   values=[]
   for label in ['B','A']if pair%2 else['A','B']:
    file=a.output/f'{provider}-{n}-{pair}-{label}.json';start=time.time()
    result=subprocess.run([sys.executable,str(worker),'--app-root',str(roots[label]),'--kdb-root',str(a.kdb_root),'--provider',provider,'--mode','plain','--rows',str(n),'--output',str(file)],capture_output=True,text=True,env=dict(os.environ,PYTHONHASHSEED='0'),timeout=30)
    if result.returncode:
     (a.output/'failure.json').write_text(json.dumps({'file':file.name,'stdout':result.stdout,'stderr':result.stderr}));raise RuntimeError('failure retained')
    row=json.loads(file.read_text());row.update(pair=pair,label=label,warmup=pair<0,startedAtUnix=start,endedAtUnix=time.time());records.append(row);values.append(row)
    (a.output/'records.json').write_text(json.dumps(records,indent=2));print('PASS',provider,n,pair,label,round(row['cpuMs'],2),flush=True)
   assert values[0]['comparisonSha256']==values[1]['comparisonSha256']and values[0]['frames']==values[1]['frames']
   assert all(x['pendingBytes']==0 and not x['phasesMs']and not x['phaseCalls']for x in values)
for label,info in identity['roots'].items():assert manifest(roots[label])==info['files']
assert sha(worker)==identity['workerSha256']and sha(Path(__file__))==identity['collectorSha256']
(a.output/'complete.json').write_text(json.dumps({'complete':True,'observations':len(records)}));print('COMPLETE',flush=True)
