"""Diagram struktur heap dan alur pembanding (untuk naskah)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle, Polygon
plt.rcParams["font.family"] = "Liberation Serif"
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def box(ax, x, y, w, h, text, fc="#fff", ec="#222", fs=9, bold=False, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.1, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal", linespacing=1.2)


def arrow(ax, p, q, text=None, dx=0, dy=0.1, style="-|>"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=10, lw=1.0, color="#222"))
    if text:
        ax.text((p[0] + q[0]) / 2 + dx, (p[1] + q[1]) / 2 + dy, text, ha="center", fontsize=8, style="italic")


# ---- struktur heap ----
fig, ax = plt.subplots(figsize=(6.6, 3.5)); ax.set_xlim(0, 12); ax.set_ylim(0, 6.6); ax.axis("off")
# event: (waktu relatif jam, task, h, versi)
nodes = {0: ("(0,5; 3; 72; v1)", 6.0, 5.8), 1: ("(2; 1; 72; v0)", 3.0, 4.3), 2: ("(4; 2; 72; v2)", 9.0, 4.3),
         3: ("(7; 3; 24; v1)", 1.5, 2.8), 4: ("(9; 1; 24; v0)", 4.5, 2.8), 5: ("(8; 2; 24; v1)", 7.5, 2.8), 6: ("(20; 3; 3; v1)", 10.5, 2.8)}
for child, parent in ((1, 0), (2, 0), (3, 1), (4, 1), (5, 2), (6, 2)):
    ax.plot([nodes[parent][1], nodes[child][1]], [nodes[parent][2] - 0.25, nodes[child][2] + 0.25], color="#555", lw=1)
for i, (txt, x, y) in nodes.items():
    stale = i in (5,)
    root = i == 0
    ax.add_patch(FancyBboxPatch((x - 1.15, y - 0.28), 2.3, 0.56, boxstyle="round,pad=0.02,rounding_size=0.1",
                                fc="#ffe9a8" if root else ("#eeeeee" if stale else "#fff"), ec="#222", lw=1.2 if root else 1, ls="--" if stale else "-"))
    ax.text(x, y, txt, ha="center", va="center", fontsize=8)
ax.text(6.0, 6.35, "akar = event dengan waktu minimum; kunci = (jam dari now; task_id; h; versi)", ha="center", fontsize=8.5, style="italic")
ax.text(9.0, 3.85 - 1.55, "usang (versi lama, dibuang saat di-pop)", ha="center", fontsize=7.5, color="#555")
# larik
ax.text(0.2, 1.55, "Larik (indeks 0..6):", fontsize=8.5, fontweight="bold")
for i, (txt, _, _) in nodes.items():
    x0 = 0.2 + i * 1.68
    ax.add_patch(FancyBboxPatch((x0, 0.45), 1.6, 0.7, boxstyle="square,pad=0", fc="#ffe9a8" if i == 0 else ("#eeeeee" if i == 5 else "#fff"), ec="#222", lw=1))
    ax.text(x0 + 0.8, 0.8, txt.replace("; ", ";\n", 1), ha="center", va="center", fontsize=6.3, linespacing=1.1)
    ax.text(x0 + 0.8, 0.28, str(i), ha="center", fontsize=7)
ax.text(11.6, 1.2, "anak: 2i+1, 2i+2\ninduk: (i−1) div 2", ha="right", fontsize=7.5)
plt.tight_layout(); plt.savefig("results/fig_heap.png", dpi=220, bbox_inches="tight"); plt.close()

# ---- alur pembanding ----
fig, ax = plt.subplots(figsize=(6.6, 4.1)); ax.set_xlim(0, 12); ax.set_ylim(0, 8.2); ax.axis("off")
ax.text(2.7, 7.85, "A. Periodic scan (baseline)", ha="center", fontsize=9.5, fontweight="bold")
ax.text(9.3, 7.85, "B. Min-heap (pembanding)", ha="center", fontsize=9.5, fontweight="bold")
box(ax, 0.4, 6.4, 4.6, 0.9, "Ambil tugas aktif\n(done = 0, deadline > now)", "#e8f0fe")
box(ax, 0.4, 5.0, 4.6, 0.9, "Untuk tiap tugas aktif, hitung\ntahap jatuh tempo (jam belum di riwayat,\nnow ≥ deadline − jam)", "#e8f0fe", fs=8.5)
box(ax, 7.0, 6.4, 4.6, 0.9, "Selama akar heap ≤ now:\npop event", "#fdecea")
box(ax, 7.0, 5.0, 4.6, 0.9, "Validasi: versi sama, belum selesai,\nnow < deadline, belum tercatat\n(usang → dibuang)", "#fdecea", fs=8.5)
arrow(ax, (2.7, 6.4), (2.7, 5.9)); arrow(ax, (9.3, 6.4), (9.3, 5.9))
box(ax, 3.4, 3.4, 5.2, 0.9, "Kelompokkan per tugas;\nsatu email per tugas per siklus", "#e6f4ea", bold=True)
arrow(ax, (2.7, 5.0), (4.6, 4.3)); arrow(ax, (9.3, 5.0), (7.4, 4.3))
box(ax, 3.4, 2.0, 5.2, 0.9, "Kirim email", "#e6f4ea")
arrow(ax, (6.0, 3.4), (6.0, 2.9))
box(ax, 0.4, 0.3, 4.6, 1.0, "Berhasil: catat semua tahap\n(terkecil = terkirim, lainnya = dilewati)", "#e6f4ea", fs=8.5)
box(ax, 7.0, 0.3, 4.6, 1.0, "Gagal: scan — coba lagi di siklus\nberikut; heap — push ulang event\nsetelah loop selesai", "#fff4d6", fs=8.5)
arrow(ax, (5.0, 2.0), (3.2, 1.3), "ya", dx=-0.3); arrow(ax, (7.0, 2.0), (8.8, 1.3), "tidak", dx=0.35)
ax.text(6.0, 1.55, "berhasil?", ha="center", fontsize=8)
plt.tight_layout(); plt.savefig("results/fig_alur_pembanding.png", dpi=220, bbox_inches="tight"); plt.close()
print("ok")
