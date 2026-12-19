"""Ringkasan statistik dan grafik (error bar = simpangan baku) dari CSV mentah di results/."""
import csv, collections, statistics as st, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = "Liberation Serif"
plt.rcParams["font.size"] = 9

def load(path):
    return list(csv.DictReader(open(path)))

def stats(v):
    v = sorted(v)
    p95 = v[min(len(v) - 1, int(0.95 * len(v)))]
    return dict(n=len(v), mean=st.mean(v), median=st.median(v), sd=st.stdev(v) if len(v) > 1 else 0.0, min=v[0], max=v[-1], p95=p95)

def summarize(rows, keyf, out):
    g = collections.defaultdict(list)
    for r in rows:
        if r["elapsed_ns"] != "":
            g[keyf(r)].append(float(r["elapsed_ns"]) / 1e6)  # ms
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["algorithm", "N", "due_ratio", "edit_ratio", "phase", "reps", "mean_ms", "median_ms", "sd_ms", "min_ms", "max_ms", "p95_ms"])
        for k in sorted(g):
            s = stats(g[k])
            w.writerow(list(k) + [s["n"]] + [round(s[x], 4) for x in ("mean", "median", "sd", "min", "max", "p95")])
    return {k: stats(v) for k, v in g.items()}

def key(r):
    return (r["algorithm"], int(r["N"]), float(r["due_ratio"]), float(r["edit_ratio"] or 0), r["phase"])

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    L1 = summarize(load("results/l1_raw.csv"), key, "results/summary_l1.csv")
    L2 = summarize(load("results/l2_raw.csv"), key, "results/summary_l2.csv")
    NS = (100, 1000, 10000, 100000)
    RHOS = (0.0, 0.01, 0.5, 1.0)

    def panel(ax, S, phase, rho, label=True):
        for algo, color, mk in (("scan", "#1f77b4", "o"), ("heap", "#d62728", "s")):
            xs = [n for n in NS if (algo, n, rho, 0.0, phase) in S]
            ys = [S[(algo, n, rho, 0.0, phase)]["mean"] for n in xs]
            es = [S[(algo, n, rho, 0.0, phase)]["sd"] for n in xs]
            ax.errorbar(xs, ys, yerr=es, color=color, marker=mk, ms=4, lw=1.2, capsize=2.5, label=algo)
        ax.set_xscale("log"); ax.set_yscale("log"); ax.grid(alpha=0.3, which="both", lw=0.4)
        ax.set_title(f"ρ = {int(rho*100)}%", fontsize=9)

    # Gambar: siklus lapis 1 (4 panel)
    fig, axes = plt.subplots(1, 4, figsize=(7.4, 2.5), sharey=True)
    for ax, rho in zip(axes, RHOS):
        panel(ax, L1, "cycle", rho); ax.set_xlabel("N (tugas)")
    axes[0].set_ylabel("waktu satu siklus (ms)"); axes[0].legend(fontsize=7, frameon=False)
    plt.tight_layout(); plt.savefig("results/fig_l1_cycle.png", dpi=220); plt.close()

    # Gambar: siklus end-to-end SQL
    fig, axes = plt.subplots(1, 4, figsize=(7.4, 2.5), sharey=True)
    for ax, rho in zip(axes, RHOS):
        panel(ax, L2, "cycle", rho); ax.set_xlabel("N (tugas)")
    axes[0].set_ylabel("waktu satu siklus (ms)"); axes[0].legend(fontsize=7, frameon=False)
    plt.tight_layout(); plt.savefig("results/fig_l2_cycle.png", dpi=220); plt.close()

    # ringkasan teks yang dipakai naskah
    print("== L1 cycle mean(ms)  [sd]   scan | heap | rasio scan/heap")
    for rho in RHOS:
        for n in NS:
            a, b = L1[("scan", n, rho, 0.0, "cycle")], L1[("heap", n, rho, 0.0, "cycle")]
            print(f"rho={rho:<4} N={n:<6} scan {a['mean']:9.3f} [{a['sd']:.3f}] | heap {b['mean']:9.3f} [{b['sd']:.3f}] | {a['mean']/b['mean']:.2f}")
    print("== L1 build heap")
    for n in NS:
        for rho in (0.0, 1.0):
            b = L1[("heap", n, rho, 0.0, "build")]; print(f"N={n} rho={rho} build mean {b['mean']:.3f} sd {b['sd']:.3f} med {b['median']:.3f} min {b['min']:.3f} max {b['max']:.3f} p95 {b['p95']:.3f}")
    print("== L2 init/cycle/idle")
    for phase in ("init", "cycle", "cycle_idle"):
        for rho in RHOS:
            for n in NS:
                for algo in ("scan", "heap"):
                    k = (algo, n, rho, 0.0, phase)
                    if k in L2:
                        s = L2[k]; print(f"{phase:10s} rho={rho:<4} N={n:<6} {algo} mean {s['mean']:10.3f} sd {s['sd']:8.3f} reps {s['n']}")
    print("== update")
    for mu in (0.01, 0.10, 0.50):
        for n in (1000, 10000, 100000):
            for ph in ("update", "cycle_after_update"):
                for algo in ("scan", "heap"):
                    k = (algo, n, 0.01, mu, ph)
                    if k in L1:
                        s = L1[k]; print(f"mu={mu} N={n} {ph:18s} {algo} mean {s['mean']:9.3f} sd {s['sd']:.3f}")


def crossover_figure():
    g = collections.defaultdict(list)
    for r in load("results/l1_raw.csv"):
        if r["phase"] == "cycle":
            g[(r["algorithm"], int(r["N"]), float(r["due_ratio"]))].append(float(r["elapsed_ns"]) / 1e6)
    rhos = (0.0, 0.01, 0.05, 0.10, 0.20, 0.5, 1.0)
    fig, ax = plt.subplots(figsize=(3.6, 2.6))
    for n, c, m in ((1000, "#2ca02c", "^"), (10000, "#1f77b4", "o"), (100000, "#d62728", "s")):
        xs = [100 * r if r else 0.3 for r in rhos]
        ys = [st.mean(g[("scan", n, r)]) / st.mean(g[("heap", n, r)]) for r in rhos]
        ax.plot(xs, ys, marker=m, ms=4, lw=1.2, color=c, label=f"N = {n:,}".replace(",", "."))
    ax.axhline(1, color="k", lw=0.8, ls="--")
    ax.set_xscale("log"); ax.set_yscale("log"); ax.grid(alpha=0.3, which="both", lw=0.4)
    ax.set_xticks([0.3, 1, 5, 20, 100]); ax.set_xticklabels(["0", "1", "5", "20", "100"])
    ax.set_xlabel("proporsi tugas aktif jatuh tempo, ρ (%)"); ax.set_ylabel("waktu scan / waktu heap")
    ax.text(0.4, 1.12, "heap lebih cepat ↑", fontsize=7); ax.text(0.4, 0.82, "scan lebih cepat ↓", fontsize=7, va="top")
    ax.legend(fontsize=7, frameon=False, loc="upper right")
    plt.tight_layout(); plt.savefig("results/fig_crossover.png", dpi=220); plt.close()


if __name__ == "__main__":
    crossover_figure()
