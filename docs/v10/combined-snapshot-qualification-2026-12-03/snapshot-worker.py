"""Isolated production snapshot observation; fixture/oracles outside the clock."""
import argparse,asyncio,hashlib,json,sys,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--app-root',required=True);p.add_argument('--kdb-root',required=True);p.add_argument('--rows',type=int,required=True);p.add_argument('--output',required=True);args=p.parse_args()
sys.path[:0]=[args.app_root,args.kdb_root]
from app.chart_stream import ChartService,Connection
from app.chart_stream_protocol import validate
class Source:
 qualified=True
 def __init__(self,n):
  self.n=n;self.high={'epoch':'benchmark','seq':str(n)}
  self.items=[{'tick_id':{'epoch':'benchmark','seq':str(i+1)},'time':f'2026-11-20T14:30:00.{i+1:09d}Z','sym':'AAPL','price':100+i/1000,'size':2.0}for i in range(n)]
 async def snapshot(self,view):return {'cursor':self.high,'view_floor':{'kind':'tick','time':self.items[0]['time'],'seq':'1'},'coverage':{'available_from':'2026-11-20T14:30:00.000000000Z','complete_from':None,'available_to':'2026-11-20T14:31:00.000000000Z','complete':False},'truncated':False,'items':self.items}
 async def changes(self,cursor,view):return {'from_cursor':cursor,'through_cursor':cursor,'batches':[]}
 async def status(self):return {'current_cursor':self.high}
class Sink:
 async def close(self,**kw):raise AssertionError('unexpected close '+str(kw))
async def observe(n):
 source=Source(n);service=ChartService(source);conn=Connection(service,Sink());sub={'sid':'benchmark','generation':'b'*32,'view':{'symbol':'AAPL','mode':'ticks','start':'2026-11-20T14:30:00.000000000Z','max_items':10000},'high':None,'alive':time.monotonic(),'active':False,'status_seq':0,'keys':[],'statuses':[]}
 cpu=time.process_time_ns();wall=time.perf_counter_ns();await conn.produce(sub,None);cpu=(time.process_time_ns()-cpu)/1e6;wall=(time.perf_counter_ns()-wall)/1e6
 texts=[e['text']for e in conn.pending]
 frames=[json.loads(text)for text in texts]
 assert frames[0]['type']=='snapshot_begin'and frames[-1]['type']=='snapshot_end'
 assert [item for f in frames if f['type']=='snapshot_chunk'for item in f['items']]==source.items
 for f,e in zip(frames,conn.pending):
  validate(f)
  if f['type']=='snapshot_chunk':assert e['size']<=512*1024
  assert e['size']==len(e['text'].encode('utf-8'))
  conn.release(e)
 await service.source.close();assert conn.bytes==service.pending_bytes==0 and not service.source.inflight and not service.source.cache
 wire='\n'.join(texts)
 return {'rows':n,'cpuMs':cpu,'wallMs':wall,'wireSha256':hashlib.sha256(wire.encode()).hexdigest(),'frameCount':len(frames),'rowCount':n,'pendingBytes':conn.bytes,'cachedBytes':service.source.cache_bytes}
async def main():
 await observe(args.rows)
 result=await observe(args.rows)
 Path(args.output).write_text(json.dumps(result,indent=2))
asyncio.run(main())
