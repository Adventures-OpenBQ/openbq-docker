"""Authenticated shared-q snapshot CPU with fresh serial client processes."""
import argparse,asyncio,hashlib,importlib.util,json,os,subprocess,sys,time
from pathlib import Path
p=argparse.ArgumentParser()
for name in ('reference','candidate','kdb-root','native-probe','output'):p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--rows',required=True,type=int);p.add_argument('--pairs',type=int,default=4);p.add_argument('--control',action='store_true');a=p.parse_args();a.output.mkdir()
sys.path.insert(0,str(a.kdb_root));os.environ['PYTHONPATH']=os.pathsep.join([str(a.kdb_root),os.environ.get('PYTHONPATH','')])
spec=importlib.util.spec_from_file_location('owned_native_fixture',a.native_probe);helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
roots={'A':a.reference,'B':a.reference if a.control else a.candidate};worker=Path(__file__).with_name('profile-worker.py')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(root):return [{'path':str(p.relative_to(root)),'sha256':sha(p)}for p in sorted((root/'app').rglob('*'))if p.is_file()and p.suffix in('.py','.json')]
identity={'roots':{k:{'root':str(v),'files':manifest(v)}for k,v in roots.items()},'workerSha256':sha(worker),'collectorSha256':sha(Path(__file__)),'fixtureSha256':sha(a.native_probe),'pairs':a.pairs,'rows':a.rows,'control':a.control,'method':'One disposable authenticated q per size; exact same dataset/epoch across fresh serial client processes, alternating AB/BA, one discarded warmup pair, full production warmup per client. CPU excludes q process and fixture setup.'}
(a.output/'identity.json').write_text(json.dumps(identity,indent=2));records=[]
async def probe(port):
 import pandas as pd
 from openbq_kdb.config import KdbConfig
 from openbq_kdb.session import KdbSession
 from openbq_kdb.store import KdbStore
 cfg=KdbConfig(host=None,port=port,bind_host='127.0.0.1',may_spawn=False,memory_mb=1024,watermark=0.75,upstream='eodhd',qhome='/not-used',qlic='/not-used',local_qhome='/not-used')
 session=KdbSession(cfg);store=KdbStore(session)
 try:
  frame=pd.DataFrame({'time':pd.date_range('2026-11-20T14:30:00',periods=a.rows,freq='ns'),'sym':['AAPL']*a.rows,'price':[100+i/1000 for i in range(a.rows)],'size':[2.0]*a.rows})
  assert await asyncio.to_thread(store.write_ticks,frame)==a.rows
 finally:await asyncio.to_thread(session.close)
 for pair in range(-1,a.pairs):
  values=[]
  for label in ['B','A']if pair%2 else['A','B']:
   file=a.output/f'{pair}-{label}.json';start=time.time()
   result=subprocess.run([sys.executable,str(worker),'--app-root',str(roots[label]),'--kdb-root',str(a.kdb_root),'--provider','native','--mode','plain','--rows',str(a.rows),'--native-port',str(port),'--native-probe',str(a.native_probe),'--output',str(file)],capture_output=True,text=True,env=dict(os.environ,PYTHONHASHSEED='0'),timeout=40)
   if result.returncode:
    (a.output/'failure.json').write_text(json.dumps({'file':file.name,'stdout':result.stdout,'stderr':result.stderr}));raise RuntimeError('native worker failure retained')
   row=json.loads(file.read_text());row.update(pair=pair,label=label,warmup=pair<0,startedAtUnix=start,endedAtUnix=time.time());records.append(row);values.append(row)
   (a.output/'records.json').write_text(json.dumps(records,indent=2));print('PASS native',a.rows,pair,label,round(row['cpuMs'],2),flush=True)
  assert values[0]['comparisonSha256']==values[1]['comparisonSha256']and values[0]['frames']==values[1]['frames']
  assert all(x['pendingBytes']==0 and not x['phasesMs']and not x['phaseCalls']for x in values)
async def noop(*args):pass
helper.probe=probe;helper.probe_autowired_lifecycle=noop;helper.run()
for label,info in identity['roots'].items():assert manifest(roots[label])==info['files']
assert sha(worker)==identity['workerSha256']and sha(Path(__file__))==identity['collectorSha256']
(a.output/'complete.json').write_text(json.dumps({'complete':True,'observations':len(records),'ownedQExited':True}));print('COMPLETE',flush=True)
