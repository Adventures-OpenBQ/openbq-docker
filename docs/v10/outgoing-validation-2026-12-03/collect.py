"""Serial AB/BA and A/A cohorts; output refuses overwriting accepted evidence."""
import argparse,subprocess,os,json,time,hashlib
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--reference',required=True);p.add_argument('--output',required=True);p.add_argument('--python',default='/tmp/v10-integrated-locked-runtime/bin/python');p.add_argument('--pairs',type=int,default=12);p.add_argument('--control',action='store_true');a=p.parse_args()
out=Path(a.output);out.mkdir();worker=Path(__file__).with_name('snapshot-worker.py');roots={'A':Path(a.reference),'B':Path(a.reference)if a.control else Path(a.candidate)}
identity={key:{'root':str(root),'files':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()for p in root.rglob('*')if p.is_file()and p.suffix in ('.py','.json')and'__pycache__'not in str(p)}}for key,root in roots.items()}
(out/'identity.json').write_text(json.dumps({'control':a.control,'pairs':a.pairs,'workerSha256':hashlib.sha256(worker.read_bytes()).hexdigest(),'roots':identity,'method':'Fresh Python process per variant, one untimed full production warmup per observation; sources prebuilt outside clocks; full production produce/enqueue CPU. Exact wire/chunk/row/cleanup audits after timing.'},indent=2));records=[]
for n in [2000,8000]:
 for pair in range(-1,a.pairs):
  obs=[]
  for label in ['B','A']if pair%2 else['A','B']:
   file=out/f'{n}-{pair}-{label}.json';started=time.time();env=dict(os.environ,PYTHONHASHSEED='0')
   cmd=[a.python,str(worker),'--app-root',str(roots[label]),'--kdb-root',str(Path(a.candidate).parent/'v10/kdb/source'),'--rows',str(n),'--output',str(file)]
   result=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=30)
   if result.returncode:
    (out/'failure.json').write_text(json.dumps({'rows':n,'pair':pair,'label':label,'stderr':result.stderr,'stdout':result.stdout}));raise RuntimeError('worker failed; original receipt retained')
   row=json.loads(file.read_text());row.update(pair=pair,label=label,warmup=pair<0,startedAtUnix=started,endedAtUnix=time.time());records.append(row);obs.append(row);(out/'records.json').write_text(json.dumps(records,indent=2));print('PASS',n,pair,label,row['cpuMs'],flush=True)
  assert obs[0]['wireSha256']==obs[1]['wireSha256']and obs[0]['frameCount']==obs[1]['frameCount']
for data in identity.values():
 for file,h in data['files'].items():assert hashlib.sha256((Path(data['root'])/file).read_bytes()).hexdigest()==h,file
(out/'complete.json').write_text(json.dumps({'complete':True,'observations':len(records),'allWirePairsExact':True}));print('COMPLETE',out)
