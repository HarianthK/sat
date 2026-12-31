# Run: python test_sat.py. Every SAT answer is checked clause by clause; every UNSAT one against brute force or mathematics.
import bisect
import bz2
import faulthandler
import gzip
import lzma
import os
import random
import subprocess
import sys
import time

import sat

BUDGET = 200000  # conflicts; a broken solver that loops fails here instead of hanging
started = time.perf_counter()
faulthandler.dump_traceback_later(600, exit=True)  # a hang fails, with a traceback; 600s leaves room for a busy machine


def satisfies(model, nvars, clauses):
    # Shares nothing with the solver: a plain set of true literals, one per variable.
    true = set(model)
    assert len(model) == nvars and all(abs(l) == i for i, l in enumerate(model, 1)), "not one value per variable"
    return all(any(l in true for l in c) for c in clauses)


def all_models(nvars, clauses):
    # Brute force. A clause is false exactly when its variables' bits match one pattern.
    tests = []
    for c in clauses:
        mask = pattern = 0
        for l in c:
            mask |= 1 << (abs(l) - 1)
            if l < 0:
                pattern |= 1 << (abs(l) - 1)
        tests.append((mask, pattern))
    found = []
    for a in range(1 << nvars):
        if all(a & m != p for m, p in tests):
            found.append([v if a >> (v - 1) & 1 else -v for v in range(1, nvars + 1)])
    return found


def random_3sat(rng, nvars, nclauses):
    return [[v if rng.random() < 0.5 else -v for v in rng.sample(range(1, nvars + 1), 3)] for _ in range(nclauses)]


class Checked(sat.Solver):
    # Checks every reduction from outside: what was deleted, what stayed, and every watch list.
    rounds = deleted = removed = 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.originals = list({id(c): c for w in self.watches for c in w}.values())
        self.true_lbd = {}  # id -> (clause, LBD); holding the clause keeps its id unique
        self.gap = 0

    def levels(self, clause):
        # Levels read off the trail and decision points instead of the solver's level array.
        where = {abs(l): i for i, l in enumerate(self.trail)}
        return [bisect.bisect_right(self.limits, where[abs(l)]) for l in clause]

    def analyze(self, conflict):
        learnt, back = super().analyze(conflict)
        levels = self.levels(learnt)
        self.true_lbd[id(learnt)] = learnt, len(set(levels))
        assert back == max(levels[1:], default=0), f"jumped to {back} with {learnt} at levels {levels}"
        return learnt, back

    def minimize(self, learnt):
        # Recomputed another way: one pass up the trail collects every variable that follows from the clause,
        # and a literal goes exactly when all of its reason does. DOCS.md says why that is the same set.
        before = list(learnt)
        after = super().minimize(learnt)
        follows = {abs(l) for l in before}
        start = self.limits[0] if self.limits else len(self.trail)
        for i, lit in enumerate(self.trail):
            r = self.reason[abs(lit)]
            if i < start or r is not None and all(abs(q) in follows for q in r if q != lit):
                follows.add(abs(lit))
        want = [before[0]] + [q for q in before[1:] if self.reason[abs(q)] is None
                              or not all(abs(r) in follows for r in self.reason[abs(q)] if r != q)]
        assert set(after) <= set(before) and after[0] == before[0], f"minimized {before} to {after}"
        levels = self.levels(after)
        assert levels.count(len(self.limits)) == 1 and levels[0] == len(self.limits), f"{after} at levels {levels}"
        assert set(levels) == set(self.levels(before)), f"minimizing {before} to {after} emptied a level"
        assert sorted(after) == sorted(want), f"minimized {before} to {after}, should be {want}"
        Checked.removed += len(before) - len(after)
        return after

    def reduce(self):
        lbd = lambda c: self.true_lbd[id(c)][1]
        assert self.lbds == [lbd(c) for c in self.learnts], "stored LBDs are not the number of levels"
        before = list(self.learnts)
        locked = {id(self.reason[abs(l)]) for l in self.trail if self.reason[abs(l)] is not None}
        super().reduce()
        gap, self.gap = self.gap, self.next_reduce - self.stats["conflicts"]
        assert self.gap > gap, f"the interval between reductions went from {gap} to {self.gap}, not up"
        alive = {id(c) for c in self.learnts}
        assert alive <= {id(c) for c in before}, "a clause appeared during a reduction"
        removed = [c for c in before if id(c) not in alive]
        assert not any(id(c) in locked for c in removed), "deleted a clause that is the reason for an assignment"
        assert all(lbd(c) > 2 for c in removed), "deleted a glue clause"
        free = [lbd(c) for c in self.learnts if lbd(c) > 2 and id(c) not in locked]
        assert not removed or not free or min(map(lbd, removed)) >= max(free), "kept a worse clause than one deleted"
        protected = sum(lbd(c) <= 2 or id(c) in locked for c in before)
        assert len(removed) >= len(before) // 2 - protected, f"deleted {len(removed)} of {len(before)}"
        # Every original and kept clause is watched exactly at its first two literals, and nothing else is.
        live = self.originals + [c for c in self.learnts if len(c) > 1]
        want = sorted((id(c), c[j] + self.n) for c in live for j in (0, 1))
        have = sorted((id(c), i) for i, w in enumerate(self.watches) for c in w)
        assert have == want, "the watch lists do not match the clauses that should be there"
        Checked.rounds += 1
        Checked.deleted += len(removed)


def run(nvars, clauses, label):
    # Every run deletes clauses far more often than the solver does, so the small formulas reduce too.
    solver = Checked(nvars, clauses, reduce_first=10, reduce_inc=5)
    model = solver.solve(BUDGET)
    if model is not None:
        assert satisfies(model, nvars, clauses), f"{label}: CDCL's model breaks a clause"
    return model, solver


