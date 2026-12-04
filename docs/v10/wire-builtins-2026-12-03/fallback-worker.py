"""Separate native-byte and wrapper controls, outside production CPU cohorts."""
import argparse,hashlib,json,sys,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--app-root',required=True);p.add_argument('--output',required=True);a=p.parse_args();sys.path.insert(0,a.app_root)
from app.chart_stream_protocol import wire
rows=[{b'tick_id':{b'epoch':b'owned',b'seq':str(9007199254740993+i).encode()},b'time':b'2026-11-20T14:30:00.123456789Z',b'sym':b'AAPL',b'price':100.0+i/1000,b'size':2.0}for i in range(500)]
expected=[{'tick_id':{'epoch':'owned','seq':str(9007199254740993+i)},'time':'2026-11-20T14:30:00.123456789Z','sym':'AAPL','price':100.0+i/1000,'size':2.0}for i in range(500)]
class Native:
 def py(self):return rows
results={}
for name,value in [('native_bytes',rows),('native_root_hook',Native())]:
 assert wire(value)==expected
 start=time.process_time_ns()
 for _ in range(20):result=wire(value)
 cpu=(time.process_time_ns()-start)/1e6
 assert result==expected and result[0]is not expected[0]
 results[name]={'cpuMs':cpu,'calls':20,'outputSha256':hashlib.sha256(json.dumps(result,separators=(',',':')).encode()).hexdigest()}
Path(a.output).write_text(json.dumps(results,indent=2))
