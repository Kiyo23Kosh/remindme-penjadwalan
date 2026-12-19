"""Cakupan baris dan cabang tanpa pustaka tambahan, memakai sys.monitoring (PEP 669, Python >= 3.12).

Denominator
  * Baris  : semua nomor baris pada tabel baris bytecode (co_lines) dari tiap modul produksi
             (termasuk baris def/class dan blok `if __name__ == "__main__"`).
  * Cabang : setiap instruksi percabangan bytecode (POP_JUMP_IF_*, FOR_ITER) memiliki 2 arc
             (lanjut / lompat). Kondisi `a and b` menghasilkan beberapa instruksi, sehingga ukuran ini
             mendekati *condition coverage* tingkat bytecode, bukan cabang tingkat sumber.
  * Eksepsi (try/except) tidak dihitung sebagai arc; dicakup oleh cakupan baris.
Alat ini tidak melacak proses anak (multiprocessing); uji dua pekerja berjalan di proses anak.
"""
import ast
import csv
import dis
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
BASELINE = ["app.py", "reminder.py", "mailer.py", "db.py", "config.py"]
EXTENDED = BASELINE + ["scheduling.py", "heap_reminder.py"]
BRANCH_OPS = {"POP_JUMP_IF_TRUE", "POP_JUMP_IF_FALSE", "POP_JUMP_IF_NONE", "POP_JUMP_IF_NOT_NONE", "FOR_ITER"}

targets = {os.path.join(ROOT, f): f for f in EXTENDED}


def main_block_lines(path):
    tree = ast.parse(open(path, encoding="utf8").read())
    out = set()
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare) \
                and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
            out |= set(range(node.lineno, node.end_lineno + 1))
    return out


def static(path):
    code = compile(open(path, encoding="utf8").read(), path, "exec")
    lines, arcs = set(), {}

    def walk(c):
        for _, _, ln in c.co_lines():
            if ln:
                lines.add(ln)
        for ins in dis.get_instructions(c):
            if ins.opname in BRANCH_OPS:
                ln = ins.positions.lineno if ins.positions else None
                key = (c.co_qualname, c.co_firstlineno, ins.offset)
                arcs[key] = (ln, ins.argval)
        for k in c.co_consts:
            if isinstance(k, types.CodeType):
                walk(k)

    walk(code)
    return lines, arcs


def run():
    mon = sys.monitoring
    tool = mon.COVERAGE_ID
    mon.use_tool_id(tool, "cov")
    hit_lines = {f: set() for f in targets}
    hit_arcs = {f: set() for f in targets}

    def on_line(code, line):
        f = code.co_filename
        if f in hit_lines:
            hit_lines[f].add(line)
        return mon.DISABLE if f not in hit_lines else None

    def on_branch(code, src, dst):
        f = code.co_filename
        if f in hit_arcs:
            hit_arcs[f].add((code.co_qualname, code.co_firstlineno, src, dst))
        else:
            return mon.DISABLE

    mon.register_callback(tool, mon.events.LINE, on_line)
    mon.register_callback(tool, mon.events.BRANCH, on_branch)
    mon.set_events(tool, mon.events.LINE | mon.events.BRANCH)
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
    result = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w")).run(suite)
    mon.set_events(tool, 0)
    mon.free_tool_id(tool)
    return result, hit_lines, hit_arcs


def summarize(files, hit_lines, hit_arcs, exclude_main=False):
    rows, miss_lines = [], {}
    for full, name in targets.items():
        if name not in files:
            continue
        lines, arcs = static(full)
        skip = main_block_lines(full) if exclude_main else set()
        lines -= skip
        hl = hit_lines[full] & lines
        total_arcs = covered_arcs = 0
        for (qn, fl, off), (ln, argval) in arcs.items():
            if ln in skip:
                continue
            total_arcs += 2
            seen = {dst >= argval for (q, f, s, dst) in hit_arcs[full] if (q, f, s) == (qn, fl, off)}
            covered_arcs += len(seen)
        rows.append((name, len(hl), len(lines), total_arcs and covered_arcs, total_arcs))
        miss_lines[name] = sorted(lines - hl)
    return rows, miss_lines


if __name__ == "__main__":
    result, hl, ha = run()
    print(f"uji: {result.testsRun} dijalankan, gagal={len(result.failures)}, galat={len(result.errors)}")
    os.makedirs("results", exist_ok=True)
    with open("results/coverage_summary.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["scope", "module", "lines_hit", "lines_total", "branch_arcs_hit", "branch_arcs_total"])
        for scope, files, exclude in (("baseline_5_modul", BASELINE, False), ("semua_7_modul", EXTENDED, False),
                                       ("baseline_tanpa_blok_main", BASELINE, True)):
            rows, miss = summarize(files, hl, ha, exclude)
            print(f"\n== {scope}")
            tl = tt = ta = tb = 0
            for name, a, b, c, d in rows:
                print(f"{name:18s} baris {a:3d}/{b:3d} = {100*a/b:6.2f}%   arc {c:3d}/{d:3d} = {100*c/d if d else 100:6.2f}%")
                w.writerow([scope, name, a, b, c, d])
                tl += a; tt += b; ta += c; tb += d
            print(f"{'TOTAL':18s} baris {tl:3d}/{tt:3d} = {100*tl/tt:6.2f}%   arc {ta:3d}/{tb:3d} = {100*ta/tb:6.2f}%")
            w.writerow([scope, "TOTAL", tl, tt, ta, tb])
            if scope == "semua_7_modul":
                with open("results/coverage_uncovered_lines.txt", "w") as fh2:
                    for name, ml in miss.items():
                        fh2.write(f"{name}: {ml}\n")
                        print(name, "belum tercakup:", ml)