# DIMACS: comments, a clause spread over lines, two on one line, and SATLIB's "%" ending.
text = """c a comment
c another
p cnf 5 4
1 -2
  3 0 -4 0
5 -1 0
2 0
%
0
"""
assert sat.parse_dimacs(text) == (5, [[1, -2, 3], [-4], [5, -1], [2]]), sat.parse_dimacs(text)
assert sat.parse_dimacs("p cnf 3 0\n") == (3, [])
for bad, reason in (("1 2 0\n", "before"), ("p cnf 2 1\n1 3 0\n", "past"),
                    ("p cnf 2 1\n1 x 0\n", "not a literal"), ("p cnf 2 1\n1 2\n", "closing 0"), ("c only\n", "no 'p cnf'"),
                    # What Python's int() reads as a number and DIMACS does not: 1_2 was taken for 12.
                    ("p cnf 12 1\n1_2 0\n", "not a literal"), ("p cnf 2 1\n+1 0\n", "not a literal"),
                    ("p cnf 2 1\n١ 0\n", "not a literal"), ("p cnf 2 1\n--1 0\n", "not a literal"),
                    ("p cnf 2 x\n1 0\n", "not a 'p cnf"), ("p cnf 1_0 1\n1 0\n", "not a 'p cnf"),
                    # A second header used to replace the first, so "p cnf 9" let in a literal the first forbade.
                    ("p cnf 2 1\n1 0\np cnf 9 1\n9 0\n", "second 'p cnf'")):
    try:
        sat.parse_dimacs(bad)
        raise AssertionError(f"accepted {bad!r}")
    except ValueError as e:
        assert reason in str(e), f"wanted {reason!r}, got {e!r}"
# Editors on Windows may start a file with a byte-order mark, and a comment may hold any bytes.
assert sat.parse_dimacs("﻿p cnf 2 1\n1 -2 0\n") == (2, [[1, -2]])
with open("t-bytes.cnf", "wb") as f:
    f.write(b"\xef\xbb\xbfc caf\xe9 in Latin-1\np cnf 2 1\n1 -2 0\n")
try:
    assert sat.parse_dimacs(sat.read_cnf("t-bytes.cnf")) == (2, [[1, -2]])
finally:
    os.remove("t-bytes.cnf")
print("DIMACS parsed, and broken files refused with a reason")

# Random 3-SAT around the phase transition, 4.26 clauses per variable, against brute force.
# Every learned clause must also hold in every model: learning may only say what the formula implies.
rng = random.Random(2026)
counts = {"SAT": 0, "UNSAT": 0}
for nvars in range(4, 15):
    for trial in range(30):
        clauses = random_3sat(rng, nvars, round(4.26 * nvars))
        label = f"random {nvars} vars #{trial}"
        truth = all_models(nvars, clauses)
        model, solver = run(nvars, clauses, label)
        assert (model is not None) == bool(truth), f"{label}: CDCL says {model is not None}, brute force {bool(truth)}"
        for learnt, _ in solver.true_lbd.values():  # every clause learned, deleted ones too
            assert all(any(l in set(m) for l in learnt) for m in truth), f"{label}: learned {learnt}, not implied"
        theirs = sat.dpll(nvars, clauses)
        assert (theirs is not None) == bool(truth), f"{label}: DPLL disagrees with brute force"
        if theirs is not None:
            assert satisfies(theirs, nvars, clauses), f"{label}: DPLL's model breaks a clause"
        counts["SAT" if truth else "UNSAT"] += 1
print(f"330 random 3-SAT instances agree with brute force: {counts['SAT']} SAT, {counts['UNSAT']} UNSAT")

# Bigger ones, past brute force: CDCL and DPLL must agree, and these are big enough to restart.
for nvars in (30, 40, 50):
    for trial in range(6):
        clauses = random_3sat(rng, nvars, round(4.26 * nvars))
        model, _ = run(nvars, clauses, f"random {nvars} vars #{trial}")
        assert (model is None) == (sat.dpll(nvars, clauses) is None), f"random {nvars} #{trial}: CDCL and DPLL disagree"
print("18 random instances of 30 to 50 variables: CDCL and DPLL agree")


# Pigeonhole: n+1 pigeons in n holes cannot fit, by counting; n pigeons in n holes can.
def pigeonhole(pigeons, holes):
    var = lambda p, h: p * holes + h + 1
    clauses = [[var(p, h) for h in range(holes)] for p in range(pigeons)]
    for h in range(holes):
        for p in range(pigeons):
            clauses += [[-var(p, h), -var(q, h)] for q in range(p + 1, pigeons)]
    return pigeons * holes, clauses


for n in range(1, 8):
    nvars, clauses = pigeonhole(n + 1, n)
    model, solver = run(nvars, clauses, f"pigeonhole {n + 1} into {n}")
    assert model is None, f"fitted {n + 1} pigeons into {n} holes"
    if n == 7:
        stats = solver.stats
        assert stats["restarts"] > 0, "a search of thousands of conflicts never restarted"
        assert stats["learned"] == stats["conflicts"] - 1 and stats["decisions"] > 0, stats
        assert solver.bump_by > 1, "thousands of conflicts and the activity never decayed"
        assert stats["propagations"] > stats["conflicts"], "propagations not counted"
    if n <= 5:
        assert sat.dpll(nvars, clauses) is None, f"DPLL fitted {n + 1} pigeons into {n} holes"
    nvars, clauses = pigeonhole(n, n)
    model, _ = run(nvars, clauses, f"pigeonhole {n} into {n}")
    assert model is not None, f"could not fit {n} pigeons into {n} holes"
    holes = [h for p in range(n) for h in range(n) if p * n + h + 1 in set(model)]
    assert sorted(holes) == list(range(n)), f"{n} pigeons: holes {holes}"
print(f"pigeonhole: n+1 into n refused for n = 1 to 7 ({stats['conflicts']} conflicts for 8 into 7, deleting every few), "
      "n into n placed")


# N-queens: impossible for 2 and 3, possible from 4 up. The board is checked as a board, not as clauses.
def board_ok(model, n):
    on = set(model)
    queens = [(r, c) for r in range(n) for c in range(n) if r * n + c + 1 in on]
    if len(queens) != n:
        return False
    return all(r1 != r2 and c1 != c2 and abs(r1 - r2) != abs(c1 - c2)
               for i, (r1, c1) in enumerate(queens) for r2, c2 in queens[i + 1:])


