"""Benchmark lapis 2: end-to-end dengan SQLite (pengiriman email disimulasikan fungsi kosong).

Membandingkan reminder.check_reminders (baseline) dan heap_reminder.SqlHeapScheduler pada snapshot
database yang identik. Database berada di tmpfs (/dev/shm) agar yang terukur adalah biaya CPU+SQL, bukan
latensi fsync disk; biaya commit disk diukur terpisah (benchmarks/commit_cost.py).
"""
import argparse, csv, gc, os, shutil, sys, tempfile, time
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import reminder  # noqa: E402
from benchmarks.gen import NOW, dataset  # noqa: E402
from benchmarks.bench_l1 import SEED0  # noqa: E402
from heap_reminder import SqlHeapScheduler  # noqa: E402
from tests.sqlsim import dump_history  # noqa: E402

UNIX0 = datetime(1970, 1, 1)
NOW_DT = UNIX0 + timedelta(seconds=NOW)
WARMUP = 2
FIELDS = ["algorithm", "N", "due_ratio", "seed", "repetition", "phase", "elapsed_ns", "event_count",
          "memory_bytes", "edit_ratio", "heap_len"]
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()


def build_db(path, data, users=50):
    db.init_db(path)
    conn = db.connect(path)
    with conn:
        conn.executemany("INSERT INTO users(id,name,email,password_hash) VALUES (?,?,?,?)",
                         [(u, f"U{u}", f"u{u}@contoh.id", "x") for u in range(1, users + 1)])
        conn.executemany(
            "INSERT INTO tasks(id,user_id,title,course,notes,deadline,reminders,done) VALUES (?,?,?,?,?,?,?,?)",
            [(i, i % users + 1, f"T{i}", "MK", "", (UNIX0 + timedelta(seconds=d)).strftime(reminder.FORMAT),
              ",".join(map(str, h)), int(done)) for i, d, h, done in data])
    conn.close()


class Counter:
    def __init__(self):
        self.n = 0

    def __call__(self, to, subject, body):
        self.n += 1


def timed(fn):
    gc.collect(); gc.disable()
    t = time.perf_counter_ns(); r = fn(); e = time.perf_counter_ns() - t
    gc.enable()
    return e, r


def run(n, rho, reps, writer, workdir):
    for rep in range(-WARMUP, reps):
        seed = SEED0 + rep
        data, due_events, due_tasks = dataset(n, rho, seed)
        tmpl = os.path.join(workdir, "tmpl.db")
        if os.path.exists(tmpl):
            os.remove(tmpl)
        build_db(tmpl, data)
        histories = {}
        for algo in (("scan", "heap") if rep % 2 == 0 else ("heap", "scan")):
            path = os.path.join(workdir, f"{algo}.db")
            shutil.copyfile(tmpl, path)
            rows = []
            if algo == "scan":
                c1, c2 = Counter(), Counter()
                e1, _ = timed(lambda: reminder.check_reminders(path, now=NOW_DT, send=c1))
                e2, _ = timed(lambda: reminder.check_reminders(path, now=NOW_DT, send=c2))
                rows += [("cycle", e1, c1.n), ("cycle_idle", e2, c2.n)]
            else:
                sched = SqlHeapScheduler(path)
                ei, ev = timed(lambda: sched.load(NOW_DT))
                c1, c2 = Counter(), Counter()
                e1, _ = timed(lambda: sched.check(now=NOW_DT, send=c1))
                e2, _ = timed(lambda: sched.check(now=NOW_DT, send=c2))
                rows += [("init", ei, ev), ("cycle", e1, c1.n), ("cycle_idle", e2, c2.n)]
            assert c1.n == due_tasks and c2.n == 0, (algo, c1.n, due_tasks, c2.n)
            histories[algo] = dump_history(path)
            if rep >= 0:
                for phase, e, cnt in rows:
                    writer.writerow(dict(algorithm=algo, N=n, due_ratio=rho, seed=seed, repetition=rep, phase=phase,
                                         elapsed_ns=e, event_count=cnt, memory_bytes="", edit_ratio=0, heap_len=""))
        assert histories["scan"] == histories["heap"], "riwayat akhir berbeda"
        assert len(histories["scan"]) == due_events


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, nargs="+", required=True)
    ap.add_argument("--rho", type=float, nargs="+", default=[0.0, 0.01, 0.5, 1.0])
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--out", default="results/l2_raw.csv")
    a = ap.parse_args()
    new = not os.path.exists(a.out)
    workdir = tempfile.mkdtemp(dir=TMP)
    try:
        with open(a.out, "a", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS)
            if new:
                w.writeheader()
            for n in a.n:
                for rho in a.rho:
                    t0 = time.time()
                    run(n, rho, a.reps, w, workdir)
                    fh.flush()
                    print(f"N={n} rho={rho} reps={a.reps}: {time.time()-t0:.1f}s", flush=True)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
