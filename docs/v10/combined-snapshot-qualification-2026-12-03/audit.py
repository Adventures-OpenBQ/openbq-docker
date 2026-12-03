"""Recompute combined qualification contrasts and verify complete evidence."""
import hashlib,json
from pathlib import Path
from statistics import median
root=Path(__file__).resolve().parent
e=json.loads((root/'evidence.json').read_text())
f=e['factorial'];r=f['records'];blocks=f['identity']['blocksPerSize']
assert f['complete']['complete'] and len(r)==(blocks+1)*8
orders=[['base','validator','combined','wire'],['validator','wire','base','combined'],['wire','combined','validator','base'],['combined','base','wire','validator']]
summary={}
for size in (2000,8000):
 pairs=[]
 for block in range(-1,blocks):
  group=[x for x in r if x['rows']==size and x['block']==block]
  assert [x['role']for x in group]==orders[block%4]
  assert [x['position']for x in group]==list(range(4))
  assert all(x['warmup']==(block<0) for x in group)
  assert len({x['wireSha256']for x in group})==len({x['frameCount']for x in group})==1
  assert all(x['pendingBytes']==x['cachedBytes']==0 and x['rowCount']==size for x in group)
  if block>=0:pairs.append({x['role']:x['cpuMs']for x in group})
 medians={role:median(g[role]for g in pairs)for role in orders[0]}
 contrasts={}
 for reference in ('base','validator','wire'):
  changes=[(g['combined']/g[reference]-1)*100 for g in pairs]
  contrast={'medianPairedPercentChange':median(changes),'combinedLower':sum(g['combined']<g[reference]for g in pairs),'blocks':blocks,'minPairedPercentChange':min(changes),'maxPairedPercentChange':max(changes)}
  contrast['orderStrata']={str(position):median((g['combined']/g[reference]-1)*100 for i,g in enumerate(pairs) if orders[i%4].index('combined')==position)for position in range(4)}
  contrasts[reference]=contrast
 summary[str(size)]={'medianCpuMs':medians,'combinedContrasts':contrasts}
 print(size,'medianCPUms', {k:round(v,3)for k,v in medians.items()})
 for role,c in contrasts.items():print('combined vs',role,'paired%',round(c['medianPairedPercentChange'],2),'lower',c['combinedLower'],'/',blocks,'orderStrata', {k:round(v,2)for k,v in c['orderStrata'].items()})
aa=e['control'];assert aa['complete']['complete'] and len(aa['records'])==20
for size in (2000,8000):
 values=[]
 for pair in range(-1,4):
  g={x['label']:x for x in aa['records']if x['rows']==size and x['pair']==pair}
  assert set(g)=={'A','B'} and g['A']['wireSha256']==g['B']['wireSha256']
  assert all(x['pendingBytes']==x['cachedBytes']==0 for x in g.values())
  if pair>=0:values.append((g['B']['cpuMs']/g['A']['cpuMs']-1)*100)
 summary[str(size)]['aaMedianPairedPercentChange']=median(values)
 print('AA',size,'paired%',round(median(values),2),'range',round(min(values),2),round(max(values),2))
assert e['integration']['pass']and e['integration']['coalescedSourceReads']==1 and e['integration']['pendingBytesAfterCleanup']==0
for name,digest in e['publishedHarnessSha256'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
assert summary==e['summary']
print('PASS: complete counts, order, wire parity, byte-budget release, summary and harness identity')