for n in range(1, 13):
    nvars, clauses = sat.queens(n)
    model, _ = run(nvars, clauses, f"{n} queens")
    assert (model is None) == (n in (2, 3)), f"{n} queens: wrong answer"
    if model is not None:
        assert board_ok(model, n), f"{n} queens: two queens attack each other"


# Count every solution by forbidding each one found; the counts are known: 10, 4, 40, 92.
def count(nvars, clauses, limit=100):
    found = []
    while len(found) <= limit:
        model, _ = run(nvars, clauses + [[-l for l in m] for m in found], "counting")
        if model is None:
            return found
        found.append(model)
    return found


for n, known in ((5, 10), (6, 4), (7, 40), (8, 92)):
    found = count(*sat.queens(n))
    assert len(found) == known and all(board_ok(m, n) for m in found), f"{n} queens: {len(found)} solutions, not {known}"
print("N-queens: none for 2 and 3, a valid board for 1 and 4 to 12, and 10, 4, 40, 92 solutions for 5 to 8")

# Sudoku: each must come back as its known solution, and as the only one.
PUZZLES = {
    "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79":
    "534678912672195348198342567859761423426853791713924856961537284287419635345286179",
    "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4..":
    "812753649943682175675491283154237896369845721287169534521974368438526917796318452",
}
for puzzle, known in PUZZLES.items():
    nvars, clauses = sat.sudoku(puzzle)
    found = count(nvars, clauses)
    assert len(found) == 1, f"{len(found)} solutions to {puzzle}"
    grid = sat.sudoku_grid(found[0])
    assert grid == known, f"solved {puzzle} as {grid}"
print("both sudokus solved as their known solutions, and only those")

# The heuristic. Luby's sequence, then decay: of two variables bumped once each, the later one
# must be picked first, which is the whole point of decaying the older bumps.
assert [sat.luby(i) for i in range(1, 16)] == [1, 1, 2, 1, 1, 2, 4, 1, 1, 2, 1, 1, 2, 4, 8], "not the Luby sequence"
s = sat.Solver(3, [[1, 2, 3]])
s.bump(1)
s.decay_activity()
s.bump(2)
s.decay_activity()
s.rebuild_heap()
assert abs(s.pick()) == 2, "an older bump counted as much as a newer one"
print("Luby sequence right, and recent conflicts outrank old ones")


# After each conflict the learned clause must have exactly one literal from the conflict's level
# (the first UIP), and the solver must jump back to the highest level among the others, not one level.
class Watched(sat.Solver):
    def analyze(self, conflict):
        here = len(self.limits)
        learnt, back = super().analyze(conflict)
        levels = [self.level[abs(l)] for l in learnt]
        assert levels.count(here) == 1 and levels[0] == here, f"learned {learnt} at levels {levels}, conflict at {here}"
        assert back == max(levels[1:], default=0), f"jumped to {back}, levels {levels}"
        self.jumps += here - back > 1
        return learnt, back


rng = random.Random(7)
jumps = 0
for nvars in (40, 60):
    for trial in range(3):
        clauses = random_3sat(rng, nvars, round(4.26 * nvars))
        s = Watched(nvars, clauses)
        s.jumps = 0
        model = s.solve(BUDGET)
        assert model is None or satisfies(model, nvars, clauses)
        jumps += s.jumps
assert jumps > 0, "never jumped back more than one level"
print(f"every learned clause asserts one literal at the first UIP; {jumps} jumps went back more than one level")

# Bumping is what makes CDCL fast on random formulas: these three take about 1,500 conflicts with it
# and about 8,000 without, measured. The budget sits between.
rng = random.Random(7)
for _ in range(3):
    random_3sat(rng, 100, 426)  # skipped, so the next three are the formulas measured
spent = 0
for trial in range(3):
    clauses = random_3sat(rng, 125, 532)
    s = sat.Solver(125, clauses)
    model = s.solve(BUDGET)
    assert model is None or satisfies(model, 125, clauses)
    spent += s.stats["conflicts"]
assert spent < 4000, f"three 125-variable formulas took {spent} conflicts"
print(f"three 125-variable random formulas in {spent} conflicts")

# The solver's own schedule (first reduction at 2,000 conflicts) on two 200-variable formulas of
# 8,000 to 16,000 conflicts, checked at every reduction, and their models checked clause by clause.
rng = random.Random(1)
for _ in range(3):
    random_3sat(rng, 175, 746)  # skipped: these two are the ones measured in DOCS.md
long_rounds = 0
for trial in range(2):
    clauses = random_3sat(rng, 200, 852)
    s = Checked(200, clauses)
    model = s.solve(BUDGET)
    assert model is not None and satisfies(model, 200, clauses), f"200 variables #{trial}: no valid model"
    long_rounds += s.stats["reductions"]
assert long_rounds >= 6, f"only {long_rounds} reductions on the default schedule"
print(f"two 200-variable formulas satisfied on the default schedule, through {long_rounds} reductions")

# The command line, in SAT competition form: s and v lines, exit 10 or 20, and c lines with --stats.
nvars, clauses = sat.queens(6)
with open("t-sat.cnf", "w") as f:
    f.write(f"c six queens\np cnf {nvars} {len(clauses)}\n" + "".join(" ".join(map(str, c)) + " 0\n" for c in clauses))
nvars2, clauses2 = pigeonhole(5, 4)
with open("t-unsat.cnf", "w") as f:
    f.write(f"p cnf {nvars2} {len(clauses2)}\n" + "".join(" ".join(map(str, c)) + " 0\n" for c in clauses2))
with open("t-bad.cnf", "w") as f:
    f.write("p cnf 2 1\n1 9 0\n")
