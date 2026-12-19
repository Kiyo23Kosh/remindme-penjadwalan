"""Alat bantu: operasi data SQLite yang meniru app.py (dipakai uji dan benchmark)."""
import db
from reminder import FORMAT


def make_db(path, users=3):
    db.init_db(path)
    conn = db.connect(path)
    with conn:
        for i in range(1, users + 1):
            conn.execute(
                "INSERT INTO users(id, name, email, password_hash) VALUES (?,?,?,?)",
                (i, f"U{i}", f"u{i}@contoh.id", "x"),
            )
    conn.close()


def sql_add(path, tid, deadline_dt, hours, user=1, done=0):
    conn = db.connect(path)
    with conn:
        conn.execute(
            "INSERT INTO tasks(id, user_id, title, course, notes, deadline, reminders, done) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (tid, user, f"T{tid}", "MK", "", deadline_dt.strftime(FORMAT),
             ",".join(str(h) for h in hours), done),
        )
    conn.close()


def sql_edit(path, tid, deadline_dt=None, hours=None):
    """Meniru edit_task: riwayat dihapus hanya bila tenggat berubah."""
    conn = db.connect(path)
    with conn:
        old = conn.execute("SELECT deadline FROM tasks WHERE id=?", (tid,)).fetchone()
        if deadline_dt is not None:
            conn.execute("UPDATE tasks SET deadline=? WHERE id=?", (deadline_dt.strftime(FORMAT), tid))
            if deadline_dt.strftime(FORMAT) != old["deadline"]:
                conn.execute("DELETE FROM sent_reminders WHERE task_id=?", (tid,))
        if hours is not None:
            conn.execute("UPDATE tasks SET reminders=? WHERE id=?", (",".join(map(str, hours)), tid))
    conn.close()


def sql_toggle(path, tid):
    conn = db.connect(path)
    with conn:
        conn.execute("UPDATE tasks SET done = 1 - done WHERE id=?", (tid,))
    conn.close()


def sql_delete(path, tid):
    conn = db.connect(path)
    with conn:
        conn.execute("DELETE FROM tasks WHERE id=?", (tid,))
    conn.close()


def dump_history(path):
    conn = db.connect(path)
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT task_id, hours, sent_at, skipped FROM sent_reminders ORDER BY task_id, hours")]
    finally:
        conn.close()
