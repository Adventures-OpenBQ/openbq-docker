"""Independent CPU contrasts, exact payloads, warmups, source/harness identities."""
import calendar,hashlib,json
from datetime import datetime
from pathlib import Path
from statistics import median
root=Path(__file__).resolve().parent;e=json.loads((root/'evidence.json').read_text())
summaries={}
for name,cohort in e['cohorts'].items():
 assert cohort['complete']['complete']
 identity=cohort['identity'];records=cohort['records'];pairs=identity['pairs'];results={}
 providers=sorted({r['provider']for r in records})
 for provider in providers:
  sizes=sorted({r['rows']for r in records if r['provider']==provider})
  for size in sizes:
   groups=[]
   for pair in range(-1,pairs):
    group=[r for r in records if r['provider']==provider and r['rows']==size and r['pair']==pair]
    assert [r['label']for r in group]==(['B','A']if pair%2 else['A','B'])
    assert all(r['warmup']==(pair<0)and r['mode']=='plain'and not r['phasesMs']and not r['phaseCalls']for r in group)
    assert len({r['comparisonSha256']for r in group})==len({r['frames']for r in group})==1
    assert all(r['pendingBytes']==0 for r in group)
    for r in group:
     if provider=='native':
      c=r['nativeClock'];assert c['beforeNs']<=c['nanoseconds']<=c['afterNs']and c['exactNativeValueForwarded']
      assert c['value'].endswith('Z')
      base,_,fraction=c['value'][:-1].partition('.')
      assert len(fraction)==9 and fraction.isdigit()
      parsed=calendar.timegm(datetime.strptime(base,'%Y-%m-%dT%H:%M:%S').timetuple())*10**9+int(fraction)
      assert parsed==c['nanoseconds']
     else:assert r['nativeClock']is None and r['comparisonSha256']==r['wireSha256']
    for r in group:
     expected={Path(item['path']).name:item['sha256']for item in identity['roots'][r['label']]['files']}
     assert all(expected[file]==digest for file,digest in r['loadedSourceSha256'].items())
    if pair>=0:groups.append({r['label']:r['cpuMs']for r in group})
   changes=[(g['B']/g['A']-1)*100 for g in groups]
   result={'baselineMedianMs':median(g['A']for g in groups),'candidateMedianMs':median(g['B']for g in groups),'medianPairedPercentChange':median(changes),'candidateLower':sum(g['B']<g['A']for g in groups),'pairs':pairs,'rangePercent':[min(changes),max(changes)],'orderStrata':{order:median((g['B']/g['A']-1)*100 for i,g in enumerate(groups)if('BA'if i%2 else'AB')==order)for order in('AB','BA')}}
   results[f'{provider}-{size}']=result
   print(name,provider,size,'A/Bmedianms',round(result['baselineMedianMs'],3),round(result['candidateMedianMs'],3),'paired%',round(result['medianPairedPercentChange'],2),'lower',result['candidateLower'],'/',pairs)
 assert len(records)==(pairs+1)*2*sum(len({r['rows']for r in records if r['provider']==p})for p in providers)
 summaries[name]=results
assert summaries==e['summary']
for name,digest in e['publishedHarnessSha256'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
print('PASS: all counts, warmups, outputs, zero bytes, loaded sources, summaries and executable hashes')
