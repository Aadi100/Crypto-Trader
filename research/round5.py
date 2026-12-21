"""Round 5: does re-tuning every 3 months on the last year beat fixed settings?
Two years of demo candles per data set; the second year is never seen when tuning."""
import json, os, statistics as st, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.config import load_config
from agent.data import resample, synthetic_ohlcv
from agent.evaluate import TEST_SEEDS, TRAIN_SEEDS
from agent.tuner import walk_forward

YEAR, QUARTER = 2190, 540   # 4h candles


def one(a):
    seed, fixed = a
    df = resample(synthetic_ohlcv(n=17520, seed=seed), "4h")
    r, dd, ch = walk_forward(df, load_config(None), YEAR, QUARTER, fixed=fixed)
    return seed, fixed, r, dd, ch


if __name__ == "__main__":
    seeds = TEST_SEEDS if (len(sys.argv) > 1 and sys.argv[1] == "test") else TRAIN_SEEDS
    with Pool(4) as p:
        res = p.map(one, [(s, f) for s in seeds for f in (True, False)])
    out = {}
    for f, name in ((True, "fixed v5 settings"), (False, "re-tuned every 3 months")):
        rows = [r for r in res if r[1] == f]
        out[name] = {"median_return_pct": st.median(r[2] for r in rows), "worst_return_pct": min(r[2] for r in rows),
                     "median_max_dd_pct": st.median(r[3] for r in rows),
                     "profitable": f"{sum(r[2] > 0 for r in rows)} of {len(rows)}"}
        print(name, json.dumps(out[name]))
    picks = [json.dumps(c) for r in res if not r[1] for c in r[4]]
    print("most common picks:", sorted({p: picks.count(p) for p in picks}.items(), key=lambda kv: -kv[1])[:3])
    json.dump(out, open(f"research/round5_{'test' if seeds == TEST_SEEDS else 'train'}.json", "w"), indent=2)
