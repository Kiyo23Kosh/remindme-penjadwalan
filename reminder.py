"""Logika pengingat: menentukan kapan email dikirim, dan menjalankannya berkala."""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

import db
import mailer

WIB = timezone(timedelta(hours=7))
FORMAT = "%Y-%m-%dT%H:%M"
CHOICES = {72: "H-3", 24: "H-1", 3: "3 jam sebelum"}

log = logging.getLogger("remindme")
_lock = threading.Lock()


def now_wib():
    return datetime.now(WIB).replace(tzinfo=None)


def parse_hours(text):
    return [int(item) for item in text.split(",") if item]


def format_remaining(delta):
    minutes = int(delta.total_seconds() // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if days:
        parts.append(f"{days} hari")
    if hours:
        parts.append(f"{hours} jam")
    if minutes and not days:
        parts.append(f"{minutes} menit")
    return " ".join(parts) or "kurang dari 1 menit"


def build_email(task, deadline, now):
    remaining = format_remaining(deadline - now)
    subject = f"[REMIND.me] {task['title']} - sisa {remaining}"
    body = (
        f"Halo {task['name']},\n\n"
        f"Deadline tugasmu sudah dekat.\n\n"
        f"Tugas       : {task['title']}\n"
        f"Mata kuliah : {task['course'] or '-'}\n"
        f"Deadline    : {deadline:%d-%m-%Y %H:%M} WIB\n"
        f"Sisa waktu  : {remaining}\n"
        f"Catatan     : {task['notes'] or '-'}\n\n"
        f"Kalau sudah dikerjakan, tandai selesai di REMIND.me.\n"
    )
    return subject, body


def check_reminders(db_path, now=None, send=None):
    """Kirim pengingat yang sudah waktunya. Mengembalikan jumlah email terkirim.

    Aturan:
    - tugas selesai atau yang deadline-nya sudah lewat tidak diingatkan;
    - jika beberapa jadwal jatuh tempo sekaligus, cukup satu email;
    - jika pengiriman gagal, dicoba lagi pada pengecekan berikutnya.
    """
    send = send or mailer.send_email
    sent_count = 0
    with _lock:
        now = now or now_wib()
        conn = db.connect(db_path)
        try:
            tasks = conn.execute(
                "SELECT t.*, u.email, u.name FROM tasks t JOIN users u ON u.id = t.user_id "
                "WHERE t.done = 0 AND t.deadline > ?",
                (now.strftime(FORMAT),),
            ).fetchall()
            for task in tasks:
                deadline = datetime.strptime(task["deadline"], FORMAT)
                already = {
                    row["hours"]
                    for row in conn.execute(
                        "SELECT hours FROM sent_reminders WHERE task_id = ?", (task["id"],)
                    )
                }
                due = [
                    hours
                    for hours in parse_hours(task["reminders"])
                    if hours not in already and now >= deadline - timedelta(hours=hours)
                ]
                if not due:
                    continue
                try:
                    send(task["email"], *build_email(task, deadline, now))
                    with conn:
                        conn.executemany(
                            "INSERT OR IGNORE INTO sent_reminders VALUES (?, ?, ?, ?)",
                            [
                                (task["id"], hours, now.strftime(FORMAT), hours != min(due))
                                for hours in due
                            ],
                        )
                    sent_count += 1
                except Exception:
                    log.exception("Gagal mengirim pengingat untuk tugas %s", task["id"])
        finally:
            conn.close()
    return sent_count


def start_scheduler(db_path, interval=60):
    def loop():
        while True:
            try:
                check_reminders(db_path)
            except Exception:
                log.exception("Pengecekan pengingat gagal")
            time.sleep(interval)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread
