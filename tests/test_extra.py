"""Pengujian tambahan: jalur yang sebelumnya belum tercakup (akun, email, konfigurasi, penjadwal)."""
import logging
import os
import re
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import config
import db
import mailer
import reminder
from app import create_app


class AppExtraTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "x.db"
        self.client = create_app(self.path).test_client()

    def token(self, url="/masuk"):
        html = self.client.get(url, follow_redirects=True).get_data(as_text=True)
        return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)

    def post(self, url, data=None):
        return self.client.post(url, data={**(data or {}), "csrf": self.token()}, follow_redirects=True)

    def register(self, **over):
        data = {"name": "Ani", "email": "a@contoh.id", "password": "rahasia123", **over}
        return self.post("/daftar", data)

    def test_daftar_email_tidak_valid(self):
        self.assertIn("email yang valid", self.register(email="bukan-email").get_data(as_text=True))

    def test_daftar_nama_kosong(self):
        self.assertIn("email yang valid", self.register(name="  ").get_data(as_text=True))

    def test_daftar_kata_sandi_pendek(self):
        self.assertIn("minimal 8", self.register(password="pendek").get_data(as_text=True))

    def test_masuk_keluar_berhasil(self):
        self.register()
        self.post("/keluar")
        self.assertIn("/masuk", self.client.get("/").headers["Location"])
        page = self.post("/masuk", {"email": "A@contoh.id ", "password": "rahasia123"})
        self.assertIn("Deadline tugasmu", page.get_data(as_text=True))
        self.post("/keluar")
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_masuk_gagal(self):
        self.register()
        self.post("/keluar")
        self.assertIn("salah", self.post("/masuk", {"email": "a@contoh.id", "password": "salahsalah"}).get_data(as_text=True))
        self.assertIn("salah", self.post("/masuk", {"email": "tak@ada.id", "password": "rahasia123"}).get_data(as_text=True))

    def test_halaman_ubah_get_dan_tugas_baru_get(self):
        self.register()
        self.assertEqual(self.client.get("/tugas/baru").status_code, 200)
        conn = db.connect(self.path)
        with conn:
            conn.execute("INSERT INTO tasks(user_id,title,deadline,reminders) VALUES (1,'T','2099-01-01T10:00','72')")
        conn.close()
        page = self.client.get("/tugas/1/ubah")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Ubah tugas", page.get_data(as_text=True))

    def test_email_tes_galat_dan_smtp_aktif(self):
        self.register()
        with mock.patch("mailer.send_email", side_effect=OSError("SMTP mati")):
            with self.assertLogs("remindme", "ERROR"):
                page = self.post("/email-tes")
        self.assertIn("gagal dikirim", page.get_data(as_text=True))
        with mock.patch("mailer.send_email"), mock.patch("mailer.smtp_configured", return_value=True):
            self.assertIn("Email tes dikirim", self.post("/email-tes").get_data(as_text=True))

    def test_foreign_key_aktif_dan_cascade(self):
        conn = db.connect(self.path)
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        with conn:
            conn.execute("INSERT INTO users(name,email,password_hash) VALUES ('a','a@a.id','x')")
            conn.execute("INSERT INTO tasks(user_id,title,deadline,reminders) VALUES (1,'T','2099-01-01T10:00','3')")
            conn.execute("INSERT INTO sent_reminders VALUES (1,3,'2099-01-01T07:00',0)")
        with self.assertRaises(sqlite3.IntegrityError):  # FK ditegakkan
            with conn:
                conn.execute("INSERT INTO tasks(user_id,title,deadline,reminders) VALUES (99,'T','x','3')")
        with conn:
            conn.execute("DELETE FROM users WHERE id = 1")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM sent_reminders").fetchone()[0], 0)
        conn.close()


