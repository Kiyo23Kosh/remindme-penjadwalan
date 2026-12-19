"""Pengujian algoritma penjadwalan: kasus batas, invarian, dan uji pembeda acak (scan vs heap)."""
import random
import unittest

from scheduling import HOUR, HeapScheduler, ScanScheduler, Task
from tests.cases import CASES, D, FULL, run_case


class BoundaryTest(unittest.TestCase):
    def test_kasus_batas_identik_dan_sesuai_harapan(self):
        for name, tasks, steps, expected in CASES:
            with self.subTest(name):
                scan, _ = run_case(ScanScheduler, tasks, steps)
                heap, _ = run_case(HeapScheduler, tasks, steps)
                self.assertEqual(scan, expected, "scan")
                self.assertEqual(heap, expected, "heap")

    def test_event_usang_dibuang_dan_dihitung(self):
        _, sched = run_case(
            HeapScheduler,
            [Task(1, D, FULL)],
            [("edit", 1, {"hours": (3,)}), ("cycle", D - 24 * HOUR)],
        )
        self.assertEqual(sched.stale_popped, 2)  # event 72 dan 24 versi lama


class InvariantTest(unittest.TestCase):
    """Invarian I1-I3 (naskah, bagian Correctness) diperiksa pada urutan operasi acak."""

    def test_invarian_pada_urutan_acak(self):
        rng = random.Random(7)
        for _ in range(60):
            s = HeapScheduler()
            for i in range(8):
                s.add(Task(i, D + rng.randint(1, 120) * 3600, rng.sample(FULL, rng.randint(1, 3))))
            s.build()
            now = D - 130 * HOUR
            sent_before = {}
            for _step in range(40):
                now += rng.choice((0, 1, 59, 60, 3600, 6 * 3600))
                attempts = []

                def send(tid, due, n, _a=attempts):
                    _a.append((tid, due))
                    return rng.random() > 0.2

                before = {k: set(v) for k, v in s.history.items()}
                s.cycle(now, send)
                self.assertTrue(s.heap_ok())  # H1: akar heap adalah minimum
                ids = [a[0] for a in attempts]
                self.assertEqual(len(ids), len(set(ids)))  # I2: <=1 percobaan per tugas per siklus
                for tid, due in attempts:
                    t = s.tasks[tid]
                    self.assertFalse(t.done)  # I1: hanya yang eligible
                    self.assertLess(now, t.deadline)
                    for h in due:
                        self.assertGreaterEqual(now, t.deadline - h * HOUR)
                        self.assertNotIn(h, before.get(tid, set()))  # I3: tidak diulang


