"""REMIND.me - pengingat deadline tugas lewat email. Jalankan: python app.py"""
import logging
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db
import mailer
from config import BASE_DIR, load_env
from reminder import CHOICES, FORMAT, format_remaining, now_wib, parse_hours, start_scheduler


def load_secret_key(folder):
    """Kunci sesi dibuat sekali, lalu disimpan agar login tidak hilang saat restart."""
    path = Path(folder) / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


def create_app(db_path=None):
    load_env()
    app = Flask(__name__)
    app.config["DB_PATH"] = str(db_path or BASE_DIR / "data" / "remindme.db")
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    db.init_db(app.config["DB_PATH"])
    app.secret_key = os.environ.get("SECRET_KEY") or load_secret_key(
        Path(app.config["DB_PATH"]).parent
    )

    def get_db():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        conn = g.pop("db", None)
        if conn:
            conn.close()

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    @app.context_processor
    def inject_globals():
        return {"csrf_token": csrf_token, "simulation": not mailer.smtp_configured()}

    @app.before_request
    def before_request():
        if request.method == "POST":
            expected = session.get("csrf", "").encode()
            given = request.form.get("csrf", "").encode()
            if not expected or not secrets.compare_digest(expected, given):
                abort(400, "Sesi formulir kedaluwarsa. Muat ulang halaman lalu coba lagi.")
        g.user = None
        if "user_id" in session:
            g.user = get_db().execute(
                "SELECT * FROM users WHERE id = ?", (session["user_id"],)
            ).fetchone()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    def sign_in(user_id):
        session.clear()
        session["user_id"] = user_id

    # ---------- Akun ----------
    @app.route("/daftar", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = " ".join(request.form.get("name", "").split())
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                flash("Isi nama dan email yang valid.", "error")
            elif len(password) < 8:
                flash("Kata sandi minimal 8 karakter.", "error")
            else:
                try:
                    conn = get_db()
                    with conn:
                        cursor = conn.execute(
                            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                            (name, email, generate_password_hash(password)),
                        )
                    sign_in(cursor.lastrowid)
                    return redirect(url_for("dashboard"))
                except sqlite3.IntegrityError:
                    flash("Email sudah terdaftar.", "error")
        return render_template("register.html")

    @app.route("/masuk", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                sign_in(user["id"])
                return redirect(url_for("dashboard"))
            flash("Email atau kata sandi salah.", "error")
        return render_template("login.html")

    @app.post("/keluar")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---------- Tugas ----------
    def find_task(task_id):
        """Hanya mengembalikan tugas milik pengguna yang sedang login."""
        task = get_db().execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, g.user["id"])
        ).fetchone()
        if task is None:
            abort(404)
        return task

    def read_form(old_deadline=None):
        data = {
            "title": " ".join(request.form.get("title", "").split())[:150],
            "course": " ".join(request.form.get("course", "").split())[:100],
            "notes": request.form.get("notes", "").strip()[:1000],
            "deadline": request.form.get("deadline", ""),
        }
        hours = [h for h in CHOICES if str(h) in request.form.getlist("reminders")]
        data["reminders"] = ",".join(map(str, hours))
        error = None
        try:
            deadline = datetime.fromisoformat(data["deadline"])
            if deadline.tzinfo:
                raise ValueError
            data["deadline"] = deadline.strftime(FORMAT)
        except ValueError:
            deadline = None
            error = "Isi tanggal dan jam deadline."
        if not data["title"]:
            error = "Judul tugas wajib diisi."
        elif not error and data["deadline"] != old_deadline and deadline <= now_wib():
            error = "Deadline harus di waktu yang akan datang."
        elif not error and not hours:
            error = "Pilih minimal satu waktu pengingat."
        return data, error

    def task_page(task, heading):
        return render_template(
            "task_form.html",
            task=task,
            heading=heading,
            choices=CHOICES,
            selected=parse_hours(task["reminders"]),
        )

    @app.route("/")
    @login_required
    def dashboard():
        conn = get_db()
        now = now_wib()
        rows = conn.execute(
            "SELECT * FROM tasks WHERE user_id = ? ORDER BY done, deadline", (g.user["id"],)
        ).fetchall()
        tasks = []
        for row in rows:
            deadline = datetime.strptime(row["deadline"], FORMAT)
            left = deadline - now
            if row["done"]:
                status, label = "done", "Selesai"
            elif left <= timedelta(0):
                status, label = "late", "Terlewat"
            else:
                status = "urgent" if left <= timedelta(hours=24) else (
                    "soon" if left <= timedelta(hours=72) else "safe"
                )
                label = f"Sisa {format_remaining(left)}"
            history = {
                r["hours"]: "skipped" if r["skipped"] else "sent"
                for r in conn.execute(
                    "SELECT hours, skipped FROM sent_reminders WHERE task_id = ?", (row["id"],)
                )
            }
            tasks.append(
                {
                    **dict(row),
                    "status": status,
                    "label": label,
                    "when": deadline.strftime("%d-%m-%Y %H:%M"),
                    "chips": [(CHOICES[h], history.get(h, "")) for h in parse_hours(row["reminders"])],
                }
            )
        return render_template("dashboard.html", tasks=tasks)

    @app.route("/tugas/baru", methods=["GET", "POST"])
    @login_required
    def new_task():
        task = {"title": "", "course": "", "notes": "", "deadline": "", "reminders": "72,24,3"}
        if request.method == "POST":
            task, error = read_form()
            if error:
                flash(error, "error")
            else:
                conn = get_db()
                with conn:
                    conn.execute(
                        "INSERT INTO tasks (user_id, title, course, notes, deadline, reminders) "
                        "VALUES (:user_id, :title, :course, :notes, :deadline, :reminders)",
                        {**task, "user_id": g.user["id"]},
                    )
                flash("Tugas disimpan.", "ok")
                return redirect(url_for("dashboard"))
        return task_page(task, "Tambah tugas")

    @app.route("/tugas/<int:task_id>/ubah", methods=["GET", "POST"])
    @login_required
    def edit_task(task_id):
        old = find_task(task_id)
        task = dict(old)
        if request.method == "POST":
            task, error = read_form(old["deadline"])
            if error:
                flash(error, "error")
            else:
                conn = get_db()
                with conn:
                    conn.execute(
                        "UPDATE tasks SET title = :title, course = :course, notes = :notes, "
                        "deadline = :deadline, reminders = :reminders WHERE id = :id",
                        {**task, "id": task_id},
                    )
                    if task["deadline"] != old["deadline"]:
                        # Jadwal berubah, jadi pengingat dihitung ulang dari awal.
                        conn.execute("DELETE FROM sent_reminders WHERE task_id = ?", (task_id,))
                flash("Perubahan disimpan.", "ok")
                return redirect(url_for("dashboard"))
        return task_page(task, "Ubah tugas")

    @app.post("/tugas/<int:task_id>/selesai")
    @login_required
    def toggle_done(task_id):
        find_task(task_id)
        conn = get_db()
        with conn:
            conn.execute("UPDATE tasks SET done = 1 - done WHERE id = ?", (task_id,))
        return redirect(url_for("dashboard"))

    @app.post("/tugas/<int:task_id>/hapus")
    @login_required
    def delete_task(task_id):
        find_task(task_id)
        conn = get_db()
        with conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        flash("Tugas dihapus.", "ok")
        return redirect(url_for("dashboard"))

    @app.post("/email-tes")
    @login_required
    def test_email():
        try:
            mailer.send_email(
                g.user["email"],
                "[REMIND.me] Email tes",
                f"Halo {g.user['name']}, pengaturan email REMIND.me sudah berfungsi.\n",
            )
        except Exception as error:
            logging.getLogger("remindme").exception("Email tes gagal")
            flash(f"Email gagal dikirim: {error}", "error")
        else:
            if mailer.smtp_configured():
                flash(f"Email tes dikirim ke {g.user['email']}.", "ok")
            else:
                flash("Mode simulasi: isi email dicetak di terminal, tidak dikirim.", "ok")
        return redirect(url_for("dashboard"))

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    application = create_app()
    start_scheduler(application.config["DB_PATH"], int(os.environ.get("CHECK_INTERVAL", "60")))
    application.run(
        host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000"))
    )
