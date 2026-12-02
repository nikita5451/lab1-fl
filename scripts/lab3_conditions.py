from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "lab3"
INIT_CRC = "f8692cac"


def jl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def main(names: list[str]) -> int:
    test_sha = hashlib.sha256((ROOT / "data" / "test.bin").read_bytes()).hexdigest()
    print(f"SHA-256 test.bin: {test_sha}")
    bad = 0
    print(f"\n{'прогін':<14} {'CRC0':<9} {'E×R':<8} {'lr':<5} {'batch':<6} {'train у вузлах/Ц':<28} статус")
    for name in names:
        base = RES / name
        for d in sorted(p for p in base.iterdir() if p.is_dir()):
            cfg = json.loads((d / "config.json").read_text()) if (d / "config.json").exists() else {}
            rows = sorted(jl(d / "rounds.jsonl"), key=lambda r: r["round"])
            crc0 = rows[0].get("weights_crc", "?") if rows else "?"
            if cfg.get("approach") == "central":
                budget = f"1×{cfg['epochs']}"
                trn = f"Ц={cfg['n_train']} ({'+'.join(map(str, cfg['n_train_by_node']))})"
                e_total = cfg["epochs"]
                lr, batch = cfg["lr"], cfg["batch"]
            else:
                e = int(cfg.get("local-epochs", cfg.get("epochs", 0)))
                r = int(cfg.get("num-rounds", cfg.get("rounds", 0)))
                budget = f"{r}×{e}"
                e_total = r * e
                lr, batch = cfg.get("lr", "?"), cfg.get("batch", "?")
                first = [c for c in jl(d / "clients.jsonl") if c["round"] == 1]
                ns = [c["n"] for c in sorted(first, key=lambda c: c["client"])]
                trn = "+".join(map(str, ns)) + f"={sum(ns)}" if ns else "?"
            ok = crc0 == INIT_CRC and e_total == 30 and str(lr) == "0.3" and str(batch) == "16"
            if not ok:
                bad += 1
            print(f"{name + '/' + d.name:<14} {crc0:<9} {budget:<8} {lr!s:<5} {batch!s:<6} {trn:<28} {'ok' if ok else 'ПЕРЕВІРТЕ'}")
        c = jl(base / "C" / "rounds.jsonl")
        cc = json.loads((base / "C" / "config.json").read_text()) if (base / "C" / "config.json").exists() else None
        f = jl(RES / name / "F" / "clients.jsonl")
        if cc and f:
            tot = sum(x["n"] for x in f if x["round"] == 1)
            same = tot == cc["n_train"]
            bad += not same
            print(f"  тренувальні семпли: Ц {cc['n_train']} проти суми у Ф {tot}: {'збігається' if same else 'НЕ ЗБІГАЄТЬСЯ'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["k1", "k2", "k3", "k4"]))
