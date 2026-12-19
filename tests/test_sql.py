"""Uji pembeda tingkat SQL (reminder.check_reminders vs SqlHeapScheduler) dan uji kegagalan."""
import logging
import multiprocessing
import os
import random
import tempfile
import threading
import unittest
import zlib
from datetime import datetime, timedelta
from pathlib import Path

import db
import reminder
from heap_reminder import SqlHeapScheduler
from tests.sqlsim import (dump_history, make_db, sql_add, sql_delete, sql_edit, sql_toggle)

T0 = datetime(2026, 12, 19, 8, 0)


def crc_fail(seed, subject, now):
    return (zlib.crc32(subject.encode()) + seed * 31 + int(now.timestamp()) // 60) % 100 < 25


class SqlDifferentialTest(unittest.TestCase):
    def one(self, seed, steps=30):
        rng = random.Random(seed)
        with tempfile.TemporaryDirectory() as folder:
            pa, pb = Path(folder) / "a.db", Path(folder) / "b.db"
            for p in (pa, pb):
                make_db(p)
            heap = SqlHeapScheduler(pb)
            now = T0
            ids, nxt, cycles = [], 1, 0
            heap.load(now)

            def add():
                nonlocal nxt
                dl = now + timedelta(minutes=rng.randint(1, 100 * 60))
                hrs = sorted(rng.sample((72, 24, 3), rng.randint(1, 3)), reverse=True)
                for p in (pa, pb):
                    sql_add(p, nxt, dl, hrs)
                heap.refresh_task(nxt)
                ids.append(nxt)
                nxt += 1

            def cycle():
                nonlocal cycles
                got = []
                for which in "ab":
                    box = []

                    def send(to, subject, body, _b=box):
                        if crc_fail(seed, subject, now):
                            raise OSError("gagal")
                        _b.append((to, subject, body))

                    if which == "a":
                        reminder.check_reminders(pa, now=now, send=send)
                    else:
                        heap.check(now=now, send=send)
                    got.append(sorted(box))
                self.assertEqual(got[0], got[1], f"seed={seed} now={now}")
                self.assertEqual(dump_history(pa), dump_history(pb), f"seed={seed} riwayat")
                cycles += 1

            for _ in range(rng.randint(2, 5)):
                add()
            for _ in range(steps):
                r = rng.random()
                if r < 0.35:
                    now += timedelta(seconds=rng.choice((0, 1, 59, 60, 3600, 6 * 3600, 20 * 3600)))
                    cycle()
                elif r < 0.50 and ids:
                    tid = rng.choice(ids)
                    new_deadline = now + timedelta(minutes=rng.randint(1, 120 * 60))
                    for p in (pa, pb):
                        sql_edit(p, tid, deadline_dt=new_deadline)
                    heap.refresh_task(tid)
                elif r < 0.60 and ids:
                    tid = rng.choice(ids)
                    hrs = sorted(rng.sample((72, 24, 3), rng.randint(1, 3)), reverse=True)
                    for p in (pa, pb):
                        sql_edit(p, tid, hours=hrs)
                    heap.refresh_task(tid)
                elif r < 0.72 and ids:
                    tid = rng.choice(ids)
                    for p in (pa, pb):
                        sql_toggle(p, tid)
                    heap.refresh_task(tid)
                elif r < 0.78 and ids:
                    tid = rng.choice(ids)
                    ids.remove(tid)
                    for p in (pa, pb):
                        sql_delete(p, tid)
                    heap.refresh_task(tid)
                else:
                    add()
            return cycles

    def test_pembeda_acak_sql(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        total = sum(self.one(seed) for seed in range(120))
        self.assertGreater(total, 800)


class FaultTest(unittest.TestCase):
    """Uji kegagalan yang diminta reviewer: crash sebelum commit, restart, edit saat kirim, dua pekerja."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "f.db"
        make_db(self.path)
        sql_add(self.path, 1, T0 + timedelta(hours=2), (72, 24, 3))
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def _block_inserts(self, on):
        conn = db.connect(self.path)
        with conn:
            if on:
                conn.execute(
                    "CREATE TRIGGER blok BEFORE INSERT ON sent_reminders "
                    "BEGIN SELECT RAISE(ABORT, 'disk penuh'); END")
            else:
                conn.execute("DROP TRIGGER blok")
        conn.close()

    def _runner(self, kind):
        if kind == "scan":
            return lambda now, send: reminder.check_reminders(self.path, now=now, send=send)
        heap = SqlHeapScheduler(self.path)
        heap.load(T0)
        return lambda now, send: heap.check(now=now, send=send)

    def test_gagal_catat_setelah_smtp_sukses_menghasilkan_duplikat(self):
        """SMTP sukses, pencatatan gagal -> email terkirim lagi pada siklus berikut (at-least-once)."""
        for kind in ("scan", "heap"):
            with self.subTest(kind):
                conn = db.connect(self.path)
                with conn:
                    conn.execute("DELETE FROM sent_reminders")
                conn.close()
                run = self._runner(kind)
                box = []
                self._block_inserts(True)
                run(T0, lambda *a: box.append(a))
                self._block_inserts(False)
                run(T0 + timedelta(seconds=60), lambda *a: box.append(a))
                self.assertEqual(len(box), 2)  # duplikat terdokumentasi, bukan exactly-once
                self.assertEqual(len(dump_history(self.path)), 3)

    def test_restart_tidak_mengirim_ulang_tahap_tercatat(self):
        box = []
        heap1 = SqlHeapScheduler(self.path)
        heap1.load(T0)
        heap1.check(now=T0, send=lambda *a: box.append(a))
        heap2 = SqlHeapScheduler(self.path)  # proses baru
        heap2.load(T0 + timedelta(seconds=60))
        heap2.check(now=T0 + timedelta(seconds=60), send=lambda *a: box.append(a))
        self.assertEqual(len(box), 1)
        # baseline membaca riwayat dari database pada setiap siklus
        reminder.check_reminders(self.path, now=T0 + timedelta(seconds=120), send=lambda *a: box.append(a))
        self.assertEqual(len(box), 1)

    def test_edit_saat_pengiriman(self):
        """Tenggat diubah ketika email sedang dikirim."""
        results = {}
        for kind in ("scan", "heap"):
            conn = db.connect(self.path)
            with conn:
                conn.execute("DELETE FROM sent_reminders")
                conn.execute("UPDATE tasks SET deadline=?, reminders='72,24,3' WHERE id=1",
                             ((T0 + timedelta(hours=2)).strftime(reminder.FORMAT),))
            conn.close()
            if kind == "heap":
                heap = SqlHeapScheduler(self.path)
                heap.load(T0)

            def send_and_edit(*_a):
                sql_edit(self.path, 1, deadline_dt=T0 + timedelta(hours=200))
                if kind == "heap":
                    heap.refresh_task(1)

            if kind == "scan":
                reminder.check_reminders(self.path, now=T0, send=send_and_edit)
            else:
                heap.check(now=T0, send=send_and_edit)
            results[kind] = dump_history(self.path)
        # baseline mencatat tahap jadwal lama pada jadwal baru (celah balapan); heap tidak
        self.assertEqual(len(results["scan"]), 3)
        self.assertEqual(results["heap"], [])

    def test_perubahan_tidak_mengganggu_tugas_lain_saat_gagal(self):
        sql_add(self.path, 2, T0 + timedelta(hours=2), (3,))
        box = []

        def send(to, subject, body):
            if "T1" in subject:
                raise OSError("gagal")
            box.append(subject)

        reminder.check_reminders(self.path, now=T0, send=send)
        self.assertEqual(len(box), 1)  # tugas 2 tetap terkirim


def _worker(path, log_path, start_at, kind):
    import time
    time.sleep(max(0, start_at - time.time()))
    def send(to, subject, body):
        time.sleep(0.02)
        with open(log_path, "a") as f:
            f.write(subject + "\n")
    logging.disable(logging.CRITICAL)
    reminder.check_reminders(path, now=T0, send=send)


class TwoWorkersTest(unittest.TestCase):
    def test_dua_proses_pekerja_menghasilkan_duplikat(self):
        import time
        with tempfile.TemporaryDirectory() as folder:
            path, log = Path(folder) / "w.db", Path(folder) / "log.txt"
            make_db(path)
            for i in range(1, 21):
                sql_add(path, i, T0 + timedelta(hours=2), (3,))
            start = time.time() + 1.0
            procs = [multiprocessing.get_context("fork").Process(target=_worker, args=(path, str(log), start, "scan")) for _ in range(2)]
            [p.start() for p in procs]
            [p.join() for p in procs]
            lines = log.read_text().splitlines()
            self.assertGreater(len(lines), 20)  # duplikat: dua pekerja tidak didukung
            self.assertEqual(len(set(lines)), 20)


if __name__ == "__main__":
    unittest.main()


class StaleRowTest(unittest.TestCase):
    def test_tugas_dihapus_tanpa_refresh_dilewati(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.db"
            make_db(path)
            sql_add(path, 1, T0 + timedelta(hours=2), (3,))
            heap = SqlHeapScheduler(path)
            heap.load(T0)
            sql_delete(path, 1)  # lupa memanggil refresh_task
            box = []
            self.assertEqual(heap.check(now=T0, send=lambda *a: box.append(a)), 0)
            self.assertEqual(box, [])
