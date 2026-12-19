"""Penjadwal pengingat berbasis min-heap di atas skema SQLite yang sama.

Ini USULAN pembanding untuk analisis (bukan fitur bawaan aplikasi): reminder.py
tetap menjadi baseline periodic scan. Asumsi yang HARUS dipenuhi:

* hanya satu proses pekerja yang menjalankan check();
* setiap perubahan tugas lewat aplikasi diikuti refresh_task(task_id)
  (tambah, ubah, tandai selesai/batal selesai, hapus).
"""
import logging
import threading
from datetime import datetime

import db
import mailer
from reminder import FORMAT, build_email, now_wib
from scheduling import HOUR, HeapScheduler, Task

log = logging.getLogger("remindme")
EPOCH = datetime(2000, 1, 1)


def to_seconds(moment):
    return (moment - EPOCH).total_seconds()


def _task_from_row(row, version):
    hours = [int(x) for x in row["reminders"].split(",") if x]
    deadline = int(to_seconds(datetime.strptime(row["deadline"], FORMAT)))
    return Task(row["id"], deadline, hours, bool(row["done"]), version)


class SqlHeapScheduler:
    def __init__(self, db_path):
        self.db_path = db_path
        self.model = HeapScheduler()
        self._lock = threading.Lock()

    # ---- inisialisasi dan sinkronisasi ----
    def load(self, now=None):
        """Muat tugas aktif dan riwayatnya dari SQLite, lalu heapify. Mengembalikan jumlah event."""
        now = now or now_wib()
        conn = db.connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT id, deadline, reminders, done FROM tasks WHERE done = 0 AND deadline > ?",
                (now.strftime(FORMAT),),
            ).fetchall()
            history = {}
            for r in conn.execute("SELECT task_id, hours, skipped FROM sent_reminders"):
                history.setdefault(r["task_id"], {})[r["hours"]] = bool(r["skipped"])
        finally:
            conn.close()
        with self._lock:
            m = self.model
            m.tasks = {r["id"]: _task_from_row(r, 0) for r in rows}
            m.history = {tid: history[tid] for tid in m.tasks if tid in history}
            return m.build(to_seconds(now))

    def refresh_task(self, task_id):
        """Panggil setelah tugas ditambah/diubah/diselesaikan/dihapus di database."""
        conn = db.connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT id, deadline, reminders, done FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            hist = {
                r["hours"]: bool(r["skipped"])
                for r in conn.execute(
                    "SELECT hours, skipped FROM sent_reminders WHERE task_id = ?", (task_id,)
                )
            }
        finally:
            conn.close()
        with self._lock:
            m = self.model
            if row is None:
                m.delete(task_id)
                return
            old = m.tasks.get(task_id)
            task = _task_from_row(row, (old.version + 1) if old else 0)
            m.tasks[task_id] = task
            m.history[task_id] = hist
            m._changed(task)

    # ---- satu siklus ----
    def check(self, now=None, send=None):
        """Setara check_reminders(): mengembalikan jumlah email terkirim."""
        send = send or mailer.send_email
        now = now or now_wib()
        now_s = to_seconds(now)
        with self._lock:  # fase 1: pop, validasi, kelompokkan
            groups = self.model.collect(now_s)
        if not groups:
            return 0
        sent = 0
        conn = db.connect(self.db_path)
        try:
            for tid, version, events in groups:
                task = conn.execute(
                    "SELECT t.*, u.email, u.name FROM tasks t JOIN users u ON u.id = t.user_id "
                    "WHERE t.id = ?",
                    (tid,),
                ).fetchone()
                if task is None:
                    continue
                due = sorted(h for _, h in events)
                deadline = datetime.strptime(task["deadline"], FORMAT)
                try:  # fase 2: kirim (tanpa memegang kunci)
                    send(task["email"], *build_email(task, deadline, now))
                except Exception:
                    log.exception("Gagal mengirim pengingat untuk tugas %s", tid)
                    with self._lock:
                        self.model.requeue(tid, version, events)
                    continue
                with self._lock:  # fase 3: catat hanya bila jadwal tidak berubah selama pengiriman
                    current = self.model.tasks.get(tid)
                    if current is None or current.version != version:
                        continue
                    try:
                        with conn:
                            conn.executemany(
                                "INSERT OR IGNORE INTO sent_reminders VALUES (?, ?, ?, ?)",
                                [(tid, h, now.strftime(FORMAT), h != due[0]) for h in due],
                            )
                    except Exception:
                        log.exception("Gagal mencatat pengingat tugas %s", tid)
                        self.model.requeue(tid, version, events)
                        continue
                    self.model.commit(tid, version, events)
                    sent += 1
        finally:
            conn.close()
        return sent
