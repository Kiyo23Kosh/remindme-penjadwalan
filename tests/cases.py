"""Kasus uji batas yang dijalankan identik pada ScanScheduler dan HeapScheduler.

Satuan waktu: detik. D = tenggat. Langkah: ("cycle", now[, gagal]), ("edit", id, kwargs),
("done", id, bool), ("delete", id), ("restart",).
Keluaran tiap siklus: daftar percobaan kirim [(task_id, jam_jatuh_tempo, berhasil)].
"""
from scheduling import HOUR, HeapScheduler, ScanScheduler, Task

T0 = 1_800_000_000  # kelipatan 60 detik
D = T0 + 100 * HOUR
FULL = (72, 24, 3)


def run_case(cls, tasks, steps):
    """Jalankan satu kasus; kembalikan (keluaran per siklus, penjadwal akhir)."""
    sched = cls([Task(*t) if not isinstance(t, Task) else t.copy() for t in tasks])
    if isinstance(sched, HeapScheduler):
        sched.build()
    out = []
    for step in steps:
        kind = step[0]
        if kind == "cycle":
            now, fail = step[1], (step[2] if len(step) > 2 else False)
            attempts = []

            def send(tid, due, _now, _a=attempts, _f=fail):
                ok = not _f
                _a.append((tid, due, ok))
                return ok

            sched.cycle(now, send)
            out.append(attempts)
        elif kind == "edit":
            sched.edit(step[1], **step[2])
        elif kind == "done":
            sched.set_done(step[1], step[2])
        elif kind == "delete":
            sched.delete(step[1])
        elif kind == "restart":  # proses mati lalu hidup lagi: struktur dibangun ulang dari data
            new = cls([t.copy() for t in sched.tasks.values()])
            new.history = {k: dict(v) for k, v in sched.history.items()}
            if isinstance(new, HeapScheduler):
                new.build()
            sched = new
    return out, sched


def task(hours=FULL, deadline=D, done=False):
    return (1, deadline, hours, done)


CASES = [
    # (nama, tugas, langkah, keluaran yang diharapkan)
    ("1 detik sebelum ambang H-3", [task()], [("cycle", D - 72 * HOUR - 1)], [[]]),
    ("tepat pada ambang H-3", [task()], [("cycle", D - 72 * HOUR)], [[(1, (72,), True)]]),
    ("1 detik setelah ambang H-3", [task()], [("cycle", D - 72 * HOUR + 1)], [[(1, (72,), True)]]),
    ("tepat pada tenggat", [task()], [("cycle", D)], [[]]),
    ("1 detik sebelum tenggat", [task()], [("cycle", D - 1)], [[(1, (3, 24, 72), True)]]),
    ("subset tahap {24}", [task(hours=(24,))],
     [("cycle", D - 25 * HOUR), ("cycle", D - 24 * HOUR), ("cycle", D - 23 * HOUR)],
     [[], [(1, (24,), True)], []]),
    ("tugas selesai lalu dibatalkan", [task()],
     [("done", 1, True), ("cycle", D - HOUR), ("done", 1, False), ("cycle", D - HOUR + 60)],
     [[], [(1, (3, 24, 72), True)]]),
    ("tenggat diubah setelah terkirim", [task()],
     [("cycle", D - 3 * HOUR), ("edit", 1, {"deadline": D + 100 * HOUR}),
      ("cycle", D - 3 * HOUR + 60), ("cycle", D + 28 * HOUR)],
     [[(1, (3, 24, 72), True)], [], [(1, (72,), True)]]),
    ("kegagalan lalu coba lagi", [task()],
     [("cycle", D - 3 * HOUR, True), ("cycle", D - 3 * HOUR + 60), ("cycle", D - 3 * HOUR + 120)],
     [[(1, (3, 24, 72), False)], [(1, (3, 24, 72), True)], []]),
    ("restart proses di tengah jadwal", [task()],
     [("cycle", D - 24 * HOUR), ("restart",), ("cycle", D - 3 * HOUR)],
     [[(1, (24, 72), True)], [(1, (3,), True)]]),
    ("event usang karena pilihan tahap diubah", [task()],
     [("edit", 1, {"hours": (3,)}), ("cycle", D - 24 * HOUR), ("cycle", D - 3 * HOUR)],
     [[], [(1, (3,), True)]]),
    ("tugas dihapus sebelum jatuh tempo", [task()],
     [("delete", 1), ("cycle", D - 3 * HOUR)], [[]]),
]
