import sys, time, requests, concurrent.futures
sys.path.insert(0, '.')
from scripts.fetch import fast_http as FH, pacing as PC
from scripts.core import config as C

kw = '增值税'
print('=== 1) chinatax 7 labels x 5 rounds (raw HTTP, no pacing) ===')
for rnd in range(5):
    t0 = time.monotonic()
    def one(lb):
        t = time.monotonic()
        try:
            r = requests.get(FH.FAST_LAW_SOURCES['chinatax'],
                             params=FH._params_for_chinatax(kw, lb, {}),
                             headers=FH._HEADERS, timeout=2.0)
            j = r.json()
            n = len(((j.get('searchResultAll') or {}).get('searchTotal') or []))
            return lb, f'{r.status_code}/{n}行', round(time.monotonic()-t, 2), ''
        except Exception as e:
            return lb, 'ERR', round(time.monotonic()-t, 2), f'{type(e).__name__}: {str(e)[:80]}'
    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as p:
        res = list(p.map(one, FH.CHINATAX_LABELS))
    print(f'round {rnd+1} total={time.monotonic()-t0:.2f}s', [(x[0], x[1], x[2]) for x in res])
    for x in res:
        if x[3]: print('   ', x[0], x[3])

print('=== 2) flk POST x 3 rounds ===')
for rnd in range(3):
    t = time.monotonic()
    try:
        r = requests.post(FH.FAST_LAW_SOURCES['flk'], json=FH._flk_body(kw, {}),
                          headers={**FH._HEADERS, 'Referer': 'https://flk.npc.gov.cn/'}, timeout=2.0)
        j = r.json()
        print(f'round {rnd+1}: {r.status_code} rows={len(j.get("rows") or [])} dt={time.monotonic()-t:.2f}s')
    except Exception as e:
        print(f'round {rnd+1}: ERR {type(e).__name__}: {str(e)[:100]} dt={time.monotonic()-t:.2f}s')

print('=== 3) ctaxnews GET x 3 rounds ===')
for rnd in range(3):
    t = time.monotonic()
    try:
        r = requests.get(FH.FAST_LAW_SOURCES['ctaxnews'], params={'keyword': kw}, headers=FH._HEADERS, timeout=2.0)
        j = r.json()
        print(f'round {rnd+1}: {r.status_code} rows={len(j.get("article") or [])} dt={time.monotonic()-t:.2f}s')
    except Exception as e:
        print(f'round {rnd+1}: ERR {type(e).__name__}: {str(e)[:100]} dt={time.monotonic()-t:.2f}s')
