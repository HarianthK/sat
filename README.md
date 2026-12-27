# sat

A SAT solver written from scratch, in one Python file with no dependencies. Give
it a formula in conjunctive normal form and it either finds values for the
variables that make every clause true, or says that none exist.

    $ python sat.py --queens 8 --stats
    c decisions 35
    c conflicts 14
    c propagations 285
    c learned 14
    c minimized 5
    c restarts 0
    c deleted 0
    c time 0.002s
    s SATISFIABLE
    c . . . . . . . Q
    c . Q . . . . . .
    c . . . . Q . . .
    c . . Q . . . . .
    c Q . . . . . . .
    c . . . . . . Q .
    c . . . Q . . . .
    c . . . . . Q . .
    v -1 -2 -3 -4 -5 -6 -7 8 -9 10 -11 -12 -13 -14 -15 -16 -17 -18 -19 -20
    ...

Sixty-four variables, one per square, and 736 clauses: a queen in every row,
and no two on the same row, column or diagonal. The solver knows nothing about
chess. Fourteen times it walked into a dead end, and each time it wrote down
why as a new clause, so it never walked into that one again.

## What it does

- Reads DIMACS CNF, the format every SAT solver reads: comments, the `p cnf`
  line, clauses ending in 0 that may span lines, and SATLIB's `%` ending.
  Broken files are refused with the line number and a reason.
- CDCL, the algorithm behind every modern solver: unit propagation with two
  watched literals, conflict analysis to the first unique implication point,
  learned clauses, and backjumping past the levels that did not matter.
- Learned clause minimization, as in MiniSat: after analysis, every literal
  whose falsity already follows from the rest of the clause, through the
  reasons, is dropped. `--no-minimize` turns it off.
- VSIDS-style branching: variables in recent conflicts are tried first, with
  older bumps decaying by 5% per conflict. The last value of each variable is
  remembered and reused (phase saving).
- Restarts on the Luby sequence, 100 conflicts times 1, 1, 2, 1, 1, 2, 4, ...
- Learned clause deletion, as in Glucose: every so many conflicts (2,000 at
  first, 300 more each time) the worse half by LBD goes, except clauses with
  LBD 2 or less and clauses that are the reason for an assignment. `--keep`
  turns it off.
- A plain DPLL solver too, `--dpll`, kept for comparison.
- Answers in SAT competition form: `s` and `v` lines, exit status 10 or 20.
- Proofs for UNSAT answers: `--proof FILE` writes every learned and deleted
  clause in DRAT, the format SAT competitions require, ending in the empty
  clause. `--check-proof FILE` checks one against the formula by unit
  propagation alone, so "no solution" can be checked like `--verify` checks a
  solution. It reads text or binary DRAT, the form kissat and CaDiCaL write
  by default. It checks RAT steps too, which other solvers' preprocessing
  writes: a clause that does not follow by propagation is taken if every
  clause it resolves with on its first literal does.
- Variable elimination before the search, `--elim`, as in SatELite: a variable
  goes when resolving every clause with it against every clause with its
  negation gives no more clauses than it removes. The eliminated variables
  get their values back afterwards, and `--proof` still writes a proof that
  checks against the original formula. It is off by default because here it
  did not pay: it removes half the variables of SATLIB's IBM model-checking
  formulas, and they are not solved faster. DOCS.md has the measurements.
- Solving under assumptions, `--assume`, as in MiniSat: literals held true
  for this one call only. If the formula has no solution with them, it names
  the ones to blame (`c core 3 -7 0`), a subset that already fails on its own.
  It works with `--elim` too: the assumed variables are frozen, as MiniSat
  freezes them, so elimination never removes one.
  From Python, one `Solver` can be asked again and again with different
  assumptions and keeps what it learned in between, and can be given more
  clauses between calls with `solver.add`. `--count` works that way: one
  solver, each solution forbidden as it is found, counts the 92 eight-queens
  solutions in 0.24s, against 6.9s with a new solver for each.
