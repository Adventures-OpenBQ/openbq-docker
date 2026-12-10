from datetime import datetime
import asyncio
import pytest
from app.day_charts import DayCharts, select_session, parse_symbols, approved_logo_url


def instant(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


@pytest.mark.parametrize('now,date,close,status', [
    ('2026-11-22T16:00:00Z','2026-11-20','21:00','closed'),
    ('2026-12-25T16:00:00Z','2026-12-24','18:00','closed'),
    ('2026-11-27T17:00:00Z','2026-11-27','18:00','open'),
    ('2026-11-27T19:00:00Z','2026-11-27','18:00','closed'),
    ('2026-11-23T13:00:00Z','2026-11-20','21:00','closed'),
])
def test_calendar(now,date,close,status):
    session, opened, closed, previous = select_session(instant(now))
    assert session['date'] == date
    assert closed.strftime('%H:%M') == close
    assert session['status'] == status
    assert previous < opened.date()


def test_input_and_logo_policy():
    assert parse_symbols(' AAPL,aapl.US,MSFT ') == ['AAPL', 'MSFT']
    with pytest.raises(ValueError):
        parse_symbols(','.join('A'+str(i) for i in range(21)))
    assert approved_logo_url('https://eodhd.com/img/logos/US/aapl.png')
    for bad in ['https://evil.test/a.png','https://eodhd.com@evil.test/a.png',
                'https://eodhd.com/api/a.png','https://eodhd.com/img/logos/a.svg',
                'https://eodhd.com/img/logos/a.png?api_token=x']:
        assert approved_logo_url(bad) is None


async def test_cold_history_same_session_basis_coalescing():
    calls = []
    async def history(symbol, interval, start, end, provider):
        assert len(start) == len(end) == 10  # OpenBB date-only request model
        calls.append((symbol, interval, start, end, provider))
        await asyncio.sleep(.001)
        if interval == '1d':
            return [{'date':'2026-11-19','close':100}, {'date':'2026-11-20','close':999}], {}
        return [{'date':'2026-11-20T14:29:00Z','close':90},
                {'date':'2026-11-20T14:30:00Z','close':101},
                {'date':'2026-11-20T20:59:00Z','close':105},
                {'date':'2026-11-20T21:01:00Z','close':999}], {}
    service = DayCharts(history, lambda s: {'name':'Apple','logo_url':None},
                        now=lambda: instant('2026-11-22T16:00:00Z'))
    a, b = await asyncio.gather(service.batch(['AAPL']), service.batch(['AAPL']))
    tile = a['tiles'][0]
    assert a == b
    assert len(calls) == 2
    assert tile['session']['date'] == '2026-11-20'
    assert tile['price'] == 105 and tile['previous_close'] == 100
    assert tile['change_percent'] == 5
    assert len(tile['points']) == 2 and tile['status'] == 'partial'
    assert tile['source'] == 'eodhd'
    assert 'cursor' not in str(tile['coverage'])
    assert all(c[-1] == 'eodhd' for c in calls)


async def test_failures_are_per_tile_and_unsupported_does_not_fetch():
    async def history(*args):
        raise RuntimeError('secret provider error')
    service = DayCharts(history, lambda s: {}, now=lambda: instant('2026-11-22T16:00:00Z'))
    tiles = (await service.batch(['AAPL','EURUSD','BAD/URL']))['tiles']
    assert [t['status'] for t in tiles] == ['error']*3
    assert tiles[1]['error_code'] == 'unsupported_session'
    assert tiles[2]['error_code'] == 'invalid_symbol'
    assert 'secret' not in str(tiles)


async def test_empty_and_bounded_work():
    active = maximum = 0
    async def history(*args):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(.002)
        active -= 1
        return [], {}
    service = DayCharts(history, lambda s: {}, now=lambda: instant('2026-11-22T16:00:00Z'))
    result = await service.batch(['A'+str(i) for i in range(20)])
    assert maximum <= 4
    assert all(t['status'] == 'empty' and t['price'] is None for t in result['tiles'])


def test_routes_and_widget(monkeypatch):
    from app.main import create_app
    from fastapi.testclient import TestClient
    import json
    from pathlib import Path
    monkeypatch.delenv('OPENBB_API_AUTH', raising=False)
    client = TestClient(create_app(api_key='test'))
    response = client.get('/day_charts?symbol=')
    assert response.status_code == 200
    assert response.json() == {'schema_version':1, 'tiles':[]}
    assert client.get('/day_charts', params={'symbol': ','.join('A'+str(i) for i in range(21))}).status_code == 422
    assert client.get('/symbol_logo?symbol=BTC-USD').status_code == 404
    widget = json.loads((Path(__file__).parents[1]/'widgets.json').read_text())['day_chart']
    assert widget['defaultRefresh'] == 15000
    assert widget['params'][0]['groupType'] == 'symbol'
    assert [p['paramName'] for p in widget['params'][1]] == ['rows','columns','scale','days','selected_symbol']
    assert client.get('/day_charts?days=6').status_code == 422


@pytest.mark.parametrize('status,headers,data,accepted', [
    (200, {'content-type':'image/png'}, b'\x89PNG\r\n\x1a\nabc', True),
    (302, {'location':'https://evil.test/a.png'}, b'', False),
    (200, {'content-type':'image/svg+xml'}, b'<svg/>', False),
    (200, {'content-type':'image/png'}, b'<svg/>', False),
    (200, {'content-type':'image/png'}, b'\x89PNG\r\n\x1a\n'+b'x'*262144, False),
])
async def test_logo_stream_rejects_unsafe_content(monkeypatch,status,headers,data,accepted):
    import httpx
    from app.day_charts import fetch_logo
    constructor = httpx.AsyncClient
    def handler(request):
        assert 'api_token' not in str(request.url)
        return httpx.Response(status, headers=headers, content=data)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: constructor(
        **kw, transport=httpx.MockTransport(handler)))
    if accepted:
        assert await fetch_logo('https://eodhd.com/img/logos/US/aapl.png') == (data,'image/png')
    else:
        with pytest.raises(ValueError):
            await fetch_logo('https://eodhd.com/img/logos/US/aapl.png')


