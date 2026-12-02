from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from fl_lab import fl_model_ref as ref  # noqa: E402
from fl_lab.fedlib import VirtualClient, load_path, split_like_device  # noqa: E402
from fl_lab.serverlib import class_accuracy  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))


def evaluate(arrays, xt, yt, rnd, extra=None):
    loss, acc = ref.Model(arrays).evaluate(xt, yt)
    rec = {"round": rnd, "acc": acc, "loss": loss,
           "class_acc": class_accuracy(arrays, xt, yt),
           "weights_crc": f"{ref.crc32(ref.pack(arrays)):08x}"}
    rec.update(extra or {})
    return rec


def run_central(shards, xt, yt, args, out: Path, meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    xs, ys = [], []
    for x, y in shards:
        tr, _ = split_like_device(len(y))
        xs.append(ref.normalize(x[tr]))
        ys.append(y[tr].astype(np.int64))
    X, Y = np.concatenate(xs), np.concatenate(ys)
    m = ref.Model(seed=args.seed)
    rows = [evaluate(m.get(), xt, yt, 0)]
    for epoch in range(args.budget):
        m.fit(X, Y, epochs=1, lr=args.lr, batch=args.batch, seed=args.seed + epoch)
        rows.append(evaluate(m.get(), xt, yt, epoch + 1))
    write_jsonl(out / "rounds.jsonl", rows)
    (out / "final_weights.bin").write_bytes(ref.pack(m.get()))
    node_bytes = [(ROOT / "data" / args.data / f"data_{i}.bin").stat().st_size for i in range(len(shards))]
    cfg = dict(meta, approach="central", epochs=args.budget, n_train=int(len(Y)),
               n_train_by_node=[int(len(a)) for a in ys], data_bytes_by_node=node_bytes,
               model_bytes=ref.N_BYTES)
    (out / "config.json").write_text(json.dumps(cfg, indent=2, sort_keys=True))
    print(f"Ц: {len(Y)} тренувальних семплів, {args.budget} епох, точність {rows[-1]['acc']:.4f}")


def run_local(pid, path, xt, yt, args, out: Path, meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    vc = VirtualClient(ROOT, path=path)
    arrays = ref.init_weights(args.seed)
    rows = [evaluate(arrays, xt, yt, 0)]
    clients = []
    for rnd in range(1, args.rounds + 1):
        seed = args.seed + 1000 * rnd + 100 * pid
        arrays, m = vc.train(arrays, args.epochs, args.lr, args.batch, seed)
        clients.append({"round": rnd, "client": pid, "backend": vc.backend, **m})
        rows.append(evaluate(arrays, xt, yt, rnd))
    write_jsonl(out / "rounds.jsonl", rows)
    write_jsonl(out / "clients.jsonl", clients)
    (out / "final_weights.bin").write_bytes(ref.pack(arrays))
    cfg = dict(meta, approach="local", node=pid, rounds=args.rounds, epochs=args.epochs,
               n_train=clients[0]["n"], n_total=clients[0]["n_total"])
    (out / "config.json").write_text(json.dumps(cfg, indent=2, sort_keys=True))
    print(f"Л вузол {pid}: {clients[0]['n']} семплів, точність {rows[-1]['acc']:.4f}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--nodes", type=int, nargs="*", default=[1, 2, 3])
    ap.add_argument("--no-central", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--lr", type=float, default=0.3)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--budget", type=int, default=30)
    args = ap.parse_args()
    if args.epochs * args.rounds != args.budget:
        print("ПОМИЛКА: rounds x epochs має дорівнювати budget")
        return 1

    ddir = ROOT / "data" / args.data
    test_path = ROOT / "data" / "test.bin"
    if sha(test_path) != sha(ddir / "test.bin"):
        print("ПОМИЛКА: test.bin у data/ і у каталозі розбиття різні")
        return 1
    xt_raw, yt_raw = load_path(test_path)
    xt, yt = ref.normalize(xt_raw), yt_raw.astype(np.int64)
    init_crc = f"{ref.crc32(ref.pack(ref.init_weights(args.seed))):08x}"
    meta = {"data": args.data, "seed": args.seed, "lr": args.lr, "batch": args.batch,
            "init_crc": init_crc, "test_sha256": sha(test_path)}
    print(f"CRC початкових ваг: {init_crc}, SHA-256 test.bin: {meta['test_sha256'][:16]}...")

    out = Path(args.out)
    shards = [load_path(ddir / f"data_{i}.bin") for i in range(4)]
    if not args.no_central:
        run_central(shards, xt, yt, args, out / "C", meta)
    for pid in args.nodes:
        name = "L0-sim" if pid == 0 else f"L{pid}"
        run_local(pid, ddir / f"data_{pid}.bin", xt, yt, args, out / name, meta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
