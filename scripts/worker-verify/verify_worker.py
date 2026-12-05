# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Run inside openbq-worker:10.0.0 on the verify project's bridge (verify-worker.sh): the widget
firing path end to end against the fakes. The probe rows are set BEFORE the watch exists, so the
first look (the worker's next pass, <= 15 s) fires it; a second look is WIDGET_LOOK = 5 min away."""
import json
import os
import time

import httpx

E = os.environ
API, FAKE, NTFY = 'http://openbq-worker-api:8000', 'http://fake-openbq-api:6900', 'http://ntfy:2586'
PAIR = (E['OPENBB_API_USERNAME'], E['OPENBB_API_PASSWORD'])
TOPIC, TOKEN = E['OPENBQ_WORKER_NTFY_TOPIC'], E['OPENBQ_WORKER_NTFY_TOKEN']
SUBJECT = {'kind': 'widget', 'widget_id': 'prices', 'params': {}}
CONDITION = 'px > 100'
RITA_REPLY = 'fake-rita reply'  # the start of fake_rita.REPLY
worker = httpx.Client(base_url=API, auth=PAIR, timeout=20)
fake = httpx.Client(base_url=FAKE, auth=PAIR, timeout=20)


def check(name, ok):
    print(('PASS ' if ok else 'FAIL ') + name, flush=True)
    if not ok:
        raise SystemExit(1)


def wait(what, seconds, probe):
    """The first truthy probe() within `seconds`, else a failure."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        found = probe()
        if found:
            return found
        time.sleep(2)
    check(f'{what} within {seconds} s', False)


def listing():
    try:
        r = worker.get('/watches')
        return r if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


# 1. The worker-api migrated, serves under the stack's pair and booted with the widget provider only.
ready = wait('worker-api answers', 90, listing)
check('1 GET /watches is 200 with the pair', ready.json() == {'watches': []})
check('1 GET /watches without the pair is 401', httpx.get(API + '/watches', timeout=20).status_code == 401)

# 2. The fake openbq-api is reachable, and enforces the same pair.
listed = fake.get('/widgets.json')
check('2 GET /widgets.json on the fake api', listed.status_code == 200 and 'prices' in listed.json())
check('2 the fake api refuses no pair', httpx.get(FAKE + '/widgets.json', timeout=20).status_code == 401)

# Before the watch: move the probe rows so the condition already holds.
moved = fake.post('/probe', json={'rows': [{'sym': 'A', 'px': 150}]})
check('probe moved the rows', moved.status_code == 200 and fake.get('/api/prices').json() == {'rows': [{'sym': 'A', 'px': 150}]})

# 3. A watch on the widget is accepted.
made = worker.post('/watches', json={'subject': SUBJECT, 'condition': CONDITION, 'note': 'verify-worker'})
check('3 POST /watches is 201', made.status_code == 201 and made.json()['subject'] == SUBJECT)

# 4. The first look fires: one inbox item with Rita's reply and one table attachment.
def one_item():
    items = worker.get('/inbox').json()['items']
    return items if items else None


items = wait('4 inbox item', 90, one_item)
item = items[0]
check('4 exactly one inbox item', len(items) == 1)
check("4 it carries the fake Rita's reply", RITA_REPLY in item['body'])
check('4 it carries one table attachment', [a['type'] for a in item['attachments']] == ['table'])
table = worker.get(item['attachments'][0]['url'])
check('4 the attachment is the probe rows', table.status_code == 200 and table.json() == [{'sym': 'A', 'px': 150}])

# 5. ntfy (deny-all, local, no upstream) holds one push with the two buttons.
def pushes():
    r = httpx.get(f'{NTFY}/{TOPIC}/json?poll=1', headers={'Authorization': 'Bearer ' + TOKEN}, timeout=20)
    got = [m for m in map(json.loads, r.text.splitlines()) if m.get('event') == 'message']
    return got if r.status_code == 200 and got else None


sent = wait('5 ntfy push', 60, pushes)
check('5 one push', len(sent) == 1)
check('5 with two buttons', [a['label'] for a in sent[0].get('actions', [])] == ['Snapshot now', 'Mute 1 day'])
# worker._button: an http action whose url is the worker's public URL + /watches/action
check('5 each button is an http action to the worker', all(
    a.get('action') == 'http' and a.get('url', '').startswith(E['OPENBQ_WORKER_PUBLIC_URL']) for a in sent[0]['actions']))
time.sleep(3)
check('5 still one push after 3 s', len(pushes()) == 1)
check('5 the topic is closed to the anonymous', httpx.get(f'{NTFY}/{TOPIC}/json?poll=1', timeout=20).status_code in (401, 403))
check('4 still one inbox item', len(worker.get('/inbox').json()['items']) == 1)

# 6. An unknown subject kind is refused.
refused = worker.post('/watches', json={'subject': {'kind': 'nope'}, 'condition': CONDITION})
check('6 unknown subject kind is 422', refused.status_code == 422)
print('verify-worker.py: ok', flush=True)
