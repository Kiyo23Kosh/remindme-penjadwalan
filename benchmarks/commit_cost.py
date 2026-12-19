"""Mikrobenchmark: biaya satu commit SQLite (satu commit per tugas, seperti check_reminders)."""
import csv, os, sqlite3, statistics, sys, tempfile, time

rows = []
for label, folder in (("disk (/tmp)", tempfile.gettempdir()), ("tmpfs (/dev/shm)", "/dev/shm")):
    for rep in range(30):
        path = os.path.join(folder, f"commit_{os.getpid()}.db")
        c = sqlite3.connect(path)
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("CREATE TABLE t(a INT, b INT, PRIMARY KEY(a,b))")
        c.commit()
        t = time.perf_counter_ns()
        for i in range(200):
            with c:
                c.execute("INSERT INTO t VALUES (?,1)", (i,))
        per = (time.perf_counter_ns() - t) / 200
        rows.append((label, rep, per))
        c.close(); os.remove(path)
os.makedirs("results", exist_ok=True)
with open("results/commit_cost.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["medium", "repetition", "ns_per_commit"]); w.writerows(rows)
for label in ("disk (/tmp)", "tmpfs (/dev/shm)"):
    v = [r[2] / 1e6 for r in rows if r[0] == label]
    print(f"{label:18s} mean={statistics.mean(v):.3f} ms  median={statistics.median(v):.3f}  sd={statistics.stdev(v):.3f}  min={min(v):.3f}  max={max(v):.3f}")