async def test_bar_budget_and_missing_previous_close():
    async def too_many(*args):
        return [{}]*10001, {}
    service = DayCharts(too_many, lambda s: {}, now=lambda: instant('2026-11-22T16:00:00Z'))
    assert (await service.batch(['AAPL']))['tiles'][0]['error_code'] == 'history_budget'
    async def no_previous(symbol, interval, *args):
        return ([{'date':'2026-11-20T14:30:00Z','close':101}] if interval == '1m' else []), {}
    service = DayCharts(no_previous, lambda s: {}, now=lambda: instant('2026-11-22T16:00:00Z'))
    tile = (await service.batch(['AAPL']))['tiles'][0]
    assert tile['price'] == 101 and tile['previous_close'] is None
    assert tile['change'] is None and tile['status'] == 'partial'


async def test_logo_coalesces_and_caches(monkeypatch):
    from app import day_charts
    calls = 0
    async def fetch(url):
        nonlocal calls
        calls += 1
        await asyncio.sleep(.001)
        return b'png', 'image/png'
    monkeypatch.setattr(day_charts, 'fetch_logo', fetch)
    service = DayCharts(None, lambda s: {'logo_url':'https://eodhd.com/img/logos/US/a.png'})
    a, b = await asyncio.gather(service.logo('AAPL'), service.logo('AAPL'))
    assert a == b
    await service.logo('AAPL')
    assert calls == 1

