"""Balanced four-variant production snapshot CPU; all oracles outside timer."""
import argparse,hashlib,json,os,subprocess,time
from pathlib import Path
p=argparse.ArgumentParser()
for role in ('base','validator','wire','combined'):p.add_argument('--'+role,required=True,type=Path)
p.add_argument('--output',required=True,type=Path);p.add_argument('--python',required=True)
p.add_argument('--blocks',type=int,default=12);a=p.parse_args()
assert a.blocks>0 and a.blocks%4==0
roots={r:getattr(a,r) for r in ('base','validator','wire','combined')}
out=a.output;out.mkdir();worker=Path(__file__).with_name('snapshot-worker.py')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(root):
 return [{'path':str(p.relative_to(root)),'sha256':digest(p)} for p in sorted((root/'app').rglob('*')) if p.is_file() and p.suffix in ('.py','.json')]
identity={'roots':{r:{'root':str(v),'files':manifest(v)} for r,v in roots.items()},'workerSha256':digest(worker),'collectorSha256':digest(Path(__file__)),'blocksPerSize':a.blocks,'method':'12 matched four-variant blocks per size; four-order balanced Williams design repeated three times, sizes alternate between blocks; discarded warmup block per size. Each observation is a fresh process with full untimed production warmup. Actual produce/enqueue CPU only.'}
(out/'identity.json').write_text(json.dumps(identity,indent=2))
orders=[['base','validator','combined','wire'],['validator','wire','base','combined'],['wire','combined','validator','base'],['combined','base','wire','validator']]
records=[]
for block in range(-1,a.blocks):
 for n in ([8000,2000] if block%2 else [2000,8000]):
  observations=[]
  for position,role in enumerate(orders[block%4]):
   file=out/f'{block}-{n}-{role}.json';start=time.time()
   cmd=[a.python,str(worker),'--app-root',str(roots[role]),'--kdb-root',str(roots['combined'].parent/'v10/kdb/source'),'--rows',str(n),'--output',str(file)]
   result=subprocess.run(cmd,env=dict(os.environ,PYTHONHASHSEED='0'),capture_output=True,text=True,timeout=30)
   if result.returncode:
    (out/'failure.json').write_text(json.dumps({'block':block,'rows':n,'role':role,'stdout':result.stdout,'stderr':result.stderr}));raise RuntimeError('worker failure retained')
   row=json.loads(file.read_text());row.update(block=block,role=role,position=position,warmup=block<0,startedAtUnix=start,endedAtUnix=time.time());observations.append(row);records.append(row)
   (out/'records.json').write_text(json.dumps(records,indent=2));print('PASS',block,n,role,row['cpuMs'],flush=True)
  assert len({r['wireSha256'] for r in observations})==1
  assert len({r['frameCount'] for r in observations})==1
  assert all(r['rowCount']==n and r['pendingBytes']==r['cachedBytes']==0 for r in observations)
for role,info in identity['roots'].items():assert manifest(roots[role])==info['files'],role
assert digest(worker)==identity['workerSha256'] and digest(Path(__file__))==identity['collectorSha256']
(out/'complete.json').write_text(json.dumps({'complete':True,'observations':len(records),'allWireBlocksExact':True}));print('COMPLETE',flush=True)
