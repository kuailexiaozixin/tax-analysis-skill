import sys, time
sys.path.insert(0, '.')
from scripts.fetch import fast_http as FH, pacing as PC
for i in range(10):
    t = time.monotonic()
    g, f = FH.fetch_law_status('增值税', {})
    dt = time.monotonic() - t
    print(f'r{i+1}: {dt:.2f}s groups={{{", ".join(f"{k}:{len(v)}" for k,v in g.items())}}} failed={f} flk_cd={PC.cooldown_left("flk"):.1f}')