async def test_two_trading_days_skip_weekend_clip_overnight_and_isolate_cache():
    async def history(symbol, interval, start, end, provider):
        if interval == '1d':
            return [{'date':'2026-11-18','close':90},{'date':'2026-11-19','close':100}], {}
        return [{'date':'2026-11-19T14:30:00Z','close':95},
                {'date':'2026-11-19T22:00:00Z','close':999},
                {'date':'2026-11-20T14:30:00Z','close':101}], {}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T16:00:00Z'))
    t=(await service.batch(['AAPL'],days=2))['tiles'][0]
    assert [s['date'] for s in t['sessions']]==['2026-11-19','2026-11-20']
    assert [p['value'] for p in t['points']]==[95,101]
    assert t['chart_previous_close']==90
    assert [s['previous_close'] for s in t['sessions']]==[90,100]
    assert t['previous_close']==100 and t['change']==1
    one=(await service.batch(['AAPL']))['tiles'][0]
    assert len(one['points'])==1

async def test_closed_session_detail_has_real_ohlcv_and_calendar_bounds():
    calls=[]
    async def history(symbol,interval,start,end,provider):
        calls.append((symbol,interval,start,end,provider))
        return [{'date':'2026-11-20T14:29:00Z','open':1,'high':2,'low':1,'close':2,'volume':3},
                {'date':'2026-11-20T14:30:00Z','open':100,'high':103,'low':99,'close':102,'volume':5},
                {'date':'2026-11-20T14:31:00Z','open':102,'high':104,'low':101,'close':103,'volume':6},
                {'date':'2026-11-20T21:00:00Z','open':1,'high':2,'low':1,'close':2,'volume':3}],{}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T16:00:00Z'))
    result=await service.closed_session('AAPL','5m')
    assert result['mode']=='closed' and result['source']=='eodhd'
    assert result['session']['date']=='2026-11-20'
    assert len(result['bars'])==1
    assert result['bars'][0]['open']==100 and result['bars'][0]['close']==103
    assert result['bars'][0]['volume']==11
    assert calls==[('AAPL','1m','2026-11-20','2026-11-20','eodhd')]
    await service.closed_session('AAPL','5m');assert len(calls)==1

async def test_open_and_crypto_do_not_query_closed_history():
    async def history(*args):raise AssertionError('must not fetch provider')
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-23T16:00:00Z'))
    assert (await service.closed_session('AAPL','1m'))['mode']=='stream'
    assert (await service.closed_session('BTC-USD','1s'))['mode']=='stream'
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T16:00:00Z'))
    assert (await service.closed_session('AAPL','1s'))['error_code']=='subminute_history_unavailable'

async def test_closed_session_early_close_and_missing_ohlcv_are_not_invented():
    calls=[]
    async def history(symbol,interval,start,end,provider):
        calls.append((start,end))
        return [{'date':'2026-12-24T14:30:00Z','open':100,'high':103,'low':99,'close':102,'volume':5},
                {'date':'2026-12-24T14:31:00Z','open':100,'high':103,'low':99,'close':102},
                {'date':'2026-12-24T18:01:00Z','open':100,'high':103,'low':99,'close':102,'volume':5}],{}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-12-25T16:00:00Z'))
    result=await service.closed_session('AAPL','1m')
    assert calls==[('2026-12-24','2026-12-24')]
    assert result['session']['date']=='2026-12-24'
    assert len(result['bars'])==1 and result['partial']

async def test_crypto_uses_continuous_utc_days_on_weekends_and_daily_reference_closes():
    calls=[]
    async def history(symbol,interval,start,end,provider):
        calls.append((symbol,interval,start,end,provider))
        if interval=='1d':return [{'date':'2026-11-20','close':90000},{'date':'2026-11-21','close':91000}],{}
        return [{'date':'2026-11-21T00:00:00Z','close':90500},
                {'date':'2026-11-21T23:59:00Z','close':91000},
                {'date':'2026-11-22T00:00:00Z','close':91500},
                {'date':'2026-11-22T15:59:00Z','close':92000},
                {'date':'2026-11-22T16:01:00Z','close':99999}],{}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T16:00:00Z'))
    tile=(await service.batch(['BTC-USD'],days=2))['tiles'][0]
    assert tile['session']=={'date':'2026-11-22','timezone':'UTC','label':'Crypto UTC day','status':'open'}
    assert [s['date'] for s in tile['sessions']]==['2026-11-21','2026-11-22']
    assert [s['previous_close'] for s in tile['sessions']]==[90000,91000]
    assert len(tile['points'])==4 and tile['price']==92000
    assert tile['change']==1000 and tile['chart_previous_close']==90000
    assert calls==[('BTC-USD','1m','2026-11-20','2026-11-22','eodhd'),('BTC-USD','1d','2026-11-20','2026-11-21','eodhd')]

