"""Pembangkit dataset sintetis deterministik (seed tercatat) untuk benchmark scan vs heap.

Definisi proporsi jatuh tempo rho: porsi *tugas aktif* yang memiliki >= 1 tahap eligible pada siklus
yang diukur. Komposisi: 10% tugas selesai, 10% tugas lewat tenggat, 80% aktif. 80% tugas memilih
ketiga tahap {72,24,3}; 20% memilih subset acak tak kosong.
"""
import random

HOUR = 3600
BASE = 1_800_000_000  # kelipatan 60 detik
NOW = BASE + 30  # siklus diukur pada detik ke-30 (bukan kelipatan menit)
FULL = (72, 24, 3)


def dataset(n, rho, seed):
    """Kembalikan (daftar tugas (id, deadline, hours, done), jumlah event jatuh tempo, jumlah tugas jatuh tempo)."""
    rng = random.Random(seed)
    n_done, n_exp = round(0.10 * n), round(0.10 * n)
    n_active = n - n_done - n_exp
    n_due = round(rho * n_active)
    kinds = ["done"] * n_done + ["exp"] * n_exp + ["due"] * n_due + ["idle"] * (n_active - n_due)
    rng.shuffle(kinds)
    tasks, due_events, due_tasks = [], 0, 0
    for i, kind in enumerate(kinds, 1):
        hours = FULL if rng.random() < 0.8 else tuple(rng.sample(FULL, rng.randint(1, 3)))
        # semua tenggat = BASE + kelipatan menit; siklus diukur pada NOW = BASE + 30 detik
        if kind == "exp":
            deadline = BASE - rng.randint(1, 30 * 24 * 60) * 60
        elif kind == "idle":
            deadline = BASE + (72 * 60 + 1 + rng.randint(0, 30 * 24 * 60)) * 60  # tahap 72 jam belum tiba
        else:  # 'due' dan 'done': pilih satu tahap h; tenggat di dalam jendela h agar tahap itu jatuh tempo
            h = rng.choice(hours)
            deadline = BASE + rng.randint(10, h * 60) * 60
        tasks.append((i, deadline, hours, kind == "done"))
        if kind == "due":
            k = sum(1 for h in hours if NOW >= deadline - h * HOUR)
            assert k >= 1
            due_events += k
            due_tasks += 1
    return tasks, due_events, due_tasks