class MailerTest(unittest.TestCase):
    ENV = {"SMTP_HOST": "smtp.contoh.id", "SMTP_PORT": "587", "SMTP_USER": "u@contoh.id",
           "SMTP_PASSWORD": "pw", "SMTP_SECURITY": "starttls"}

    def test_mode_simulasi_mencetak(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("builtins.print") as out:
            mailer.send_email("a@b.id", "S", "isi")
        self.assertIn("SIMULASI", out.call_args.args[0])

    def test_starttls_login_dan_kirim(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True), mock.patch("smtplib.SMTP") as smtp:
            mailer.send_email("a@b.id", "Judul", "isi")
        server = smtp.return_value
        smtp.assert_called_once_with("smtp.contoh.id", 587, timeout=20)
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("u@contoh.id", "pw")
        message = server.send_message.call_args.args[0]
        self.assertEqual((message["To"], message["Subject"], message["From"]), ("a@b.id", "Judul", "u@contoh.id"))

    def test_ssl_tanpa_starttls(self):
        env = {**self.ENV, "SMTP_SECURITY": "ssl", "SMTP_PORT": "465"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("smtplib.SMTP_SSL") as ssl_smtp:
            mailer.send_email("a@b.id", "J", "i")
        server = ssl_smtp.return_value
        server.starttls.assert_not_called()
        server.send_message.assert_called_once()

    def test_tanpa_login_bila_user_kosong(self):
        env = {"SMTP_HOST": "h", "SMTP_SECURITY": "none"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("smtplib.SMTP") as smtp:
            mailer.send_email("a@b.id", "J", "i")
        server = smtp.return_value
        server.login.assert_not_called()
        server.starttls.assert_not_called()

    def test_galat_smtp_diteruskan(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True), mock.patch("smtplib.SMTP", side_effect=OSError("down")):
            with self.assertRaises(OSError):
                mailer.send_email("a@b.id", "J", "i")


class ConfigTest(unittest.TestCase):
    def test_load_env(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("\ufeff# komentar\n\nA_BARU=\"nilai satu\"\nB_BARU='dua'\nSUDAH=baru\nrusak\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"SUDAH": "lama"}, clear=False):
                config.load_env(env)
                self.assertEqual(os.environ["A_BARU"], "nilai satu")
                self.assertEqual(os.environ["B_BARU"], "dua")
                self.assertEqual(os.environ["SUDAH"], "lama")  # tidak menimpa
            os.environ.pop("A_BARU", None); os.environ.pop("B_BARU", None)

    def test_tanpa_berkas_env(self):
        config.load_env(Path("/tidak/ada/.env"))  # tidak melempar galat


class SchedulerThreadTest(unittest.TestCase):
    def test_penjadwal_berjalan_berulang_dan_selamat_dari_galat(self):
        calls = []

        def fake_check(path):
            calls.append(path)
            if len(calls) == 1:
                raise RuntimeError("galat sementara")

        sleeps = [None, None, SystemExit]
        with mock.patch.object(reminder, "check_reminders", fake_check), \
                mock.patch.object(reminder.time, "sleep", side_effect=sleeps):
            logging.disable(logging.CRITICAL)
            self.addCleanup(logging.disable, logging.NOTSET)
            thread = reminder.start_scheduler("x.db", interval=0)
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(calls), 3)  # galat pertama tidak menghentikan perulangan
        self.assertTrue(thread.daemon)

    def test_format_remaining_menit(self):
        from datetime import timedelta
        self.assertEqual(reminder.format_remaining(timedelta(seconds=30)), "kurang dari 1 menit")
        self.assertEqual(reminder.format_remaining(timedelta(minutes=45)), "45 menit")
        self.assertEqual(reminder.format_remaining(timedelta(hours=2, minutes=5)), "2 jam 5 menit")


if __name__ == "__main__":
    unittest.main()


class FormAndDashboardTest(AppExtraTest):
    """Jalur validasi formulir, status 'terlewat', dan riwayat 'dilewati' pada dasbor."""

    def add_raw(self, deadline, reminders="3", done=0):
        conn = db.connect(self.path)
        with conn:
            conn.execute("INSERT INTO tasks(user_id,title,deadline,reminders,done) VALUES (1,'T',?,?,?)",
                         (deadline, reminders, done))
        conn.close()

    def test_tanggal_tidak_valid_dan_judul_kosong(self):
        self.register()
        page = self.post("/tugas/baru", {"title": "A", "deadline": "bukan-tanggal", "reminders": ["3"]})
        self.assertIn("Isi tanggal dan jam deadline", page.get_data(as_text=True))
        page = self.post("/tugas/baru", {"title": " ", "deadline": "2099-01-01T10:00", "reminders": ["3"]})
        self.assertIn("Judul tugas wajib diisi", page.get_data(as_text=True))
        page = self.post("/tugas/baru", {"title": "A", "deadline": "2099-01-01T10:00+07:00", "reminders": ["3"]})
        self.assertIn("Isi tanggal dan jam deadline", page.get_data(as_text=True))

    def test_ubah_tugas_dengan_galat(self):
        self.register()
        self.add_raw("2099-01-01T10:00")
        page = self.post("/tugas/1/ubah", {"title": "", "deadline": "2099-01-01T10:00", "reminders": ["3"]})
        self.assertIn("Judul tugas wajib diisi", page.get_data(as_text=True))

    def test_dasbor_terlewat_dan_riwayat_dilewati(self):
        self.register()
        self.add_raw("2000-01-01T10:00")  # sudah lewat
        self.assertIn("Terlewat", self.client.get("/").get_data(as_text=True))
        conn = db.connect(self.path)
        with conn:
            conn.execute("UPDATE tasks SET deadline='2099-01-01T10:00', reminders='72,3'")
            conn.execute("INSERT INTO sent_reminders VALUES (1,72,'2098-12-29T10:00',1)")
        conn.close()
        self.assertIn("dilewati", self.client.get("/").get_data(as_text=True).lower())


class DefaultsTest(unittest.TestCase):
    """check_reminders() dipanggil tanpa send/now: memakai mailer.send_email dan jam sistem."""

    def test_default_send_dan_now(self):
        from datetime import timedelta
        from tests.sqlsim import make_db, sql_add
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.db"
            make_db(path)
            sql_add(path, 1, reminder.now_wib().replace(second=0, microsecond=0) + timedelta(hours=2), (3,))
            with mock.patch("mailer.send_email") as send:
                self.assertEqual(reminder.check_reminders(path), 1)
            self.assertEqual(send.call_count, 1)
            self.assertIn("sisa", send.call_args.args[1])

    def test_catatan_tugas_masuk_isi_email(self):
        from datetime import datetime
        task = {"title": "T", "name": "Ani", "course": "", "notes": "Bab 3"}
        _, body = reminder.build_email(task, datetime(2026, 1, 2, 10, 0), datetime(2026, 1, 2, 8, 0))
        self.assertIn("Catatan     : Bab 3", body)
        self.assertIn("Mata kuliah : -", body)