try:
    for flags in ([], ["--dpll"], ["--no-minimize"]):
        out = subprocess.run([sys.executable, sat.__file__, "t-sat.cnf", "--stats"] + flags, capture_output=True, text=True)
        lines = out.stdout.splitlines()
        assert out.returncode == 10 and "s SATISFIABLE" in lines, out
        lits = [int(t) for line in lines if line.startswith("v ") for t in line.split()[1:]]
        assert lits[-1] == 0 and satisfies(lits[:-1], nvars, clauses), "the v lines do not satisfy the file"
        cdcl = () if flags == ["--dpll"] else ("learned", "minimized", "deleted")
        for key in ("decisions", "conflicts", "propagations", "time") + cdcl:
            assert any(line.startswith(f"c {key} ") for line in lines), f"--stats {flags} printed no {key}"
        if flags != ["--dpll"]:  # six queens minimizes one literal, unless told not to
            assert ("c minimized 0" in lines) == (flags == ["--no-minimize"]), f"--stats {flags}: minimized wrongly"
    out = subprocess.run([sys.executable, sat.__file__, "t-unsat.cnf"], capture_output=True, text=True)
    assert out.returncode == 20 and out.stdout.splitlines() == ["s UNSATISFIABLE"], out
    out = subprocess.run([sys.executable, sat.__file__, "t-bad.cnf"], capture_output=True, text=True)
    assert out.returncode == 1 and "past the 2 variables" in out.stderr and "Traceback" not in out.stderr, out
    # A board of 0 used to be taken for no board at all, and -1 printed a "solution".
    for n in ("0", "-1"):
        out = subprocess.run([sys.executable, sat.__file__, "--queens", n], capture_output=True, text=True)
        assert out.returncode == 2 and "1 by 1 or more" in out.stderr and not out.stdout, out
    # --count used to ignore --assume. Counted here by trying every assignment of 8 variables.
    import itertools
    pick = random.Random(11)
    for _ in range(20):
        cl = [[pick.choice((1, -1)) * pick.randint(1, 8) for _ in range(3)] for _ in range(12)]
        held = sorted({pick.choice((1, -1)) * v for v in pick.sample(range(1, 9), 2)}, key=abs)
        with open("t-count.cnf", "w") as f:
            f.write(f"p cnf 8 {len(cl)}\n" + "".join(" ".join(map(str, c)) + " 0\n" for c in cl))
        want = sum(all(any((l > 0) == bits[abs(l) - 1] for l in c) for c in cl + [[l] for l in held])
                   for bits in itertools.product((False, True), repeat=8))
        out = subprocess.run([sys.executable, sat.__file__, "t-count.cnf", "--count", "--assume", " ".join(map(str, held))],
                             capture_output=True, text=True)
        assert out.stdout.split() == ["c", "solutions", str(want)], (cl, held, out)
    os.remove("t-count.cnf")
    # Compressed copies, named .cnf so only the first bytes can say how to unpack them.
    with open("t-unsat.cnf", "rb") as f:
        plain = f.read()
    for codec in (gzip, lzma, bz2):
        with open("t-packed.cnf", "wb") as f:
            f.write(codec.compress(plain))
        out = subprocess.run([sys.executable, sat.__file__, "t-packed.cnf"], capture_output=True, text=True)
        assert out.returncode == 20 and out.stdout.splitlines() == ["s UNSATISFIABLE"], (codec.__name__, out)
        with open("t-packed.cnf", "wb") as f:
            f.write(codec.compress(plain)[:40])
        out = subprocess.run([sys.executable, sat.__file__, "t-packed.cnf"], capture_output=True, text=True)
        assert out.returncode == 1 and "Traceback" not in out.stderr, (codec.__name__, out)
        # Damaged in the middle, not cut short: gzip raises zlib.error here, which is no OSError.
        packed = bytearray(codec.compress(plain))
        packed[10] ^= 0xFF
        with open("t-packed.cnf", "wb") as f:
            f.write(packed)
        out = subprocess.run([sys.executable, sat.__file__, "t-packed.cnf"], capture_output=True, text=True)
        assert out.returncode == 1 and "Traceback" not in out.stderr, (codec.__name__, out)
    out = subprocess.run([sys.executable, sat.__file__, "--sudoku", "x" * 81], capture_output=True, text=True)
    assert out.returncode == 1 and "Traceback" not in out.stderr and "81 characters" in out.stderr, out
finally:
    for name in ("t-sat.cnf", "t-unsat.cnf", "t-bad.cnf", "t-packed.cnf"):
        if os.path.exists(name):
            os.remove(name)
print("the command line prints s and v lines, exits 10 or 20, reads gzip, xz and bzip2, and refuses a bad file")

# --cnf prints the formula instead of solving it: read back, it must be exactly the encoder's
# clauses, and that file must then be solved like any other (six queens: satisfiable, exit 10).
cnf = subprocess.run([sys.executable, sat.__file__, "--queens", "6", "--cnf"], capture_output=True, text=True)
assert cnf.returncode == 0 and "s " not in cnf.stdout, cnf.stdout[:200]
assert sat.parse_dimacs(cnf.stdout) == sat.queens(6), "the printed CNF is not the queens encoding"
with open("t-queens.cnf", "w") as f:
    f.write(cnf.stdout)
try:
    solved = subprocess.run([sys.executable, sat.__file__, "t-queens.cnf"], capture_output=True, text=True)
    assert solved.returncode == 10 and "s SATISFIABLE" in solved.stdout, solved.stdout[:200]
finally:
    os.remove("t-queens.cnf")
print("--cnf prints the encoding, and the printed file solves the same way")

# Counting: N queens has a known number of solutions for each N (OEIS A000170), and small random
# formulas must have exactly as many models as trying every assignment finds.
counts = [sat.count_models(*sat.queens(n)) for n in range(1, 9)]
assert counts == [1, 0, 0, 2, 10, 4, 40, 92], counts
rng = random.Random(9)
for _ in range(30):
    n = rng.randint(3, 9)
    cnf = [[rng.choice([-1, 1]) * rng.randint(1, n) for _ in range(3)] for _ in range(rng.randint(1, 3 * n))]
    brute = sum(all(any((lit > 0) == bool(bits >> (abs(lit) - 1) & 1) for lit in c) for c in cnf) for bits in range(1 << n))
    assert sat.count_models(n, cnf) == brute, (n, cnf, brute)
out = subprocess.run([sys.executable, sat.__file__, "--queens", "6", "--count"], capture_output=True, text=True)
assert out.stdout.strip() == "c solutions 4", out.stdout
print("solution counts match the queens sequence and brute force")

