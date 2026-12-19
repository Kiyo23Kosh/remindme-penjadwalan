"""Model algoritma penjadwalan pengingat (tanpa SQL) untuk analisis efisiensi.

Dua algoritma dengan semantik yang sama dengan reminder.check_reminders():

* ScanScheduler : periodic scan (baseline). Tiap siklus memeriksa semua tugas.
* HeapScheduler : min-heap berisi event (waktu, task_id, jam, versi). Tiap siklus
                  hanya mengambil event yang sudah jatuh tempo.

Waktu dinyatakan dalam detik (int/float). Satu "jam" tahap = 3600 detik.

Definisi (lihat naskah, bagian Metode):
  tugas   t = (id, deadline, done, H, version)
  event   e = (deadline - h*3600, id, h, version), h dalam H
  eligible(e, now): now >= e.waktu, now < deadline, not done, h belum tercatat,
                    e.version == t.version
"""
import heapq

HOUR = 3600


class Task:
    __slots__ = ("id", "deadline", "done", "hours", "version")

    def __init__(self, id, deadline, hours, done=False, version=0):
        self.id = id
        self.deadline = deadline
        self.hours = tuple(sorted(hours, reverse=True))
        self.done = done
        self.version = version

    def copy(self):
        return Task(self.id, self.deadline, self.hours, self.done, self.version)


class _Base:
    """Keadaan bersama: tabel tugas dan riwayat pengingat (task_id -> {jam: skipped})."""

    def __init__(self, tasks=()):
        self.tasks = {t.id: t for t in tasks}
        self.history = {}

    # ---- operasi pada data (meniru app.py) ----
    def add(self, task):
        self.tasks[task.id] = task
        self._changed(task)

    def edit(self, task_id, deadline=None, hours=None):
        t = self.tasks[task_id]
        if deadline is not None and deadline != t.deadline:
            self.history.pop(task_id, None)  # app.py: DELETE FROM sent_reminders
            t.deadline = deadline
        if hours is not None:
            t.hours = tuple(sorted(hours, reverse=True))
        t.version += 1
        self._changed(t)

    def set_done(self, task_id, done):
        t = self.tasks[task_id]
        t.done = done
        t.version += 1
        self._changed(t)

    def delete(self, task_id):
        self.tasks.pop(task_id, None)
        self.history.pop(task_id, None)

    def _changed(self, task):  # kait untuk subkelas
        pass

    def _record(self, task_id, due):
        """Catat tahap yang jatuh tempo setelah pengiriman sukses (INSERT OR IGNORE)."""
        rec = self.history.setdefault(task_id, {})
        smallest = min(due)
        for h in due:
            rec.setdefault(h, h != smallest)


class ScanScheduler(_Base):
    """Periodic scan: O(N) untuk menyaring + O(A*k) pemeriksaan tahap per siklus."""

    name = "scan"

    def cycle(self, now, send):
        """Satu siklus. send(task_id, due_hours, now) -> bool (sukses). Mengembalikan jumlah email."""
        sent = 0
        history = self.history
        for t in self.tasks.values():
            if t.done or t.deadline <= now:
                continue
            already = history.get(t.id)
            due = [
                h
                for h in t.hours
                if (already is None or h not in already) and now >= t.deadline - h * HOUR
            ]
            if not due:
                continue
            if send(t.id, tuple(sorted(due)), now):
                self._record(t.id, due)
                sent += 1
        return sent


class HeapScheduler(_Base):
    """Min-heap event dengan versioning dan lazy invalidation.

    Kunci heap: (waktu, task_id, h, version). Urutan ini deterministik:
    waktu terkecil lebih dulu, lalu task_id, lalu h.
    """

    name = "heap"

    def __init__(self, tasks=()):
        super().__init__(tasks)
        self.heap = []
        self.stale_popped = 0

    # ---- pembangunan ----
    def build(self, now=None):
        """Heapify dari semua event aktif yang belum tercatat. O(N + E).

        Bila `now` diberikan, tugas yang tenggatnya sudah lewat tidak dimasukkan: eventnya tidak
        akan pernah eligible kecuali tenggat diubah (yang mendorong event baru). Tanpa penyaringan ini,
        siklus pertama harus membuang semua event usang tersebut.
        """
        events = []
        for t in self.tasks.values():
            if t.done or (now is not None and t.deadline <= now):
                continue
            rec = self.history.get(t.id)
            for h in t.hours:
                if rec is None or h not in rec:
                    events.append((t.deadline - h * HOUR, t.id, h, t.version))
        heapq.heapify(events)
        self.heap = events
        return len(events)

    def _changed(self, t):
        # versi sudah dinaikkan oleh operasi; event lama menjadi usang (lazy invalidation)
        if t.done:
            return
        rec = self.history.get(t.id)
        for h in t.hours:
            if rec is None or h not in rec:
                heapq.heappush(self.heap, (t.deadline - h * HOUR, t.id, h, t.version))

    # ---- siklus: dipecah agar dapat dipakai adaptor SQL ----
    def collect(self, now):
        """Pop semua event jatuh tempo, buang yang usang, kelompokkan per tugas.

        Mengembalikan list [(task_id, version, [(waktu, h)...])] urut kemunculan.
        """
        heap = self.heap
        groups = {}
        while heap and heap[0][0] <= now:
            when, tid, h, ver = heapq.heappop(heap)
            t = self.tasks.get(tid)
            rec = self.history.get(tid)
            if (
                t is None
                or t.version != ver
                or t.done
                or t.deadline <= now
                or (rec is not None and h in rec)
            ):
                self.stale_popped += 1
                continue
            groups.setdefault(tid, (ver, []))[1].append((when, h))
        return [(tid, ver, evs) for tid, (ver, evs) in groups.items()]

    def commit(self, tid, version, events):
        """Catat keberhasilan; kembalikan False bila versi berubah (jadwal sudah diedit)."""
        t = self.tasks.get(tid)
        if t is None or t.version != version:
            return False
        self._record(tid, [h for _, h in events])
        return True

    def requeue(self, tid, version, events):
        """Jadwalkan ulang event yang gagal dikirim (dipakai pada siklus berikutnya)."""
        for when, h in events:
            heapq.heappush(self.heap, (when, tid, h, version))

    def cycle(self, now, send):
        sent = 0
        retry = []
        for tid, ver, evs in self.collect(now):
            due = tuple(sorted(h for _, h in evs))
            if send(tid, due, now):
                if self.commit(tid, ver, evs):
                    sent += 1
            else:
                retry.append((tid, ver, evs))
        for tid, ver, evs in retry:  # setelah loop: tidak di-pop ulang pada siklus yang sama
            self.requeue(tid, ver, evs)
        return sent

    def heap_ok(self):
        """Periksa invarian min-heap: setiap induk <= anak."""
        h = self.heap
        return all(h[(i - 1) // 2] <= h[i] for i in range(1, len(h)))
