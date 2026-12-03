"""Independently recompute paired CPU summaries from retained observations."""
import hashlib
import json
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parent
receipt = json.loads((root / 'evidence.json').read_text())
for name, data in receipt['cohorts'].items():
    assert data['complete']['complete']
    if name == 'guards':
        continue
    records = data['records']
    count = data['identity']['pairs']
    assert len(records) == (count + 1) * 4
    for size in (2000, 8000):
        pairs = []
        for index in range(-1, count):
            pair = {r['label']: r for r in records if r['rows'] == size and r['pair'] == index}
            assert set(pair) == {'A', 'B'}
            assert pair['A']['wireSha256'] == pair['B']['wireSha256']
            assert pair['A']['frameCount'] == pair['B']['frameCount']
            assert all(r['rowCount'] == size and r['pendingBytes'] == r['cachedBytes'] == 0
                       for r in pair.values())
            if index >= 0:
                pairs.append(pair)
        left, right = ([p[k]['cpuMs'] for p in pairs] for k in ('A', 'B'))
        changes = [(b / a - 1) * 100 for a, b in zip(left, right)]
        print(name, size, 'A/B median ms:', round(median(left), 3), round(median(right), 3),
              'paired median %:', round(median(changes), 2),
              'B lower:', sum(b < a for a, b in zip(left, right)), '/', count)
records = receipt['cohorts']['guards']['records']
assert len(records) == 10
for case in records[0]['cases']:
    pairs = [{r['label']: r['cases'][case] for r in records if r['pair'] == i} for i in range(4)]
    assert all(p['A']['calls'] == p['B']['calls'] for p in pairs)
    print('guard', case, 'A/B median ms:',
          *(round(median(p[k]['cpuMs'] for p in pairs), 3) for k in ('A', 'B')),
          'paired median %:', round(median((p['B']['cpuMs']/p['A']['cpuMs']-1)*100 for p in pairs), 2))
for name in ('collect.py', 'snapshot-worker.py', 'guard-worker.py'):
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == receipt['harnessSha256'][name]
print('PASS: observation counts, exact wire pairs, cleanup and executable harness hashes')