# --verify checks another solver's answer: our own SAT output passes, one flipped literal is caught
# with the clause it breaks, and an answer that sets a variable both ways is refused.
open("t-verify.cnf", "w").write("p cnf 3 3\n1 2 0\n-1 3 0\n-2 -3 0\n")
try:
    answer = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf"], capture_output=True, text=True).stdout
    open("t-answer.txt", "w").write(answer)
    out = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf", "--verify", "t-answer.txt"], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "c verified", out
    assert sat.verify([[1, 2], [-1, 3], [-2, -3]], "v -1 2 3 0") == [-2, -3]
    assert sat.verify([[1, 2]], "v 1\nv 2 0") is None and sat.verify([[1, 2]], "v 0") == [1, 2]
    open("t-answer.txt", "w").write("s SATISFIABLE\nv 1 -1 3 0\n")
    out = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf", "--verify", "t-answer.txt"], capture_output=True, text=True)
    assert out.returncode == 1 and "both ways" in out.stderr and "Traceback" not in out.stderr, out
    # An UNSAT claim or an empty file has no model; naming a "broken" clause would mislead.
    for text, words in (("s UNSATISFIABLE\n", "--check-proof"), ("", "no v lines"), ("s SATISFIABLE\n", "no v lines")):
        open("t-answer.txt", "w").write(text)
        out = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf", "--verify", "t-answer.txt"], capture_output=True, text=True)
        assert out.returncode == 1 and words in out.stderr and "unsatisfied clause" not in out.stderr, (text, out.stderr)
    # An answer written for a bigger formula (variable 3 against a 2 variable formula) is refused, not passed.
    open("t-answer.txt", "w").write("s SATISFIABLE\nv 1 -2 3 0\n")
    open("t-verify.cnf", "w").write("p cnf 2 1\n1 2 0\n")
    out = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf", "--verify", "t-answer.txt"], capture_output=True, text=True)
    assert out.returncode == 1 and "variable 3, but the formula has only 2" in out.stderr, out
    open("t-answer.txt", "w").write("s SATISFIABLE\nv 1 x 0\n")
    out = subprocess.run([sys.executable, sat.__file__, "t-verify.cnf", "--verify", "t-answer.txt"], capture_output=True, text=True)
    assert out.returncode == 1 and "'x'" in out.stderr and "not a literal" in out.stderr and "invalid literal" not in out.stderr, out
finally:
    for name in ("t-verify.cnf", "t-answer.txt"):
        os.remove(name)
print("--verify passes a right answer and names the clause a wrong one breaks")

# DRAT proofs: every UNSAT answer here comes with a proof that check_proof, which propagates over
# plain occurrence lists and shares no code with the solver, must accept.
def proved(nvars, clauses, label, **options):
    proof = []
    model = sat.Solver(nvars, clauses, proof=proof, **options).solve(BUDGET)
    assert model is None, f"{label}: expected UNSAT"
    why = sat.check_proof(clauses, "\n".join(proof))
    assert why is None, f"{label}: proof refused, {why}"
    return proof


rng = random.Random(11)
deletions = proofs = 0
for nvars in (20, 30, 40, 50):
    found = 0
    while found < 3:
        clauses = random_3sat(rng, nvars, int(nvars * 4.26) + 5)
        if sat.Solver(nvars, clauses).solve(BUDGET) is not None:
            continue
        found += 1
        for options in ({}, {"minimize": False}, {"reduce_first": 20, "reduce_inc": 5}):
            proof = proved(nvars, clauses, f"random {nvars} variables {options}", **options)
            deletions += sum(line.startswith("d ") for line in proof)
            proofs += 1
for n in range(1, 6):
    nvars, clauses = pigeonhole(n + 1, n)
    for options in ({}, {"reduce_first": 30, "reduce_inc": 10}):
        proof = proved(nvars, clauses, f"pigeonhole {n + 1} into {n}", **options)
        deletions += sum(line.startswith("d ") for line in proof)
        proofs += 1
assert deletions > 100, f"only {deletions} deletions in the proofs, so deletion was hardly checked"
assert proved(1, [[1], [-1]], "x and not x") == ["0"]
assert sat.check_proof([[1], []], "") is None, "a formula with an empty clause needs no proof"

# The checker must refuse what does not follow. 6 pigeons into 5 holes without the clause that seats
# pigeon 0 is satisfiable, so no proof, the real one included, may get through.
nvars, clauses = pigeonhole(6, 5)
real = "\n".join(proved(nvars, clauses, "pigeonhole 6 into 5"))
assert sat.check_proof(clauses[1:], real), "a proof was accepted for a satisfiable formula"
xor = [[1, 2], [-1, 2], [1, -2], [-1, -2]]
assert sat.check_proof(xor, "1 0\n0") is None
assert "never reaches" in sat.check_proof(xor, "1 0"), "a proof without the empty clause"
assert "unit propagation" in sat.check_proof([[1, 2], [-1, 2], [1, -2]], "0"), "a satisfiable formula's empty clause"
assert "unit propagation" in sat.check_proof([[1, 2, 3], [-1, 2], [1, -2]], "2 0\n0"), "an empty clause that does not follow"
# With the unit 1 the empty clause follows (1, so 2 and -2); with it deleted, nothing propagates.
assert "unit propagation" in sat.check_proof(xor, "1 0\nd 1 0\n0"), "the empty clause after its support was deleted"
assert "unit propagation" in sat.check_proof([[1], [-1, 2], [-2]], "d -1 2 0\n0"), "the empty clause after a binary support was deleted"
assert "not there" in sat.check_proof(xor, "d 1 3 0\n0"), "deleting a clause that is not in the formula"
assert sat.check_proof(xor + [[1, 2, 3]], "d 3 2 1 0\n1 0\n0") is None, "deletion must not depend on literal order"
assert "not there" in sat.check_proof(xor + [[1, 2, 3]], "d 3 2 1 0\nd 1 2 3 0\n0"), "one clause deleted twice"

