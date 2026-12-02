from __future__ import annotations
 
import json
import sys
from pathlib import Path
 
import numpy as np
 
ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "lab3"
sys.path.insert(0, str(ROOT / "host"))
from fl_lab import fl_model_ref as ref  # noqa: E402
 
CONFIGS = {"k1": "k1", "k2": "k2", "k3": "k3", "k4": "k4", "k5": "k4", "k6": "k4"}
MODEL_BYTES = ref.N_BYTES
 
 
def jl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
 
 
def jf(p: Path) -> dict:
    return json.loads(p.read_text()) if p.exists() else {}
 
 
def rounds(d: Path) -> list[dict]:
    return sorted(jl(d / "rounds.jsonl"), key=lambda r: r["round"])
 
 
def final(d: Path):
    r = rounds(d)
    return r[-1] if r else None
 
 
def worst(rec: dict) -> tuple[float, int]:
    ca = rec["class_acc"]
    i = int(np.argmin(ca))
    return float(ca[i]), i
 
 
def first_reach(rows: list[dict], thr: float, unit: int) -> int | None:
    for r in rows:
        if r["acc"] >= thr:
            return r["round"] * unit
    return None
 
 
def epochs_per_round(d: Path) -> int:
    c = jf(d / "config.json")
    return int(c.get("local-epochs", c.get("epochs", 1)))
 
 
def board_ms(d: Path) -> dict | None:
    ms = [c["ms"] for c in jl(d / "clients.jsonl") if c["client"] == 0 and c["backend"] == "serial"]
    if not ms:
        return None
    return {"mean": float(np.mean(ms)), "max": float(np.max(ms)), "sum": float(np.sum(ms)), "rounds": len(ms)}
 
 
def fed_bytes(d: Path) -> int | None:
    bs = jf(d / "board_stats.json")
    if bs:
        return int(bs["w_rx_bytes"] + bs["w_tx_bytes"])
    r = rounds(d)
    return (len(r) - 1) * 2 * MODEL_BYTES if r else None
 
 
def collect() -> dict:
    out = {}
    for cfg, data in CONFIGS.items():
        base = RES / data
        F = RES / cfg / "F"
        C = base / "C"
        item = {"data": data}
        c_fin, f_fin = final(C), final(F)
        if c_fin is None or f_fin is None:
            out[cfg] = item
            continue
        thr = 0.95 * c_fin["acc"]
        e = epochs_per_round(F)
        item.update({"threshold": thr, "E": e, "R": len(rounds(F)) - 1})
        item["C"] = {"acc": c_fin["acc"], "worst": worst(c_fin),
                     "reach_epochs": first_reach(rounds(C), thr, 1)}
        item["F"] = {"acc": f_fin["acc"], "worst": worst(f_fin),
                     "reach_rounds": first_reach(rounds(F), thr, 1),
                     "bytes_node0": fed_bytes(F), "ms": board_ms(F)}
        item["F"]["reach_epochs"] = None if item["F"]["reach_rounds"] is None else item["F"]["reach_rounds"] * e
        locs = {}
        for pid in range(4):
            d = base / f"L{pid}"
            if pid == 0 and not d.exists():
                d = base / "L0-sim"
            fin = final(d)
            if fin is None:
                continue
            locs[pid] = {"acc": fin["acc"], "worst": worst(fin), "dir": d.name,
                         "reach_epochs": first_reach(rounds(d), thr, 3), "ms": board_ms(d)}
        item["L"] = locs
        if locs:
            item["L_mean"] = float(np.mean([v["acc"] for v in locs.values()]))
            item["F_minus_L"] = {k: (f_fin["acc"] - v["acc"]) * 100 for k, v in locs.items()}
            item["F_minus_L_mean"] = float(np.mean(list(item["F_minus_L"].values())))
        item["C_minus_F"] = (c_fin["acc"] - f_fin["acc"]) * 100
        cc = jf(C / "config.json")
        db = cc.get("data_bytes_by_node", [None])[0]
        item["C"]["bytes_node0"] = None if db is None else db + MODEL_BYTES
        item["C"]["raw_bytes"] = db
        out[cfg] = item
    return out
 
 
def fmt_reach(v, unit_label):
    return "не досягнуто" if v is None else f"{v} {unit_label}"
 
 
