"""Coarse diagnostic or separate cProfile of frozen merged production snapshot."""
import argparse,asyncio,cProfile,hashlib,json,pstats,sys,time
from pathlib import Path
p=argparse.ArgumentParser()
for name in ('app-root','kdb-root','output'):p.add_argument('--'+name,required=True)
p.add_argument('--provider',choices=['direct','store','native'],default='direct');p.add_argument('--native-probe');p.add_argument('--native-port',type=int);p.add_argument('--rows',type=int,default=8000);p.add_argument('--mode',choices=['coarse','cprofile','plain'],default='coarse');a=p.parse_args()
sys.path[:0]=[a.app_root,a.kdb_root]
from app import chart_stream as stream
from app import chart_stream_pump as pump
from app.chart_stream_protocol import validate
class Source:
 qualified=True
 def __init__(self,n):
  self.high={'epoch':'benchmark','seq':str(n)}
  self.items=[{'tick_id':{'epoch':'benchmark','seq':str(i+1)},'time':f'2026-11-20T14:30:00.{i+1:09d}Z','sym':'AAPL','price':100+i/1000,'size':2.0}for i in range(n)]
 async def snapshot(self,view):return {'cursor':self.high,'view_floor':{'kind':'tick','time':self.items[0]['time'],'seq':'1'},'coverage':{'available_from':'2026-11-20T14:30:00.000000000Z','complete_from':None,'available_to':'2026-11-20T14:31:00.000000000Z','complete':False},'truncated':False,'items':self.items}
 async def changes(self,cursor,view):return {'from_cursor':cursor,'through_cursor':cursor,'batches':[]}
 async def status(self):return {'current_cursor':self.high}
class Sink:
 async def close(self,**kw):raise AssertionError('unexpected close '+str(kw))
phases={};calls={}
def record(key,started):phases[key]=phases.get(key,0)+(time.process_time_ns()-started)/1e6;calls[key]=calls.get(key,0)+1
def timed(key,fn):
 def call(*args,**kwargs):
  start=time.process_time_ns()
  try:return fn(*args,**kwargs)
  finally:record(key,start)
 return call
if a.mode=='coarse':
 old_wire=pump.wire
 def wire(value):
  if isinstance(value,dict)and'items'in value and'cursor'in value:return timed('snapshotWire',old_wire)(value)
  return old_wire(value)
 pump.wire=wire
 old_copy=pump._copy_wire_value
 def private_copy(value):
  pump._copy_wire_value=old_copy
  try:return timed('privateCopy',old_copy)(value)
  finally:pump._copy_wire_value=private_copy
 pump._copy_wire_value=private_copy
 pump.ChartPump.check_items=timed('checkItems',pump.ChartPump.check_items)
 old_read=pump.SharedChartSource._read
 async def read(self,operation,args):
  start=time.process_time_ns()
  try:return await old_read(self,operation,args)
  finally:record('sourceRead_'+operation,start)
 pump.SharedChartSource._read=read
 old_admit=pump.ChartPump.admit
 async def admit(self):
  start=time.process_time_ns()
  try:return await old_admit(self)
  finally:record('admitTotal',start)
 pump.ChartPump.admit=admit
 old_chunks=stream.Connection.snapshot_chunks
 def chunks(self,*args):
  start=time.process_time_ns()
  try:yield from old_chunks(self,*args)
  finally:record('chunksTotal',start)
 stream.Connection.snapshot_chunks=chunks
 stream.validate_outgoing_frame=timed('outgoingValidation',stream.validate_outgoing_frame)
 old_enqueue=stream.Connection.enqueue;old_json=stream.compact_json
 def enqueue(self,*args,**kwargs):
  start=time.process_time_ns();stream.compact_json=timed('finalEncoding',old_json)
  try:return old_enqueue(self,*args,**kwargs)
  finally:stream.compact_json=old_json;record('enqueueTotal',start)
 stream.Connection.enqueue=enqueue
if a.mode=='coarse'and a.provider=='native':
 from openbq_kdb import protocol as native_protocol
 from openbq_kdb.session import KdbSession
 native_protocol.chart_result=timed('chartResultDecode',native_protocol.chart_result)
 old_rpc=KdbSession.rpc
 def rpc(self,operation,*args,**kwargs):
  start=time.process_time_ns()
  try:return old_rpc(self,operation,*args,**kwargs)
  finally:record('rpc_'+operation,start)
 KdbSession.rpc=rpc