# RAT steps, as other solvers' preprocessing writes them. drat-trim's own example opens with -1, which
# is not RUP; each resolvent on -1 is. A new variable may be added freely, but only as the first literal.
four = [[1, 2, -3], [-1, -2, 3], [2, 3, -4], [-2, -3, 4], [1, 3, 4], [-1, -3, -4], [-1, 2, 4], [1, -2, -4]]
assert sat.check_proof(four, "-1 0\nd -1 -2 3 0\nd -1 -3 -4 0\nd -1 2 4 0\n2 0\n0") is None, "drat-trim's RAT example"
assert sat.check_proof([[1, 2], [-1, 2]], "3 -2 0") == "the proof never reaches the empty clause", "a RAT clause on a new variable"
assert "nor is it RAT" in sat.check_proof([[1, 2], [-1, 2]], "-2 3 0"), "RAT on a literal other than the first"
assert "nor is it RAT" in sat.check_proof([[1, 2], [-1, 2]], "-2 0"), "a clause that is neither RUP nor RAT"
for bad in ("1 2", "1 0 2 0", "d", "x 0"):
    try:
        sat.check_proof(xor, bad)
        raise AssertionError(f"malformed proof line {bad!r} was accepted")
    except ValueError:
        pass



def binary_drat(text):
    out = bytearray()
    for line in text.splitlines():
        words = line.split()
        out += b"d" if words[0] == "d" else b"a"
        for lit in map(int, words[words[0] == "d":]):
            n = 2 * abs(lit) + (lit < 0) if lit else 0
            while n > 127:
                out.append(n & 127 | 128)
                n >>= 7
            out.append(n)
    return bytes(out)


# The example in the DRAT format's own description, then a real proof both ways, and broken ones.
assert sat.proof_text(bytes.fromhex("647f83800100")) == "d -63 -8193 0"
assert sat.proof_text(binary_drat(real)) == real
assert sat.proof_text(b"") == "" and sat.proof_text(b"1 0\nd 1 0\n0\n") == "1 0\nd 1 0\n0\n"
for bad, words in ((b"x\x02\x00", "not a or d"), (b"a\x02\x00a\x82", "ends inside"), (b"\xff 0", "neither"), (b"a\x01\x00", "variable 0")):
    try:
        sat.proof_text(bad)
        raise AssertionError(f"binary proof {bad!r} was accepted")
    except ValueError as e:
        assert words in str(e), e

# The command line: --proof writes the file, --check-proof passes it, and a cut proof is refused.
open("t-proof.cnf", "w").write(f"p cnf {nvars} {len(clauses)}\n" + "".join(" ".join(map(str, c)) + " 0\n" for c in clauses))
try:
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--proof", "t-proof.drat"], capture_output=True, text=True)
    assert out.returncode == 20 and os.path.exists("t-proof.drat"), out
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--check-proof", "t-proof.drat"], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "c proof verified", out
    lines = open("t-proof.drat").read().splitlines()
    open("t-proof.drat", "w").write("\n".join(lines[:-1]) + "\n")
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--check-proof", "t-proof.drat"], capture_output=True, text=True)
    assert out.returncode == 1 and "never reaches" in out.stderr and "Traceback" not in out.stderr, out
    # The same proof in binary DRAT, as kissat and CaDiCaL write it, checks too.
    open("t-proof.drat", "wb").write(binary_drat(real))
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--check-proof", "t-proof.drat"], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "c proof verified", out
    open("t-proof.drat", "wb").write(binary_drat(real)[:-1])
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--check-proof", "t-proof.drat"], capture_output=True, text=True)
    assert out.returncode == 1 and "ends inside a clause" in out.stderr and "Traceback" not in out.stderr, out
    # A proof file that cannot be written is one line, said before the search starts.
    out = subprocess.run([sys.executable, sat.__file__, "t-proof.cnf", "--proof", "t-nodir/p.drat"], capture_output=True, text=True)
    assert out.returncode == 1 and "t-nodir/p.drat" in out.stderr and "Traceback" not in out.stderr and not out.stdout, out
finally:
    for name in ("t-proof.cnf", "t-proof.drat"):
        if os.path.exists(name):
            os.remove(name)
print(f"{proofs} UNSAT proofs checked, {deletions} deletions in them; wrong proofs refused")

# Variable elimination: the smaller formula must have a solution exactly when the original does, the
# eliminated variables must be given values that satisfy the original, and UNSAT proofs must still check.
rng = random.Random(11)
gone = 0
for _ in range(400):
    nvars = rng.randint(2, 12)
    clauses = random_3sat(rng, nvars, rng.randint(1, 6 * nvars)) if nvars >= 3 else [[1, -2], [2], [-1, 2]]
    proof = []
    model, stats = sat.solve(nvars, clauses, elim=True, proof=proof)
    gone += stats["eliminated"]
    # It stops only when no variable left can go: run again on what it left, and nothing more goes.
    assert not sat.eliminate(nvars, sat.eliminate(nvars, clauses)[0])[1], f"elimination stopped early on {clauses}"
    if all_models(nvars, clauses):
        assert model is not None and satisfies(model, nvars, clauses), f"elimination lost the solution of {clauses}"
    else:
        assert model is None, f"elimination found a solution of an UNSAT formula {clauses}"
        assert sat.check_proof(clauses, "\n".join(proof)) is None, f"elimination broke the proof of {clauses}"
assert gone > 400, f"only {gone} variables eliminated in 400 formulas"


def gates(k):
    # Two ways to add k-bit numbers, each gate a fresh variable (Tseitin), and a clause saying some bit differs.
    clauses, n = [], [2 * k]

    def gate(kind, a, b):
        n[0] += 1
        g = n[0]
        clauses.extend({"and": [[-g, a], [-g, b], [g, -a, -b]], "or": [[g, -a], [g, -b], [-g, a, b]],
                        "xor": [[-g, a, b], [-g, -a, -b], [g, -a, b], [g, a, -b]]}[kind])
        return g

    def add(majority):
        carry, out = None, []
        for x, y in zip(range(1, k + 1), range(k + 1, 2 * k + 1)):
            t = gate("xor", x, y)
            out.append(t if carry is None else gate("xor", t, carry))
            if carry is None:
                carry = gate("and", x, y)
            elif majority:
                carry = gate("or", gate("or", gate("and", x, y), gate("and", x, carry)), gate("and", y, carry))
            else:
                carry = gate("or", gate("and", x, y), gate("and", t, carry))
        return out + [carry]

    clauses.append([gate("xor", a, b) for a, b in zip(add(True), add(False))])
    return n[0], clauses