async def test_crypto_backfill_source_is_explicit():
    async def history(symbol, interval, *args):
        if interval == '1d':
            return [{'date':'2026-11-21','close':100}], {}
        return [{'date':'2026-11-22T00:00:00Z','close':101}], {'rows_from_ticks':1,'rows_from_coinbase':1}
    service = DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T00:01:00Z'))
    tile=(await service.batch(['BTC-USD']))['tiles'][0]
    assert tile['source']=='eodhd+kdb ticks+coinbase'
    assert tile['status']=='ok'

async def test_btc_detail_stream_includes_backfilled_utc_day_ohlcv():
    async def history(symbol,interval,start,end,provider):
        assert symbol=='BTC-USD' and interval=='1m' and start==end=='2026-11-22'
        return [dict(date=f'2026-11-22T00:0{i}:00Z',open=100+i,high=102+i,low=99+i,close=101+i,volume=2) for i in range(6)], {'rows_from_coinbase':4,'rows_from_ticks':2,'seam':'2026-11-22T00:01:30'}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T00:06:00Z'))
    x=await service.closed_session('BTC-USD','5m')
    assert x['mode']=='stream' and x['source']=='eodhd+kdb ticks+coinbase'
    assert x['session']['timezone']=='UTC' and len(x['bars'])==2
    assert x['bars'][0]['open']==100 and x['bars'][0]['close']==105 and x['bars'][0]['volume']==10
    assert x['live_from']=='2026-11-22T00:05:00Z'

@pytest.mark.parametrize('daily_failure', [False, True])
async def test_btc_missing_daily_baseline_uses_exact_previous_utc_minute(daily_failure):
    async def history(symbol, interval, start, end, provider):
        if interval == '1d':
            if daily_failure:
                raise RuntimeError('daily provider unavailable')
            return [], {}
        return [{'date':'2026-11-20T23:59:00Z','close':90000},
                {'date':'2026-11-21T00:00:00Z','close':90500},
                {'date':'2026-11-21T23:59:00Z','close':91000},
                {'date':'2026-11-22T15:59:00Z','close':92000}], {'rows_from_coinbase':4}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T16:00:00Z'))
    tile=(await service.batch(['BTC-USD'],days=2))['tiles'][0]
    assert tile['chart_previous_close']==90000
    assert tile['previous_close']==91000
    assert [s['previous_close'] for s in tile['sessions']]==[90000,91000]
    assert tile['change']==1000
    assert tile['points'][0]['time']=='2026-11-21T00:00:00Z'

async def test_btc_does_not_substitute_a_stale_minute_for_previous_close():
    async def history(symbol, interval, *args):
        if interval == '1d': return [], {}
        return [{'date':'2026-11-21T23:58:00Z','close':100},
                {'date':'2026-11-22T00:00:00Z','close':101}], {}
    service=DayCharts(history,lambda s:{},now=lambda:instant('2026-11-22T00:01:00Z'))
    tile=(await service.batch(['BTC-USD']))['tiles'][0]
    assert tile['chart_previous_close'] is None
    assert tile['previous_close'] is None
    assert tile['price']==101


