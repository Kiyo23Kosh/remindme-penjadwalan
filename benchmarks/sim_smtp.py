"""SIMULASI latensi pengiriman SMTP serial (bukan pengukuran; tidak ada email dikirim).

Model: penjadwal memanggil siklus, memproses semua kelompok jatuh tempo secara serial (tiap percobaan
memakan s detik, gagal dengan peluang p dan dicoba lagi pada siklus berikutnya), lalu tidur `interval`
detik (seperti start_scheduler). Kebijakan urutan: scan = menurut task_id; heap = menurut waktu event terkecil.
Keluaran per konfigurasi/seed: keterlambatan (selesai - waktu event tertua), pesan yang tidak berguna
(selesai >= tenggat atau tidak pernah terkirim), backlog maksimum, throughput, percobaan ulang.
"""
import argparse, csv, os, random, statistics, sys

HOUR = 3600
DAY = 86400


def simulate(n, s, p, policy, seed, interval=60, horizon_days=10):
    rng = random.Random(seed)
    tasks = []  # (id, deadline)
    ids = list(range(1, n + 1))
    rng.shuffle(ids)  # id tidak berkorelasi dengan tenggat
    for tid in ids:
        tasks.append((tid, rng.uniform(72 * HOUR, horizon_days * DAY)))
    deadline = dict(tasks)
    events = sorted((d - h * HOUR, tid) for tid, d in tasks for h in (72, 24, 3))
    fail_rng = random.Random(seed ^ 0xFA11)
    pending = {}   # tid -> list waktu event yang belum terkirim
    nxt, clock = 0, 0.0
    lateness, useless, retries, max_backlog, sent_msgs, busy = [], 0, 0, 0, 0, 0.0
    lost_events = 0
    end = horizon_days * DAY + 3 * DAY
    while clock < end and (nxt < len(events) or pending):
        while nxt < len(events) and events[nxt][0] <= clock:  # event jatuh tempo
            when, tid = events[nxt]
            pending.setdefault(tid, []).append(when)
            nxt += 1
        for tid in [t for t in pending if deadline[t] <= clock]:  # tenggat lewat sebelum terkirim
            lost_events += len(pending.pop(tid))
        groups = list(pending.items())
        if policy == "scan":
            groups.sort(key=lambda kv: kv[0])
        else:
            groups.sort(key=lambda kv: (min(kv[1]), kv[0]))
        max_backlog = max(max_backlog, len(groups))
        t = clock
        for tid, evs in groups:
            t += s
            busy += s
            if fail_rng.random() < p:
                retries += 1
                continue
            lateness.append(t - min(evs))
            sent_msgs += 1
            if t >= deadline[tid]:
                useless += 1
            del pending[tid]
        clock = t + interval
    lost_events += sum(len(v) for v in pending.values())
    total_msgs = sent_msgs + (0)  # pesan terkirim
    lateness.sort()
    q = lambda f: lateness[min(len(lateness) - 1, int(f * len(lateness)))] if lateness else 0
    return dict(msgs=sent_msgs, lost_events=lost_events, useless=useless, retries=retries, max_backlog=max_backlog,
                mean_late=statistics.mean(lateness) if lateness else 0, p95_late=q(0.95), max_late=lateness[-1] if lateness else 0,
                utilization=busy / (clock if clock else 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--out", default="results/sim_smtp_raw.csv")
    a = ap.parse_args()
    os.makedirs("results", exist_ok=True)
    fields = ["N", "service_s", "fail_p", "policy", "seed", "msgs", "lost_events", "useless", "retries", "max_backlog",
              "mean_late", "p95_late", "max_late", "utilization"]
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fields)
        w.writeheader()
        for n in (1000, 10000, 50000):
            for s in (0.12, 1.0, 20.0):
                for p in (0.0, 0.1):
                    for policy in ("scan", "heap"):
                        for seed in range(a.seeds):
                            r = simulate(n, s, p, policy, 1000 + seed)
                            w.writerow({"N": n, "service_s": s, "fail_p": p, "policy": policy, "seed": 1000 + seed, **r})
                    fh.flush()
                    print("selesai", n, s, p, flush=True)