def fails(seed, tid, now):
    """Kegagalan kirim deterministik (~25%), bergantung pada seed, tugas, dan menit."""
    return ((seed * 1_000_003 + tid * 7919 + int(now) // 60) % 100) < 25


def differential(seed, scan_cls=ScanScheduler, heap_cls=HeapScheduler, steps=60):
    """Jalankan satu urutan operasi acak pada scan dan heap; kembalikan jumlah siklus.

    Melempar AssertionError bila keluaran per siklus atau riwayat berbeda.
    """
    rng = random.Random(seed)
    scan, heap = scan_cls(), heap_cls()
    heap.build()
    now = D - 140 * HOUR
    ids, next_id, cycles = [], 1, 0

    def both(fn):
        for s in (scan, heap):
            fn(s)

    def add():
        nonlocal next_id
        tid, dl = next_id, now + rng.randint(1, 100 * 60) * 60
        hours = rng.sample(FULL, rng.randint(1, 3))
        both(lambda s: s.add(Task(tid, dl, hours)))
        ids.append(tid)
        next_id += 1

    def cycle():
        nonlocal cycles
        out = []
        for s in (scan, heap):
            attempts = []

            def send(tid, due, n, _a=attempts):
                ok = not fails(seed, tid, n)
                _a.append((tid, due, ok))
                return ok

            s.cycle(now, send)
            out.append(sorted(attempts))
        assert out[0] == out[1], f"seed={seed} now={now}: scan={out[0]} heap={out[1]}"
        assert scan.history == heap.history, f"seed={seed}: riwayat berbeda"
        assert heap.heap_ok()
        cycles += 1

    for _ in range(rng.randint(2, 6)):
        add()
    for _ in range(steps):
        r = rng.random()
        if r < 0.25:
            now += rng.choice((0, 1, 30, 59, 60, 61, 600, 3600, 6 * 3600, 20 * 3600))
            cycle()
        elif r < 0.45 and ids:  # lompat ke sekitar ambang H atau tenggat (uji batas)
            t = scan.tasks.get(rng.choice(ids))
            if t is not None:
                now = max(now, t.deadline - rng.choice(FULL + (0,)) * HOUR + rng.choice((-1, 0, 1)))
                cycle()
        elif r < 0.58 and ids:
            tid = rng.choice(ids)
            if tid in scan.tasks:
                dl = scan.tasks[tid].deadline + rng.randint(-20, 150) * 3600 + rng.randint(0, 59) * 60
                both(lambda s: s.edit(tid, deadline=dl))
        elif r < 0.66 and ids:
            tid = rng.choice(ids)
            if tid in scan.tasks:
                hours = rng.sample(FULL, rng.randint(1, 3))
                both(lambda s: s.edit(tid, hours=hours))
        elif r < 0.78 and ids:
            tid = rng.choice(ids)
            if tid in scan.tasks:
                flag = not scan.tasks[tid].done
                both(lambda s: s.set_done(tid, flag))
        elif r < 0.84 and ids:
            tid = rng.choice(ids)
            ids.remove(tid)
            both(lambda s: s.delete(tid))
        else:
            add()
    return cycles


class DifferentialTest(unittest.TestCase):
    """Keluaran scan dan heap harus identik pada setiap siklus dan riwayat akhir."""

    def test_pembeda_acak(self):
        total = sum(differential(seed) for seed in range(400))
        self.assertGreater(total, 5000)


if __name__ == "__main__":
    unittest.main()


class BuildTest(unittest.TestCase):
    def test_build_dengan_now_menyaring_kedaluwarsa_dan_setara_scan(self):
        rng = random.Random(3)
        now = D
        tasks = [Task(i, now + rng.randint(-50, 150) * 3600, rng.sample(FULL, rng.randint(1, 3)), rng.random() < 0.1)
                 for i in range(1, 400)]
        scan, heap = ScanScheduler([x.copy() for x in tasks]), HeapScheduler([x.copy() for x in tasks])
        n_naive = HeapScheduler([x.copy() for x in tasks]).build()
        n_filtered = heap.build(now)
        self.assertLess(n_filtered, n_naive)  # event kedaluwarsa tidak ikut
        out = []
        for s in (scan, heap):
            box = []
            s.cycle(now, lambda tid, due, n, _b=box: _b.append((tid, due)) or True)
            out.append(sorted(box))
        self.assertEqual(out[0], out[1])
        self.assertEqual(heap.stale_popped, 0)


class CoverageGapTest(unittest.TestCase):
    def test_build_melewati_tugas_selesai(self):
        s = HeapScheduler([Task(1, D, FULL, done=True), Task(2, D, (3,))])
        self.assertEqual(s.build(), 1)  # hanya event tugas 2

    def test_edit_saat_kirim_membatalkan_pencatatan(self):
        s = HeapScheduler([Task(1, D, FULL)])
        s.build()

        def send(tid, due, now):
            s.edit(1, deadline=D + 500 * HOUR)  # jadwal berubah selama pengiriman
            return True

        self.assertEqual(s.cycle(D - HOUR, send), 0)  # tidak dihitung terkirim
        self.assertEqual(s.history.get(1), None)  # tahap jadwal lama tidak dicatat
        self.assertFalse(s.commit(99, 0, []))  # tugas tak dikenal

    def test_event_milik_tugas_terhapus_dibuang(self):
        s = HeapScheduler([Task(1, D, FULL)])
        s.build()
        s.delete(1)
        self.assertEqual(s.collect(D - HOUR), [])
        self.assertEqual(s.stale_popped, 3)
