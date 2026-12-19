"""Pengujian REMIND.me. Tidak mengirim email sungguhan."""
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import db
from app import create_app
from reminder import FORMAT, check_reminders, now_wib


class RemindMeTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "test.db"
        self.app = create_app(self.path)
        self.client = self.app.test_client()
        self.outbox = []
        self.now = now_wib().replace(second=0, microsecond=0)

    # ---- alat bantu ----
    def token(self, client, url="/masuk"):
        html = client.get(url, follow_redirects=True).get_data(as_text=True)
        return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)

    def post(self, url, data=None, client=None):
        client = client or self.client
        data = {**(data or {}), "csrf": self.token(client)}
        return client.post(url, data=data, follow_redirects=True)

    def register(self, email="a@contoh.id", client=None):
        return self.post(
            "/daftar", {"name": "Ani", "email": email, "password": "rahasia123"}, client
        )

    def add_task(self, hours_left, title="Laporan", url="/tugas/baru", reminders=("72", "24", "3")):
        deadline = (self.now + timedelta(hours=hours_left)).strftime(FORMAT)
        return self.post(
            url, {"title": title, "deadline": deadline, "reminders": list(reminders)}
        )

    def check(self, after_hours=0):
        return check_reminders(
            self.path,
            now=self.now + timedelta(hours=after_hours),
            send=lambda *args: self.outbox.append(args),
        )

    def rows(self, sql):
        conn = db.connect(self.path)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    # ---- akun dan keamanan ----
    def test_wajib_login(self):
        self.assertIn("/masuk", self.client.get("/").headers["Location"])

    def test_kata_sandi_disimpan_sebagai_hash(self):
        self.register()
        self.assertNotIn("rahasia123", self.rows("SELECT password_hash FROM users")[0][0])

    def test_email_ganda_ditolak(self):
        self.register()
        other = self.app.test_client()
        self.assertIn("sudah terdaftar", self.register(client=other).get_data(as_text=True))

    def test_post_tanpa_token_ditolak(self):
        self.assertEqual(self.client.post("/masuk", data={}).status_code, 400)

    def test_tugas_orang_lain_tidak_bisa_diakses(self):
        self.register()
        self.add_task(100)
        other = self.app.test_client()
        self.register("b@contoh.id", other)
        self.assertEqual(other.get("/tugas/1/ubah").status_code, 404)
        self.assertEqual(self.post("/tugas/1/hapus", client=other).status_code, 404)
        self.assertEqual(len(self.rows("SELECT * FROM tasks")), 1)

    # ---- validasi ----
    def test_deadline_lampau_ditolak(self):
        self.register()
        response = self.add_task(-1)
        self.assertIn("akan datang", response.get_data(as_text=True))
        self.assertEqual(len(self.rows("SELECT * FROM tasks")), 0)

    def test_harus_pilih_pengingat(self):
        self.register()
        response = self.add_task(10, reminders=())
        self.assertIn("minimal satu", response.get_data(as_text=True))

    # ---- aturan pengingat ----
    def test_belum_waktunya(self):
        self.register()
        self.add_task(100)
        self.assertEqual(self.check(), 0)

    def test_tiga_tahap_masing_masing_sekali(self):
        self.register()
        self.add_task(100)
        self.assertEqual(self.check(28), 1)  # sisa 72 jam
        self.assertEqual(self.check(29), 0)  # tidak diulang
        self.assertEqual(self.check(76), 1)  # sisa 24 jam
        self.assertEqual(self.check(97), 1)  # sisa 3 jam
        self.assertEqual(self.check(98), 0)

    def test_mepet_deadline_hanya_satu_email(self):
        self.register()
        self.add_task(2)
        self.assertEqual(self.check(), 1)
        self.assertEqual(self.check(), 0)
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.outbox[0][0], "a@contoh.id")
        self.assertIn("sisa 2 jam", self.outbox[0][1])
        history = self.rows("SELECT hours, skipped FROM sent_reminders ORDER BY hours")
        self.assertEqual([tuple(r) for r in history], [(3, 0), (24, 1), (72, 1)])

    def test_selesai_dan_terlewat_tidak_diingatkan(self):
        self.register()
        self.add_task(2)
        self.assertEqual(self.check(3), 0)  # deadline sudah lewat
        self.post("/tugas/1/selesai")
        self.assertEqual(self.check(), 0)

    def test_gagal_kirim_dicoba_lagi(self):
        self.register()
        self.add_task(2)

        def broken(*_args):
            raise OSError("server email mati")

        with self.assertLogs("remindme", "ERROR"):
            self.assertEqual(check_reminders(self.path, now=self.now, send=broken), 0)
        self.assertEqual(self.check(), 1)

    def test_ubah_deadline_mengulang_pengingat(self):
        self.register()
        self.add_task(2)
        self.check()
        self.add_task(20, url="/tugas/1/ubah")
        self.assertEqual(self.check(), 1)

    def test_hapus_tugas_menghapus_catatan_pengingat(self):
        self.register()
        self.add_task(2)
        self.check()
        self.post("/tugas/1/hapus")
        self.assertEqual(len(self.rows("SELECT * FROM sent_reminders")), 0)

    def test_tombol_email_tes(self):
        self.register()
        with mock.patch("mailer.send_email") as send:
            self.post("/email-tes")
        self.assertEqual(send.call_args.args[0], "a@contoh.id")


if __name__ == "__main__":
    unittest.main()