- A time limit, `--timeout SECONDS`: when it runs out the answer is `s UNKNOWN`,
  exit 0, as SAT competitions take it, and no `--proof` file is left behind.
- Two encoders for fun: N-queens and Sudoku.

## How it compares

Conflicts and time against the plain DPLL in the same file, on the first
unsatisfiable random formula of each size and on pigeonhole formulas. One
Python process, median of five runs:

| instance | DPLL conflicts | DPLL time | CDCL conflicts | CDCL time |
| --- | --- | --- | --- | --- |
| random 3-SAT, 40 variables | 293 | 0.070s | 49 | 0.004s |
| random 3-SAT, 60 variables | 2,711 | 1.30s | 138 | 0.012s |
| random 3-SAT, 100 variables | 20,659 | 16.6s | 434 | 0.053s |
| 7 pigeons, 6 holes | 3,246 | 0.45s | 805 | 0.12s |
| 8 pigeons, 7 holes | 32,781 | 6.35s | 3,654 | 1.69s |

On random formulas CDCL needs 6 to 48 times fewer conflicts here, and the gap
grows with size. Pigeonhole stays hard for both, which is the point of it;
DOCS.md says why. This table was measured before clause deletion and minimization;
with both, 8 pigeons into 7 holes takes 3,271 conflicts.

Deletion, against keeping every clause, in one process, alternating, median of
five runs (three for 9 into 8):

| instance | conflicts, kept | conflicts, deleted | peak clauses, kept | peak clauses, deleted | time, kept | time, deleted |
| --- | --- | --- | --- | --- | --- | --- |
| random 3-SAT, 200 variables, UNSAT | 23,348 | 25,194 | 23,347 | 7,597 | 23.32s | 11.26s |
| random 3-SAT, 200 variables, SAT | 7,852 | 13,750 | 7,852 | 5,721 | 3.78s | 6.13s |
| 9 pigeons, 8 holes | 49,555 | 26,647 | 49,554 | 7,594 | 223.7s | 18.6s |

It holds far fewer clauses, so each conflict is cheaper, but it does not always
save conflicts, and on the second formula it was slower. DOCS.md has seven
instances and how deletion is checked. This table was measured before
minimization.

Minimization, against first-UIP clauses as they come, on ten instances in one
process, alternating, median of five runs: it removed 11 to 26% of the
literals of each learned clause on random formulas and 15 to 16% on pigeonhole,
but took more conflicts on five of the ten and 46.9 seconds in all against
28.5 without. Shorter clauses, no speedup here. DOCS.md has the table.

## Running it

    python sat.py FILE.cnf [--stats] [--dpll] [--keep] [--no-minimize] [--elim] [--assume LITS] [--timeout S] [--proof OUT]
    python sat.py f.cnf.xz                        # gzip, xz and bzip2 files are unpacked as they are read
    zcat f.cnf.gz | python sat.py -               # - reads the formula from standard input, packed or not
    python sat.py --queens N
    python sat.py --queens N --cnf > queens.cnf   # the formula itself, for any other solver
    python sat.py --queens 8 --count              # every solution: c solutions 92
    python sat.py f.cnf --verify answer.txt      # check any solver's s and v lines against f.cnf; refuses an answer for a bigger formula
    python sat.py f.cnf --proof f.drat           # UNSAT, with a proof of it
    python sat.py f.cnf --check-proof f.drat     # check that proof: c proof verified
    python sat.py f.cnf --timeout 60              # s UNKNOWN if it is not done in a minute
    python sat.py --queens 8 --assume "1 -2"     # with these literals true; if UNSAT, c core names the culprits
    python sat.py --sudoku 8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4..
    python test_sat.py

## Notes

[DOCS.md](DOCS.md) is what writing it taught me, including the 49 ways I broke
it on purpose and which check caught each one.
