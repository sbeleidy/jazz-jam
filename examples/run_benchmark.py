"""Run the multi-skill role-rotation anti-overfitting benchmark and save JSON data for GitHub Pages."""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from jazz_retico.training import TrainConfig, run_overfitting_benchmark


def main():
    cfg = TrainConfig(episodes=60, bars_per_episode=8, eval_episodes=12, seed=42)
    results = run_overfitting_benchmark(cfg)

    data_dir = os.path.join(_ROOT, "site", "data")
    os.makedirs(data_dir, exist_ok=True)
    out_path = os.path.join(data_dir, "benchmark_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Saved benchmark results -> {out_path}\n")
    print(f"{'Regime':<26} | {'In-Dist':>8} | {'OOD Sit-In':>10} | {'Gap':>7} | {'FwdRecov':>8} | {'CompLift':>8} | {'HardViol':>8}")
    print("-" * 92)
    for name, reg in results["regimes"].items():
        id_s = reg["in_dist_eval"]
        ood_s = reg["ood_sitin_eval"]
        print(
            f"{name:<26} | {id_s['composite_score']:8.3f} | {ood_s['composite_score']:10.3f} | "
            f"{reg['generalization_gap']:+7.3f} | {ood_s['forward_recovery_rate']:7.1%} | "
            f"{ood_s['comping_lift']:8.3f} | {ood_s['hard_violations']:8d}"
        )


if __name__ == "__main__":
    main()