@pytest.mark.parametrize(('when','current_history','expected_calls','expected_price'), [
    ('2026-12-04T16:00:30Z', [], 1, 102),
    ('2026-12-05T01:00:00Z', [], 1, 13),
    ('2026-12-04T16:00:00Z', [{'date':'2026-12-04T15:57:00Z','close':101}], 0, 101),
    ('2026-12-05T16:00:00Z', [], 0, None),
])
async def test_us_session_uses_recent_completed_minutes_only_if_history_has_no_session_bars(
    when, current_history, expected_calls, expected_price
):
    calls = []
    async def history(symbol, interval, *args):
        if interval == '1d':
            return [{'date':'2026-12-03','close':100}], {}
        return current_history, {}
    async def recent(symbol):
        calls.append(symbol)
        return [{'date':'2026-12-04T14:29:00Z','close':12},
                {'date':'2026-12-04T15:58:00Z','close':102},
                {'date':'2026-12-04T16:00:00Z','close':13}]
    service = DayCharts(history, lambda s: {}, now=lambda: instant(when), recent_us_minutes=recent)
    tile = (await service.batch(['AAPL']))['tiles'][0]
    assert len(calls) == expected_calls
    assert tile['price'] == expected_price
    assert tile['coverage']['bar_count'] == (2 if expected_price == 13 else int(expected_price is not None))
    if expected_calls:
        assert tile['source'] == 'eodhd real-time minute history'
        assert tile['previous_close'] == 100
        assert tile['status'] == 'partial'


@pytest.mark.parametrize('fallback', ['recent', 'stale', 'unavailable'])
def test_day_chart_route_preserves_archive_and_uses_only_current_session(monkeypatch, fallback):
    from app import main, gapfill, day_charts
    from fastapi.testclient import TestClient

    async def archive(symbol, interval, *args):
        if interval == '1d':
            return [{'date': '2026-12-03', 'close': 100}], {}
        return [{'date': '2026-12-03T20:59:00Z', 'close': 100}], {}

    async def recent(symbol, key):
        assert (symbol, key) == ('AAPL', 'fixture')
        if fallback == 'unavailable':
            raise RuntimeError('feed unavailable')
        stamp = '2026-12-04T15:59:00Z' if fallback == 'recent' else '2026-12-03T20:59:00Z'
        return [{'date': stamp, 'close': 102}]

    monkeypatch.delenv('OPENBB_API_AUTH', raising=False)
    monkeypatch.setattr(main, 'fetch_history', archive)
    monkeypatch.setattr(gapfill, 'recent_minutes', recent)
    async def metadata(*args):
        return {}
    monkeypatch.setattr(day_charts, 'provider_metadata', metadata)
    app = main.create_app(api_key='fixture')
    app.state.day_charts.now = lambda: instant('2026-12-04T16:00:30Z')
    response = TestClient(app).get('/day_charts', params={'symbol': 'AAPL', 'days': 2})
    assert response.status_code == 200
    tile = response.json()['tiles'][0]
    expected = [100, 102] if fallback == 'recent' else [100]
    assert [p['value'] for p in tile['points']] == expected
    assert tile['price'] == expected[-1]
    assert tile['source'] == ('eodhd+real-time minute history' if fallback == 'recent' else 'eodhd')


async def test_us_source_massive_labels_us_tiles_only():
    providers = []
    async def history(symbol, interval, start, end, provider):
        providers.append((symbol, provider))
        return ([{'date': '2026-12-03', 'close': 100}] if interval == '1d' else []), {}
    async def recent(symbol):
        return [{'date': '2026-12-04T15:58:00Z', 'close': 102}]
    service = DayCharts(history, lambda s: {}, now=lambda: instant('2026-12-04T16:00:30Z'),
                        recent_us_minutes=recent, us_source='massive')
    tiles = {t['symbol']: t for t in (await service.batch(['AAPL', 'BTC-USD']))['tiles']}
    assert tiles['AAPL']['source'] == 'massive real-time minute history'
    assert tiles['BTC-USD']['source'] == 'eodhd'
    assert {p for s, p in providers if s == 'AAPL'} == {'massive'}
    assert {p for s, p in providers if s == 'BTC-USD'} == {'eodhd'}