# A gate's variable is defined by its inputs, which is what elimination removes best. The two adders always
# agree, so the formula is UNSAT, and the proof through the eliminated formula must check against the original.
nvars, clauses = gates(8)
proof = []
model, stats = sat.solve(nvars, clauses, elim=True, proof=proof)
assert model is None and sat.check_proof(clauses, "\n".join(proof)) is None, "the adders proof failed"
assert stats["eliminated"] > nvars // 3, f"{stats['eliminated']} of {nvars} gate variables eliminated"
# One adder's output forced to 1 + 1 = 2: SAT, and the model must be the whole circuit's, every gate set right.
nvars, clauses = gates(4)
clauses = clauses[:-1] + [[1], [-2], [-3], [-4], [5], [-6], [-7], [-8]]
model, stats = sat.solve(nvars, clauses, elim=True)
assert stats["eliminated"] > 0 and model is not None and satisfies(model, nvars, clauses), "the adder's gates were set wrong"
# A variable is kept when removing it would add clauses: three with 1 and three with -1 make nine resolvents.
nvars, clauses = 7, [[1, 2], [1, 3], [1, 4], [-1, 5], [-1, 6], [-1, 7], [2, 3, 4, 5, 6, 7], [-2, -3, -4, -5, -6, -7]]
left, removed = sat.eliminate(nvars, clauses)
assert 1 not in [v for v, _ in removed], "a variable was eliminated although that made the formula bigger"
# A variable with only one sign goes with all its clauses, and comes back set the way they need.
left, removed = sat.eliminate(3, [[1, 2], [1, -3], [2, 3]])
model = sat.extend([-1, -2, -3], removed)
assert len(removed) == 2 and satisfies(model, 3, [[1, 2], [1, -3], [2, 3]]), model
out = subprocess.run([sys.executable, sat.__file__, "--queens", "6", "--elim", "--stats"], capture_output=True, text=True)
assert out.returncode == 10 and "c eliminated 0" not in out.stdout and "c eliminated " in out.stdout, out
print(f"variable elimination: {gone} variables removed in 400 random formulas, every answer and proof still right")

# Assumptions: one solver asked again and again, each answer against brute force. A failed set must hold
# only assumptions, and the formula with just those made true must have no solution.
rng, failed, held, smaller = random.Random(11), 0, 0, 0
for trial in range(150):
    nvars = rng.randint(6, 12)
    clauses = random_3sat(rng, nvars, rng.randint(2 * nvars, 5 * nvars))
    models = all_models(nvars, clauses)
    solver = sat.Solver(nvars, clauses, reduce_first=3)
    for _ in range(8):
        assume = [v if rng.random() < 0.5 else -v for v in rng.sample(range(1, nvars + 1), rng.randint(0, 5))]
        assume += rng.sample(assume, min(len(assume), rng.randint(0, 1)))  # a repeat must not confuse it
        model = solver.solve(BUDGET, assume)
        if any(set(assume) <= set(m) for m in models):
            assert model is not None and satisfies(model, nvars, clauses) and set(assume) <= set(model),                 f"missed a solution of {clauses} under {assume}"
            held += 1
        else:
            core = solver.core
            assert model is None and set(core) <= set(assume), f"core {core} is not part of {assume}"
            assert not any(set(core) <= set(m) for m in models), f"core {core} of {assume} does not fail {clauses}"
            assert core or not models, f"an empty core for a satisfiable formula {clauses}"
            failed += 1
            smaller += len(set(core)) < len(set(assume))
assert failed > 100 and held > 100 and smaller > 20, (failed, held, smaller)
# Both signs of one variable: the core is exactly that pair.
solver = sat.Solver(3, [[1, 2, 3]])
assert solver.solve(None, [2, -1, 1]) is None and sorted(solver.core) == [-1, 1], solver.core
assert solver.solve(None, [-1, -2]) == [-1, -2, 3], "the solver did not recover after a failed call"
out = subprocess.run([sys.executable, sat.__file__, "--queens", "4", "--assume", "1"], capture_output=True, text=True)
assert out.returncode == 20 and "c core 1 0" in out.stdout, out
out = subprocess.run([sys.executable, sat.__file__, "--queens", "4", "--assume", "2 -1"], capture_output=True, text=True)
assert out.returncode == 10 and " 2 " in out.stdout.split("v ", 1)[1], out
out = subprocess.run([sys.executable, sat.__file__, "--queens", "4", "--assume", "17"], capture_output=True, text=True)
assert out.returncode == 2 and "from 1 to 16" in out.stderr, out
print(f"assumptions: {held} answers held them, {failed} failed with a core, {smaller} cores smaller than the assumptions")

# Assumptions after elimination: their variables must not be eliminated, and each answer still holds
# against brute force on the original formula.
rng, failed, held, gone = random.Random(12), 0, 0, 0
for trial in range(300):
    nvars = rng.randint(3, 12)
    clauses = random_3sat(rng, nvars, rng.randint(1, 5 * nvars))
    models = all_models(nvars, clauses)
    assume = [v if rng.random() < 0.5 else -v for v in rng.sample(range(1, nvars + 1), rng.randint(1, 3))]
    model, stats = sat.solve(nvars, clauses, max_conflicts=BUDGET, elim=True, assume=assume)
    gone += stats["eliminated"]
    if any(set(assume) <= set(m) for m in models):
        assert model is not None and satisfies(model, nvars, clauses) and set(assume) <= set(model), \
            f"elimination lost the solution of {clauses} under {assume}: {model}"
        held += 1
    else:
        core = stats["core"]
        assert model is None and set(core) <= set(assume), f"core {core} is not part of {assume}"
        assert not any(set(core) <= set(m) for m in models), f"core {core} of {assume} does not fail {clauses}"
        failed += 1