def tables(res: dict) -> str:
    lines = []
    k3 = res.get("k3", {})
    if "F" in k3 and 0 in k3.get("L", {}):
        C, F, L0 = k3["C"], k3["F"], k3["L"][0]
        lines += ["## Картка K3 (П1–П5)", "",
                  "| Метрика | Ц | Л (плата) | Ф |", "|-|-|-|-|",
                  f"| П1 точність на test.bin | {C['acc']:.3f} | {L0['acc']:.3f} | {F['acc']:.3f} |",
                  f"| П1 найгірший клас | {C['worst'][0]:.2f} (клас {C['worst'][1]}) | "
                  f"{L0['worst'][0]:.2f} (клас {L0['worst'][1]}) | {F['worst'][0]:.2f} (клас {F['worst'][1]}) |",
                  f"| П2 Ф − Л для плати, пунктів | — | — | {k3['F_minus_L'][0]:+.1f} |",
                  f"| П2 Ц − Ф, пунктів | — | — | {k3['C_minus_F']:.1f} |",
                  f"| П3 до 95 % від Ц ({k3['threshold']:.3f}) | {fmt_reach(C['reach_epochs'], 'епох')} | "
                  f"{fmt_reach(L0['reach_epochs'], 'епох')} | "
                  f"{fmt_reach(F['reach_rounds'], 'раундів')} ({fmt_reach(F['reach_epochs'], 'епох')}) |",
                  f"| П4 обмін вузла 0, Б | {C['bytes_node0']} | 0 | {F['bytes_node0']} |",
                  f"| П4 сирих даних залишило вузол 0, Б | {C['raw_bytes']} | 0 | 0 |"]
        fm, lm = F["ms"], L0["ms"]
        lines.append("| П5 навчання на платі, мс (середнє / max за раунд / усього) | 0 | "
                     + (f"{lm['mean']:.0f} / {lm['max']:.0f} / {lm['sum']:.0f}" if lm else "немає даних") + " | "
                     + (f"{fm['mean']:.0f} / {fm['max']:.0f} / {fm['sum']:.0f}" if fm else "немає даних") + " |")
        lines.append("")
    lines += ["## Зведена таблиця K1–K6", "",
              "| K | Ц | Л: плата / середнє | Ф | Ф − Л, плата | Ц − Ф | Раундів Ф до 95 % від Ц | Обмін вузла 0 у Ф, Б |",
              "|-|-|-|-|-|-|-|-|"]
    for cfg, it in res.items():
        if "F" not in it:
            lines.append(f"| {cfg.upper()} | немає даних | | | | | | |")
            continue
        k_has_l = 0 in it.get("L", {})
        l0 = f"{it['L'][0]['acc']:.3f}" if k_has_l else "—"
        lm = f"{it['L_mean']:.3f}" if "L_mean" in it else "—"
        d0 = f"{it['F_minus_L'][0]:+.1f}" if k_has_l else "—"
        lines.append(f"| {cfg.upper()} | {it['C']['acc']:.3f} | {l0} / {lm} | {it['F']['acc']:.3f} | {d0} | "
                     f"{it['C_minus_F']:.1f} | {fmt_reach(it['F']['reach_rounds'], '')} | {it['F']['bytes_node0']} |")
    lines.append("")
    return "\n".join(lines)
 
 
