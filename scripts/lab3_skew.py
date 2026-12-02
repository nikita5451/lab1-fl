from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from fl_lab import fl_model_ref as ref  # noqa: E402
from fl_lab.fedlib import split_like_device  # noqa: E402


def load(path: Path):
    return ref.parse_data_file(path.read_bytes())


def main(names: list[str]) -> int:
    summary = {}
    hashes = {}
    for name in names:
        d = ROOT / "data" / name
        shards = [load(d / f"data_{i}.bin") for i in range(4)]
        hists = [np.bincount(y, minlength=10) for _, y in shards]
        total = sum(hists) / sum(hists).sum()
        hashes[name] = hashlib.sha256((d / "test.bin").read_bytes()).hexdigest()
        rows = []
        print(f"\n{name}")
        print(f"{'вузол':>6} {'семплів':>8} {'train':>6} {'val':>5} {'класів':>7} {'TVD':>6} {'байтів':>8}")
        for i, h in enumerate(hists):
            n = int(h.sum())
            tr, va = split_like_device(n)
            tvd = float(0.5 * np.abs(h / h.sum() - total).sum())
            size = (d / f"data_{i}.bin").stat().st_size
            rows.append({"node": i, "n": n, "train": len(tr), "val": len(va),
                         "classes": int((h > 0).sum()), "tvd": tvd, "bytes": size,
                         "hist": h.tolist()})
            print(f"{i:>6} {n:>8} {len(tr):>6} {len(va):>5} {int((h > 0).sum()):>7} {tvd:>6.2f} {size:>8}")
        mean_tvd = float(np.mean([r["tvd"] for r in rows]))
        print(f"середній TVD = {mean_tvd:.2f}")
        summary[name] = {"nodes": rows, "mean_tvd": mean_tvd}
    print("\nSHA-256 test.bin:")
    for name, h in hashes.items():
        print(f"  {name}: {h}")
    root_test = hashlib.sha256((ROOT / "data" / "test.bin").read_bytes()).hexdigest()
    same = len(set(hashes.values()) | {root_test}) == 1
    print(f"  data/test.bin: {root_test}")
    print("test.bin однаковий в усіх каталогах" if same else "ПОМИЛКА: test.bin різний")
    out = ROOT / "results" / "lab3"
    out.mkdir(parents=True, exist_ok=True)
    (out / "skew.json").write_text(json.dumps({"splits": summary, "test_sha256": root_test,
                                               "test_identical": same}, indent=2))
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["k1", "k2", "k3", "k4"]))
