"""Round 2 experiments: cut over-trading and add a momentum strategy.
Judge on TRAIN seeds, then confirm the chosen variant on unseen TEST seeds."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.config import load_config
from agent.data import synthetic_ohlcv
from agent.evaluate import TEST_SEEDS, TRAIN_SEEDS, evaluate


def variant(**changes):
    c = load_config(None)
    for path, v in changes.items():
        node = c
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = v
    return c


VARIANTS = {
    "v1 baseline": {},
    "cooldown 12": {"entry__cooldown_bars": 12},
    "trend fresh cross (6 bars)": {"strategies__trend__cross_window": 6},
    "trend 50/200": {"strategies__trend__fast": 50, "strategies__trend__slow": 200},
    "momentum only (72h, 3%)": {"strategies__momentum__enabled": True,
                                "strategies__trend__enabled": False},
    "momentum 168h 5%": {"strategies__momentum__enabled": True, "strategies__trend__enabled": False,
                         "strategies__momentum__lookback": 168, "strategies__momentum__threshold": 0.05},
    "trend+momentum, cooldown 12": {"strategies__momentum__enabled": True, "entry__cooldown_bars": 12},
    "momentum 168h 5% + cooldown 24": {"strategies__momentum__enabled": True,
                                       "strategies__trend__enabled": False,
                                       "strategies__momentum__lookback": 168,
                                       "strategies__momentum__threshold": 0.05,
                                       "entry__cooldown_bars": 24},
}

if __name__ == "__main__":
    data = {s: synthetic_ohlcv(n=8760, seed=s) for s in TRAIN_SEEDS + TEST_SEEDS}
    out = {}
    for name, ch in VARIANTS.items():
        c = variant(**ch)
        out[name] = {"train": evaluate(c, TRAIN_SEEDS, datasets=data)}
        print(name, json.dumps(out[name]["train"], default=float), flush=True)
    json.dump(out, open("research/round2_train.json", "w"), indent=2, default=float)