async def observe():
 source=Source(a.rows) if a.provider!='native'else type('Oracle',(),{'items':NATIVE_ITEMS})();provider=source
 if a.provider=='store':
  snapshot=await source.snapshot(None)
  class FixtureStore:
   def read_chart_snapshot(self,view):return snapshot
   def read_chart_changes(self,cursor,view):return {'from_cursor':cursor,'through_cursor':cursor,'batches':[]}
  provider=pump.StoreChartSource(FixtureStore())
 elif a.provider=='native':
  provider=NATIVE_SOURCE
  source.items=NATIVE_ITEMS
 service=stream.ChartService(provider);conn=stream.Connection(service,Sink())
 sub={'sid':'benchmark','generation':'b'*32,'view':{'symbol':'AAPL','mode':'ticks','start':'2026-11-20T14:30:00.000000000Z','max_items':10000},'high':None,'alive':time.monotonic(),'active':False,'status_seq':0,'keys':[],'statuses':[]}
 wall_before=time.time_ns();start=time.process_time_ns();await conn.produce(sub,None);cpu=(time.process_time_ns()-start)/1e6;wall_after=time.time_ns()
 texts=[entry['text']for entry in conn.pending];frames=[json.loads(t)for t in texts]
 comparison_text='\n'.join(texts);native_clock=None
 if a.provider=='native':
  import copy,pandas as pd
  assert frames[0]['coverage']==LAST_NATIVE_SNAPSHOT['coverage']
  stamp=frames[0]['coverage']['available_to'];ns=pd.Timestamp(stamp).value
  assert wall_before<=ns<=wall_after
  canonical=copy.deepcopy(frames);canonical[0]['coverage']['available_to']='<server-clock>'
  comparison_text='\n'.join(json.dumps(f,separators=(',',':'),ensure_ascii=True,allow_nan=False)for f in canonical)
  native_clock={'value':stamp,'nanoseconds':ns,'beforeNs':wall_before,'afterNs':wall_after,'exactNativeValueForwarded':True}
 assert frames[0]['type']=='snapshot_begin'and frames[-1]['type']=='snapshot_end'
 assert [row for frame in frames if frame['type']=='snapshot_chunk'for row in frame['items']]==source.items
 for frame,entry in zip(frames,conn.pending):
  validate(frame);assert entry['size']==len(entry['text'].encode())
  if frame['type']=='snapshot_chunk':assert entry['size']<=512*1024
  conn.release(entry)
 await service.source.close();assert conn.bytes==service.pending_bytes==0 and not service.source.cache and not service.source.inflight
 return {'cpuMs':cpu,'wireSha256':hashlib.sha256('\n'.join(texts).encode()).hexdigest(),'comparisonSha256':hashlib.sha256(comparison_text.encode()).hexdigest(),'nativeClock':native_clock,'frames':len(frames),'pendingBytes':conn.bytes}
async def main():
 await observe();phases.clear();calls.clear()
 if a.mode=='cprofile':
  # Profile only produce by enabling after fixture creation, disabling before oracles.
  original=stream.Connection.produce;profiler=cProfile.Profile()
  async def profiled(self,*args):
   profiler.enable()
   try:return await original(self,*args)
   finally:profiler.disable()
  stream.Connection.produce=profiled
 result=await observe();result.update(mode=a.mode,rows=a.rows,provider=a.provider,phasesMs=dict(phases),phaseCalls=dict(calls))
 from app import chart_stream_protocol as wire_module
 result['loadedSourceSha256']={Path(module.__file__).name:hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()for module in (stream,pump,wire_module)}
 if a.mode=='cprofile':
  profiler.dump_stats(a.output+'.pstats');stats=pstats.Stats(profiler)
  result['functions']=[{'file':Path(k[0]).name,'line':k[1],'name':k[2],'primitiveCalls':v[0],'totalCalls':v[1],'selfSeconds':v[2],'cumulativeSeconds':v[3]}for k,v in sorted(stats.stats.items(),key=lambda kv:kv[1][3],reverse=True)[:60]]
 Path(a.output).write_text(json.dumps(result,indent=2))
if a.provider=='native':
 import importlib.util,os
 os.environ['PYTHONPATH']=os.pathsep.join([a.app_root,a.kdb_root,os.environ.get('PYTHONPATH','')])
 spec=importlib.util.spec_from_file_location('owned_native_fixture',a.native_probe)
 helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
 async def native_probe(port):
  global NATIVE_SOURCE,NATIVE_ITEMS,LAST_NATIVE_SNAPSHOT
  import pandas as pd
  from openbq_kdb.config import KdbConfig
  from openbq_kdb.session import KdbSession
  from openbq_kdb.store import KdbStore
  cfg=KdbConfig(host=None,port=port,bind_host='127.0.0.1',may_spawn=False,memory_mb=1024,watermark=0.75,upstream='eodhd',qhome='/not-used',qlic='/not-used',local_qhome='/not-used')
  session=KdbSession(cfg);store=KdbStore(session)
  original_read=store.read_chart_snapshot
  def captured_read(view):
   global LAST_NATIVE_SNAPSHOT
   result=original_read(view);LAST_NATIVE_SNAPSHOT=result;return result
  store.read_chart_snapshot=captured_read
  try:
   frame=pd.DataFrame({'time':pd.date_range('2026-11-20T14:30:00',periods=a.rows,freq='ns'),'sym':['AAPL']*a.rows,'price':[100+i/1000 for i in range(a.rows)],'size':[2.0]*a.rows})
   if not a.native_port:assert await asyncio.to_thread(store.write_ticks,frame)==a.rows
   NATIVE_SOURCE=pump.StoreChartSource(store);await NATIVE_SOURCE.qualify()
   view={'symbol':'AAPL','mode':'ticks','start':'2026-11-20T14:30:00.000000000Z','max_items':10000}
   snapshot=await NATIVE_SOURCE.snapshot(view);NATIVE_ITEMS=snapshot['items']
   assert len(NATIVE_ITEMS)==a.rows
   assert [item['price']for item in NATIVE_ITEMS]==frame['price'].tolist()
   assert len({item['time']for item in NATIVE_ITEMS})==a.rows
   await main()
  finally:await asyncio.to_thread(session.close)
 async def noop(*args):pass
 if a.native_port:asyncio.run(native_probe(a.native_port))
 else:helper.probe=native_probe;helper.probe_autowired_lifecycle=noop;helper.run()
else:asyncio.run(main())
