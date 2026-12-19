"""Uji mutasi: suntikkan bug ke HeapScheduler, pastikan uji pembeda menangkapnya."""
import heapq
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scheduling import HOUR, HeapScheduler  # noqa: E402
from tests.test_scheduling import differential  # noqa: E402


def mk(name, **methods):
    return name, type("Mutant", (HeapScheduler,), methods)


def collect_no_version(self, now):
    heap, groups = self.heap, {}
    while heap and heap[0][0] <= now:
        when, tid, h, ver = heapq.heappop(heap)
        t, rec = self.tasks.get(tid), self.history.get(tid)
        if t is None or t.done or t.deadline <= now or (rec is not None and h in rec):
            continue
        groups.setdefault(tid, (ver, []))[1].append((when, h))
    return [(tid, ver, evs) for tid, (ver, evs) in groups.items()]


def collect_strict(self, now):  # '<' bukan '<=' pada ambang
    heap, groups = self.heap, {}
    while heap and heap[0][0] < now:
        when, tid, h, ver = heapq.heappop(heap)
        t, rec = self.tasks.get(tid), self.history.get(tid)
        if t is None or t.version != ver or t.done or t.deadline <= now or (rec is not None and h in rec):
            continue
        groups.setdefault(tid, (ver, []))[1].append((when, h))
    return [(tid, ver, evs) for tid, (ver, evs) in groups.items()]


def collect_no_deadline(self, now):  # tidak memeriksa now < deadline
    heap, groups = self.heap, {}
    while heap and heap[0][0] <= now:
        when, tid, h, ver = heapq.heappop(heap)
        t, rec = self.tasks.get(tid), self.history.get(tid)
        if t is None or t.version != ver or t.done or (rec is not None and h in rec):
            continue
        groups.setdefault(tid, (ver, []))[1].append((when, h))
    return [(tid, ver, evs) for tid, (ver, evs) in groups.items()]


def collect_no_done(self, now):  # tidak memeriksa status selesai
    heap, groups = self.heap, {}
    while heap and heap[0][0] <= now:
        when, tid, h, ver = heapq.heappop(heap)
        t, rec = self.tasks.get(tid), self.history.get(tid)
        if t is None or t.version != ver or t.deadline <= now or (rec is not None and h in rec):
            continue
        groups.setdefault(tid, (ver, []))[1].append((when, h))
    return [(tid, ver, evs) for tid, (ver, evs) in groups.items()]


def no_requeue(self, tid, version, events):  # event gagal hilang
    pass


def changed_ignore_undone(self, t):  # lupa re-push saat batal selesai / edit
    if t.done or t.version > 0 and False:
        return
    if t.version > 1:
        return
    rec = self.history.get(t.id)
    for h in t.hours:
        if rec is None or h not in rec:
            heapq.heappush(self.heap, (t.deadline - h * HOUR, t.id, h, t.version))


def record_all_skipped(self, task_id, due):  # semua tahap ditandai 'terkirim' (tak ada skipped)
    rec = self.history.setdefault(task_id, {})
    for h in due:
        rec.setdefault(h, False)


def push_wrong_key(self, t):  # kunci heap memakai deadline, bukan waktu event
    if t.done:
        return
    rec = self.history.get(t.id)
    for h in t.hours:
        if rec is None or h not in rec:
            heapq.heappush(self.heap, (t.deadline, t.id, h, t.version))


def commit_no_group(self, tid, version, events):  # mencatat hanya satu tahap
    t = self.tasks.get(tid)
    if t is None or t.version != version:
        return False
    self._record(tid, [events[0][1]])
    return True


MUTANTS = [
    mk("M1 abaikan versi (lazy invalidation hilang)", collect=collect_no_version),
    mk("M2 ambang '<' bukan '<='", collect=collect_strict),
    mk("M3 tak cek now < deadline", collect=collect_no_deadline),
    mk("M4 tak cek status selesai", collect=collect_no_done),
    mk("M5 event gagal tidak dijadwalkan ulang", requeue=no_requeue),
    mk("M6 tak re-push setelah edit ke-2 dst", _changed=changed_ignore_undone),
    mk("M7 flag skipped tidak diisi", _record=record_all_skipped),
    mk("M8 kunci heap = tenggat, bukan waktu event", _changed=push_wrong_key),
    mk("M9 hanya satu tahap dicatat", commit=commit_no_group),
]


def killed(cls):
    for seed in range(400):
        try:
            differential(seed, heap_cls=cls)
        except Exception:
            return True
    return False


if __name__ == "__main__":
    n = 0
    for name, cls in MUTANTS:
        k = killed(cls)
        n += k
        print(f"{'TERTANGKAP' if k else 'LOLOS     '}  {name}")
    print(f"skor mutasi: {n}/{len(MUTANTS)}")