assert held > 100 and failed > 30 and gone > 300, (held, failed, gone)
# Worked by hand: 2 and 3 have one sign each and would both go, but 3 is assumed false, so only 1 and 2 go.
left, removed = sat.eliminate(3, [[1, 2], [-2, 3]], frozen={3})
assert sorted(v for v, _ in removed) == [1, 2] and left == [], (left, removed)
model, stats = sat.solve(3, [[1, 2], [-2, 3]], elim=True, assume=[-3])
assert model == [1, -2, -3], model
out = subprocess.run([sys.executable, sat.__file__, "--queens", "4", "--elim", "--assume", "1"], capture_output=True, text=True)
assert out.returncode == 20 and "c core 1 0" in out.stdout, out
out = subprocess.run([sys.executable, sat.__file__, "--queens", "4", "--elim", "--assume", "2 -1"], capture_output=True, text=True)
assert out.returncode == 10 and " 2 " in out.stdout.split("v ", 1)[1], out
print(f"assumptions with elimination: {held} answers held them, {failed} failed with a core, {gone} variables eliminated")

# Clauses added between solves: one solver, random clauses added after each answer, every answer
# against brute force over the clauses so far, with the assumptions held.
rng = random.Random(12)
solves = 0
for _ in range(60):
    n = rng.randint(3, 9)
    added = [[rng.choice([-1, 1]) * rng.randint(1, n) for _ in range(rng.randint(1, 3))] for _ in range(n)]
    solver = sat.Solver(n, added)
    for _ in range(8):
        assume = list(dict.fromkeys(rng.choice([-1, 1]) * rng.randint(1, n) for _ in range(rng.randint(0, 3))))
        model, models = solver.solve(BUDGET, assume), all_models(n, added)
        if model is not None:
            assert satisfies(model, n, added) and set(assume) <= set(model), (n, added, assume, model)
        else:
            assert not any(set(assume) <= set(m) for m in models), (n, added, assume)
            assert not any(set(solver.core) <= set(m) for m in models), (n, added, assume, solver.core)
        solves += 1
        for _ in range(rng.randint(0, 3)):
            added.append([rng.choice([-1, 1]) * rng.randint(1, n) for _ in range(rng.randint(1, 3))])
            solver.add(added[-1])
# A clause added after a solve, while the trail still holds that answer, must still be heard.
solver = sat.Solver(2, [[1, 2]])
first = solver.solve()
solver.add([-lit for lit in first])
assert solver.solve() not in (None, first)
print(f"{solves} solves with clauses added between them agree with brute force")

# --timeout: 11 pigeons into 10 holes takes minutes, so a short limit must stop it as unknown, not UNSAT.
nvars, clauses = pigeonhole(11, 10)
model, stats = sat.solve(nvars, clauses, timeout=0.3)
assert model is None and stats["timed_out"] and stats["time"] < 1.5, stats
model, stats = sat.solve(*sat.queens(8), timeout=30)
assert model and "timed_out" not in stats
with open("t-hole.cnf", "w") as f:
    f.write(f"p cnf {nvars} {len(clauses)}" + chr(10) + "".join(" ".join(map(str, c)) + " 0" + chr(10) for c in clauses))
try:
    out = subprocess.run([sys.executable, sat.__file__, "t-hole.cnf", "--timeout", "0.3", "--proof", "t-hole.drat"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.split() == ["s", "UNKNOWN"], out
    assert not os.path.exists("t-hole.drat"), "a proof of a search cut short was left behind"
    for bad in ("0", "-1", "nan", "inf"):
        out = subprocess.run([sys.executable, sat.__file__, "t-hole.cnf", "--timeout", bad], capture_output=True, text=True)
        assert out.returncode == 2 and "--timeout" in out.stderr, (bad, out)
finally:
    os.remove("t-hole.cnf")
print("--timeout stops a hard formula as s UNKNOWN, exit 0, with no proof left behind")

# "-" reads the formula from standard input, packed or not, as every pipe-friendly tool does.
text = "p cnf 3 4" + chr(10) + "1 2 0" + chr(10) + "-1 3 0" + chr(10) + "-2 -3 0" + chr(10) + "-1 -2 0" + chr(10)
for codec in (None, gzip, lzma, bz2):
    raw = text.encode() if codec is None else codec.compress(text.encode())
    out = subprocess.run([sys.executable, sat.__file__, "-"], input=raw, capture_output=True)
    lines = out.stdout.decode().splitlines()
    assert out.returncode == 10 and lines[0] == "s SATISFIABLE", (codec, out)
    model = [int(x) for x in lines[1].split()[1:-1]]
    assert all(any(lit in model for lit in c) for c in ([1, 2], [-1, 3], [-2, -3], [-1, -2])), model
out = subprocess.run([sys.executable, sat.__file__, "-"], input=b"p cnf 1 2" + bytes([10]) + b"1 0" + bytes([10]) + b"-1 0" + bytes([10]), capture_output=True)
assert out.returncode == 20 and out.stdout.split() == [b"s", b"UNSATISFIABLE"], out
out = subprocess.run([sys.executable, sat.__file__, "-"], input=b"nonsense", capture_output=True)
err = out.stderr.decode()
assert out.returncode == 1 and err.startswith("sat: -:") and "Traceback" not in err, out
print("a dash reads the formula from standard input, plain or packed")

# A reader that quits early, as head does, ends the output quietly. The formula is far bigger than a pipe holds.
for flags in (["--queens", "14", "--cnf"],):
    proc = subprocess.Popen([sys.executable, sat.__file__] + flags, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    first = proc.stdout.readline()
    proc.stdout.close()
    err = proc.stderr.read().decode()
    proc.wait(timeout=60)
    assert first.startswith(b"p cnf 196 "), first
    assert err == "" and proc.returncode == 141, (flags, proc.returncode, err)
print("output closed early by the reader ends without a traceback")

assert Checked.removed > 0, "minimization never removed a literal"
print(f"{Checked.rounds} reductions checked, {Checked.deleted} learned clauses deleted, every answer still right")
print(f"{Checked.removed} literals minimized away, each removal recomputed from the trail")
print(f"ok, in {time.perf_counter() - started:.1f}s")
