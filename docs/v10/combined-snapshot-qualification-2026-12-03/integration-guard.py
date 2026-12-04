"""Untimed combined-path multi-subscriber ownership and rejection guard."""
import argparse,asyncio,copy,json,sys,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--app-root',required=True);p.add_argument('--kdb-root',required=True);p.add_argument('--output',required=True);a=p.parse_args()
sys.path[:0]=[a.app_root,a.kdb_root]
from app.chart_stream import ChartService,Connection
from app.chart_stream_pump import ChartPump,SharedChartSource
from app.chart_stream_protocol import validate
class Source:
 qualified=True
 def __init__(self):
  self.calls=0;self.high={'epoch':'combined','seq':'8000'}
  self.items=[{'tick_id':{'epoch':'combined','seq':str(i+1)},'time':f'2026-11-20T14:30:00.{i+1:09d}Z','sym':'AAPL','price':100+i/1000,'size':2.0}for i in range(8000)]
  self.raw={'cursor':self.high,'view_floor':{'kind':'tick','time':self.items[0]['time'],'seq':'1'},'coverage':{'available_from':'2026-11-20T14:30:00.000000000Z','complete_from':None,'available_to':'2026-11-20T14:31:00.000000000Z','complete':False},'truncated':False,'items':self.items,b'metadata':{b'nested':({b'value':b'original'},)}}
 async def snapshot(self,view):self.calls+=1;await asyncio.sleep(0);return self.raw
 async def changes(self,cursor,view):return {'from_cursor':cursor,'through_cursor':cursor,'batches':[]}
 async def status(self):return {'current_cursor':self.high}
class Sink:
 async def close(self,**kw):raise AssertionError('unexpected close '+str(kw))
view={'symbol':'AAPL','mode':'ticks','start':'2026-11-20T14:30:00.000000000Z','max_items':10000}
async def run():
 source=Source();service=ChartService(source);connections=[Connection(service,Sink())for _ in range(8)]
 all_texts=[];bad=Connection(service,Sink())
 try:
  subs=[{'sid':'combined','generation':'c'*32,'view':dict(view),'high':None,'alive':time.monotonic(),'active':False,'status_seq':0,'keys':[],'statuses':[]}for _ in connections]
  await asyncio.gather(*(c.produce(s,None) for c,s in zip(connections,subs)))
  assert source.calls==1
  for c in connections:
   texts=[e['text']for e in c.pending];frames=[json.loads(t)for t in texts]
   assert frames[0]['type']=='snapshot_begin'and frames[-1]['type']=='snapshot_end'
   assert [x for f in frames if f['type']=='snapshot_chunk'for x in f['items']]==source.items
   for f,e in zip(frames,c.pending):
    validate(f);assert e['size']==len(e['text'].encode())
    if f['type']=='snapshot_chunk':assert e['size']<=512*1024
   all_texts.append(texts)
  assert all(texts==all_texts[0]for texts in all_texts)
  invalid=copy.deepcopy(next(f for f in frames if f['type']=='snapshot_chunk'))
  invalid['items']=[source.items[0]]*7999+[dict(source.items[-1],price=True)]
  before=service.pending_bytes
  try:bad.enqueue(invalid)
  except ValueError:pass
  else:raise AssertionError('late invalid row accepted')
  assert bad.bytes==0 and not bad.pending and bad.queue.empty()and service.pending_bytes==before
 finally:
  for c in connections+[bad]:
   await c.cleanup()
   while not c.queue.empty():c.queue.get_nowait();c.queue.task_done()
   assert c.bytes==0 and not c.pending and c.queue.empty()
  await service.source.close()
  assert service.pending_bytes==0 and not service.source.cache and not service.source.inflight
 raw=Source();shared=SharedChartSource(raw)
 try:
  (first,_),(second,_)=await asyncio.gather(ChartPump(shared,view).admit(),ChartPump(shared,view).admit())
  assert raw.calls==1 and first==second
  first['items'][-1]['tick_id']['seq']='0';first['metadata']['nested'][0]['value']='changed'
  assert second['items'][-1]['tick_id']['seq']=='8000'
  assert second['metadata']['nested'][0]['value']=='original'
  assert raw.raw[b'metadata'][b'nested'][0][b'value']==b'original'
 finally:await shared.close()
 return {'pass':True,'subscribers':8,'rowsEach':8000,'coalescedSourceReads':source.calls,'wireExactAcrossConnections':True,'legacyFrameChecks':True,'lateInvalidRowRejectedBeforeBudgetChange':True,'nestedSubscriberAndSourceIsolation':True,'pendingBytesAfterCleanup':service.pending_bytes,'queuesExplicitlyDrainedByHarness':True}
Path(a.output).write_text(json.dumps(asyncio.run(run()),indent=2))