def plots(res: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
 
    k3 = res.get("k3", {})
    base = RES / "k3"
    if "F" in k3:
        fig, ax = plt.subplots(figsize=(7, 4))
        c = rounds(base / "C")
        ax.plot([r["round"] for r in c], [r["acc"] for r in c], label="Ц", color="tab:green")
        l0 = base / "L0"
        if not rounds(l0):
            l0 = base / "L0-sim"
        lr = rounds(l0)
        ax.plot([r["round"] * 3 for r in lr], [r["acc"] for r in lr], marker="o", label="Л, плата", color="tab:red")
        fr = rounds(RES / "k3" / "F")
        ax.plot([r["round"] * 3 for r in fr], [r["acc"] for r in fr], marker="s", label="Ф", color="tab:blue")
        ax.axhline(k3["threshold"], color="gray", linestyle=":", label="95 % від Ц")
        ax.set_xlabel("епох на кожен тренувальний семпл (бюджет 30)")
        ax.set_ylabel("точність на test.bin")
        ax.set_title("K3: точність під час навчання")
        ax.set_ylim(0, 1)
        ax.grid(alpha=.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(RES / "fig1_k3_curves.png", dpi=150)
        plt.close(fig)
 
        fig, ax = plt.subplots(figsize=(7, 4))
        w = 0.27
        xs = np.arange(10)
        ax.bar(xs - w, final(l0)["class_acc"], w, label="Л, плата", color="tab:red")
        ax.bar(xs, final(RES / "k3" / "F")["class_acc"], w, label="Ф", color="tab:blue")
        ax.bar(xs + w, final(base / "C")["class_acc"], w, label="Ц", color="tab:green")
        ax.set_xticks(xs)
        ax.set_xlabel("клас (цифра)")
        ax.set_ylabel("точність по класу на test.bin")
        ax.set_title("K3: точність по класах")
        ax.set_ylim(0, 1.18)
        hist0 = jf(RES / "skew.json").get("splits", {}).get("k3", {}).get("nodes", [{}])[0].get("hist", [])
        for i, h in enumerate(hist0):
            if h == 0:
                ax.text(i - w, 0.02, "немає\nу плати", ha="center", fontsize=7, color="tab:red")
        ax.legend(ncol=3, loc="upper center")
        ax.grid(alpha=.3, axis="y")
        fig.tight_layout()
        fig.savefig(RES / "fig3_k3_classes.png", dpi=150)
        plt.close(fig)
 
    skew = jf(RES / "skew.json").get("splits", {})
    ks = [k for k in ("k1", "k2", "k3", "k4") if "F" in res.get(k, {}) and k in skew]
    if ks:
        tv = [skew[k]["mean_tvd"] for k in ks]
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.plot(range(len(ks)), [res[k]["C"]["acc"] for k in ks], marker="o", label="Ц", color="tab:green")
        ax.plot(range(len(ks)), [res[k]["F"]["acc"] for k in ks], marker="s", label="Ф", color="tab:blue")
        if all("L_mean" in res[k] for k in ks):
            ax.plot(range(len(ks)), [res[k]["L_mean"] for k in ks], marker="^", label="Л, середнє", color="tab:orange")
        if all(0 in res[k].get("L", {}) for k in ks):
            ax.plot(range(len(ks)), [res[k]["L"][0]["acc"] for k in ks], marker="v", label="Л, плата", color="tab:red")
        ax.set_xticks(range(len(ks)))
        ax.set_xticklabels([f"{k.upper()}\nTVD {t:.2f}" for k, t in zip(ks, tv)])
        ax.set_ylabel("точність на test.bin")
        ax.set_title("Підсумкова точність залежно від перекосу даних")
        ax.set_ylim(0.3, 1.0)
        ax.grid(alpha=.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(RES / "fig2_skew.png", dpi=150)
        plt.close(fig)
 
        if all(0 in res[k].get("L", {}) for k in ks):
            fig, ax = plt.subplots(figsize=(7, 4))
            w = 0.27
            xs = np.arange(len(ks))
            ax.bar(xs - w, [res[k]["F_minus_L"][0] for k in ks], w, label="Ф − Л, плата", color="tab:red")
            ax.bar(xs, [res[k]["F_minus_L_mean"] for k in ks], w, label="Ф − Л, середнє", color="tab:orange")
            ax.bar(xs + w, [res[k]["C_minus_F"] for k in ks], w, label="Ц − Ф", color="tab:gray")
            ax.set_xticks(xs)
            ax.set_xticklabels([f"{k.upper()}\nTVD {t:.2f}" for k, t in zip(ks, tv)])
            ax.set_ylabel("пунктів точності")
            ax.set_title("Ефект і ціна федеративного навчання")
            ax.legend()
            ax.grid(alpha=.3, axis="y")
            fig.tight_layout()
            fig.savefig(RES / "fig5_effect_cost.png", dpi=150)
            plt.close(fig)
 
    k456 = [k for k in ("k4", "k5", "k6") if "F" in res.get(k, {})]
    if k456:
        fig, ax = plt.subplots(figsize=(7.5, 4.2))
        colors = {"k4": "tab:blue", "k5": "tab:orange", "k6": "tab:red"}
        xs_all = []
        for k in k456:
            it = res[k]
            x, y = it["F"]["bytes_node0"], it["F"]["acc"]
            xs_all.append(x)
            ax.scatter(x, y, s=70, color=colors[k], label=f"Ф, {k.upper()}: E={it['E']}, R={it['R']}")
            ax.annotate(f"{y:.3f}", (x, y), textcoords="offset points", xytext=(6, 6), fontsize=8)
        c = res["k4"].get("C") if "k4" in res else None
        if c and c.get("bytes_node0"):
            xs_all.append(c["bytes_node0"])
            ax.scatter(c["bytes_node0"], c["acc"], marker="*", s=170, color="tab:green", label="Ц: дані вузла 0 + модель")
            ax.annotate(f"{c['acc']:.3f}", (c["bytes_node0"], c["acc"]), textcoords="offset points", xytext=(8, -3), fontsize=8)
        l0 = res["k4"].get("L", {}).get(0) if "k4" in res else None
        if l0:
            ax.text(0.02, 0.45, f"Л: 0 Б, точність плати {l0['acc']:.3f} (поза шкалою)", transform=ax.transAxes, fontsize=8, color="gray")
        ax.set_xscale("log")
        ax.set_xlim(min(xs_all) * 0.6, max(xs_all) * 1.8)
        ticks = [t for t in (10000, 20000, 30000, 50000, 100000, 200000, 300000) if min(xs_all) * 0.6 <= t <= max(xs_all) * 1.8]
        ax.set_xticks(ticks)
        ax.set_xticklabels([f"{t:,}".replace(",", " ") for t in ticks])
        ax.minorticks_off()
        ax.set_xlabel("байтів, переданих вузлом 0 і йому, за все навчання (лог. шкала)")
        ax.set_ylabel("точність на test.bin")
        ax.set_title("K4–K6: точність і обмін даними вузла 0")
        ax.grid(alpha=.3)
        ax.legend(loc="lower right", fontsize=8)
        fig.tight_layout()
        fig.savefig(RES / "fig4_comm.png", dpi=150)
        plt.close(fig)
 
 
def main() -> int:
    res = collect()
    (RES / "summary.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    md = tables(res)
    (RES / "tables.md").write_text(md)
    print(md)
    plots(res)
    print("Графіки: ", ", ".join(sorted(p.name for p in RES.glob("fig*.png"))))
    return 0
 
 
if __name__ == "__main__":
    raise SystemExit(main())
