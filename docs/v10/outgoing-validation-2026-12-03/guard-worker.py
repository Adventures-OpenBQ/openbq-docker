"""Separate direct-validation controls; no attribution pooled with snapshot CPU."""
import argparse, copy, json, sys, time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--app-root',required=True);p.add_argument('--output',required=True);a=p.parse_args()
sys.path.insert(0,a.app_root)
from app import chart_stream_protocol as protocol
try:
 from app.chart_stream_validation import validate_outgoing_frame as check
except ModuleNotFoundError:
 check=protocol.validate
examples=json.loads((Path(a.app_root)/'app/resources/chart-stream-v1.examples.json').read_text())
frames=[f for ex in examples for f in ex['frames']]
chunk=copy.deepcopy(next(f for f in frames if f['type']=='snapshot_chunk'))
large=copy.deepcopy(chunk);large['items']*=8000
empty=copy.deepcopy(chunk);empty['items']=[]
class Mapping(dict):pass
cases={'all_examples':(frames,40),'empty_chunk':([empty],200),'subclass_fallback':([Mapping(f) for f in frames],20),'8k_validation':([large],1)}
results={}
for name,(values,repeats) in cases.items():
 for value in values:protocol.validate(value);check(value)
 start=time.process_time_ns()
 for _ in range(repeats):
  for value in values:check(value)
 results[name]={'cpuMs':(time.process_time_ns()-start)/1e6,'calls':len(values)*repeats}
Path(a.output).write_text(json.dumps(results,indent=2))
