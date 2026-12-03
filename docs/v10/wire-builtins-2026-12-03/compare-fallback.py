import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
p=argparse.ArgumentParser()
for name in ('reference','candidate','output'):p.add_argument('--'+name,required=True,type=Path)
a=p.parse_args();a.output.mkdir();worker=Path(__file__).with_name('fallback-worker.py');records=[]
for pair in range(-1,4):
 for label in ['B','A']if pair%2 else['A','B']:
  file=a.output/f'{pair}-{label}.json';root=a.reference if label=='A'else a.candidate
  subprocess.run([sys.executable,str(worker),'--app-root',str(root),'--output',str(file)],env=dict(os.environ,PYTHONHASHSEED='0'),check=True)
  records.append({'pair':pair,'label':label,'warmup':pair<0,'cases':json.loads(file.read_text())})
(a.output/'records.json').write_text(json.dumps(records,indent=2));(a.output/'complete.json').write_text(json.dumps({'complete':True,'observations':len(records),'workerSha256':hashlib.sha256(worker.read_bytes()).hexdigest()}))
