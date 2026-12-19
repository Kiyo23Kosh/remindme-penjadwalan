"""Benchmark lapis 1: algoritma murni dalam memori (tanpa SQL, tanpa SMTP).

CSV: algorithm, N, due_ratio, seed, repetition, phase, elapsed_ns, event_count, memory_bytes, edit_ratio, heap_len
"""
import argparse, csv, gc, os, random, sys, time, tracemalloc
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from benchmarks.gen import BASE, NOW, dataset  # noqa: E402
from scheduling import HeapScheduler, ScanScheduler, Task  # noqa: E402

SEED0 = 20261219
WARMUP = 3
FIELDS = ["algorithm", "N", "due_ratio", "seed", "repetition", "phase", "elapsed_ns", "event_count",
          "memory_bytes", "edit_ratio", "heap_len"]


def make(cls, data):
    return cls([Task(i, d, h, done) for i, d, h, done in data])


class Sender:
    def __init__(self):
        self.messages = 0
        self.events = 0

    def __call__(self, tid, due, now):
        self.messages += 1
        self.events += len(due)
        return True


def timed(fn):
    gc.collect(); gc.disable()
    t = time.perf_counter_ns()
    r = fn()
    e = time.perf_counter_ns() - t
    gc.enable()
    return e, r


def run_cycle_config(n, rho, reps, writer):
    for rep in range(-WARMUP, reps):
        seed = SEED0 + rep
        data, due_events, due_tasks = dataset(n, rho, seed)
        order = ("scan", "heap") if rep % 2 == 0 else ("heap", "scan")
        for algo in order:
            sched = make(ScanScheduler if algo == "scan" else HeapScheduler, data)
            if algo == "heap":
                e_build, heap_len = timed(lambda: sched.build(NOW))
                if rep >= 0:
                    writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=seed, repetition=rep, phase="build",
                                         elapsed_ns=e_build, event_count=heap_len, memory_bytes="", edit_ratio=0, heap_len=heap_len))
            send = Sender()
            e_cycle, _ = timed(lambda: sched.cycle(NOW, send))
            if rep >= 0:
                assert send.events == due_events and send.messages == due_tasks, (algo, send.events, due_events)
                writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=seed, repetition=rep, phase="cycle",
                                     elapsed_ns=e_cycle, event_count=send.events, memory_bytes="", edit_ratio=0,
                                     heap_len=len(sched.heap) if algo == "heap" else ""))
    # memori (satu pengukuran deterministik, tracemalloc; terpisah dari pengukuran waktu)
    data, due_events, _ = dataset(n, rho, SEED0)
    for algo in ("scan", "heap"):
        sched = make(ScanScheduler if algo == "scan" else HeapScheduler, data)
        gc.collect(); tracemalloc.start(); tracemalloc.reset_peak()
        base = tracemalloc.get_traced_memory()[0]
        if algo == "heap":
            sched.build(NOW)
            writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=SEED0, repetition=0, phase="memory_build",
                                 elapsed_ns="", event_count=len(sched.heap), memory_bytes=tracemalloc.get_traced_memory()[1] - base,
                                 edit_ratio=0, heap_len=len(sched.heap)))
        tracemalloc.reset_peak(); base = tracemalloc.get_traced_memory()[0]
        sched.cycle(NOW, Sender())
        writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=SEED0, repetition=0, phase="memory_cycle",
                             elapsed_ns="", event_count=due_events, memory_bytes=tracemalloc.get_traced_memory()[1] - base,
                             edit_ratio=0, heap_len=""))
        tracemalloc.stop()


def run_update_config(n, mu, reps, writer, rho=0.01):
    """Terapkan mu*N operasi (setengah ubah tenggat ke masa depan, setengah hapus), lalu satu siklus."""
    for rep in range(-WARMUP, reps):
        seed = SEED0 + rep
        data, _, _ = dataset(n, rho, seed)
        rng = random.Random(seed ^ 0x5EED)
        ids = rng.sample(range(1, n + 1), round(mu * n))
        ops = []
        for k, tid in enumerate(ids):
            if k % 2 == 0:
                ops.append(("edit", tid, NOW + 73 * 3600 + 60 + rng.randint(0, 30 * 24 * 60) * 60))
            else:
                ops.append(("delete", tid, 0))
        order = ("scan", "heap") if rep % 2 == 0 else ("heap", "scan")
        for algo in order:
            sched = make(ScanScheduler if algo == "scan" else HeapScheduler, data)
            if algo == "heap":
                sched.build(NOW)

            def apply():
                for kind, tid, dl in ops:
                    if kind == "edit":
                        if tid in sched.tasks:
                            sched.edit(tid, deadline=dl)
                    else:
                        sched.delete(tid)

            e_upd, _ = timed(apply)
            hl_after_update = len(sched.heap) if algo == "heap" else ""
            send = Sender()
            e_cycle, _ = timed(lambda: sched.cycle(NOW, send))
            if rep >= 0:
                for phase, e, hl in (("update", e_upd, hl_after_update),
                                     ("cycle_after_update", e_cycle, len(sched.heap) if algo == "heap" else "")):
                    writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=seed, repetition=rep, phase=phase,
                                         elapsed_ns=e, event_count=getattr(sched, "stale_popped", "") if phase != "update" else len(ops),
                                         memory_bytes="", edit_ratio=mu, heap_len=hl))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["cycle", "update"], required=True)
    ap.add_argument("--n", type=int, nargs="+", required=True)
    ap.add_argument("--rho", type=float, nargs="+", default=[0.0, 0.01, 0.5, 1.0])
    ap.add_argument("--mu", type=float, nargs="+", default=[0.01, 0.10, 0.50])
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--out", default="results/l1_raw.csv")
    a = ap.parse_args()
    new = not os.path.exists(a.out)
    with open(a.out, "a", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        if new:
            w.writeheader()
        for n in a.n:
            t0 = time.time()
            for x in (a.rho if a.mode == "cycle" else a.mu):
                (run_cycle_config if a.mode == "cycle" else run_update_config)(n, x, a.reps, w)
                fh.flush()
            print(f"N={n} mode={a.mode} selesai dalam {time.time()-t0:.1f}s", flush=True)
