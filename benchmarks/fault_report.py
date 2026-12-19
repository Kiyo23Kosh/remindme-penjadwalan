"""Laporan eksperimen kegagalan dan trace kasus batas -> results/*.csv (angka di naskah berasal dari sini)."""
import csv, logging, multiprocessing, os, sys, tempfile, time
from datetime import timedelta
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reminder  # noqa: E402
from heap_reminder import SqlHeapScheduler  # noqa: E402
from scheduling import HeapScheduler, ScanScheduler  # noqa: E402
from tests.cases import CASES, run_case  # noqa: E402
from tests.sqlsim import dump_history, make_db, sql_add, sql_edit  # noqa: E402
from tests.test_sql import T0, _worker  # noqa: E402

logging.disable(logging.CRITICAL)

# 1. trace kasus batas: keluaran scan, heap, dan harapan
with open("results/trace_boundary.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["kasus", "keluaran_scan", "keluaran_heap", "identik", "sesuai_harapan"])
    for name, tasks, steps, expected in CASES:
        a, _ = run_case(ScanScheduler, tasks, steps)
        b, _ = run_case(HeapScheduler, tasks, steps)
        w.writerow([name, a, b, a == b, a == expected == b])
        print(f"{name:45s} identik={a == b} sesuai={a == expected}")

# 2. dua proses pekerja (baseline), 20 tugas jatuh tempo, 10 percobaan
rows = []
for trial in range(10):
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder:
        path, log = Path(folder) / "w.db", Path(folder) / "log.txt"
        make_db(path)
        for i in range(1, 21):
            sql_add(path, i, T0 + timedelta(hours=2), (3,))
        start = time.time() + 0.5
        ps = [multiprocessing.get_context("fork").Process(target=_worker, args=(path, str(log), start, "scan")) for _ in range(2)]
        [p.start() for p in ps]; [p.join() for p in ps]
        lines = log.read_text().splitlines()
        rows.append((trial, len(lines), len(set(lines))))
with open("results/two_workers.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["trial", "emails_sent", "distinct_tasks"]); w.writerows(rows)
tot = [r[1] for r in rows]
print("dua pekerja: email terkirim per percobaan", tot, "-> rata-rata", sum(tot) / len(tot), "untuk 20 tugas")

# 3. edit saat pengiriman dan gagal-catat (ringkasan perilaku)
def edit_during_send(kind):
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder:
        path = Path(folder) / "e.db"
        make_db(path)
        sql_add(path, 1, T0 + timedelta(hours=2), (72, 24, 3))
        heap = None
        if kind == "heap":
            heap = SqlHeapScheduler(path); heap.load(T0)

        def send(*a):
            sql_edit(path, 1, deadline_dt=T0 + timedelta(hours=200))
            if heap:
                heap.refresh_task(1)

        (reminder.check_reminders(path, now=T0, send=send) if kind == "scan" else heap.check(now=T0, send=send))
        # setelah edit: berapa tahap jadwal baru yang akan diingatkan pada T0+130 jam?
        box = []
        t = T0 + timedelta(hours=129)
        (reminder.check_reminders(path, now=t, send=lambda *a: box.append(a)) if kind == "scan"
         else heap.check(now=t, send=lambda *a: box.append(a)))
        return len(dump_history(path)) - len(box), len(box)

for kind in ("scan", "heap"):
    stale, sent_after = edit_during_send(kind)
    print(f"edit saat kirim [{kind}]: email jadwal baru pada +129 jam = {sent_after} (seharusnya 1; 72 jam sebelum tenggat baru)")
