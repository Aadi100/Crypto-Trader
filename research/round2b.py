import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from research.round2 import variant
from agent.data import synthetic_ohlcv
from agent.evaluate import TEST_SEEDS, TRAIN_SEEDS, evaluate

V = {
  "fresh cross + 50/200": {"strategies__trend__cross_window": 6, "strategies__trend__fast": 50, "strategies__trend__slow": 200},
  "fresh cross + cooldown 24": {"strategies__trend__cross_window": 6, "entry__cooldown_bars": 24},
  "fresh cross + momentum 168h 5%": {"strategies__trend__cross_window": 6, "strategies__momentum__enabled": True,
        "strategies__momentum__lookback": 168, "strategies__momentum__threshold": 0.05},
  "fresh cross, wider stop 3.5 ATR": {"strategies__trend__cross_window": 6, "strategies__trend__atr_mult": 3.5},
}
if __name__ == "__main__":
    data = {s: synthetic_ohlcv(n=8760, seed=s) for s in TRAIN_SEEDS}
    out = {}
    for n, ch in V.items():
        out[n] = evaluate(variant(**ch), TRAIN_SEEDS, datasets=data)
        print(n, json.dumps(out[n], default=float), flush=True)
    json.dump(out, open("research/round2b_train.json", "w"), indent=2, default=float)
