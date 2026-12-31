# What I learned writing a SAT solver

## The problem is small and the search is not

A formula in CNF is a list of clauses, each clause a list of literals: `3` means
variable 3 is true, `-3` that it is false. A clause is satisfied if any one of its
literals is. With n variables there are 2^n assignments, and the whole field is
about not trying them. Sudoku becomes 729 variables and 11,988 clauses; 2^729 is
not an option, and the solver here finishes the hard one in 55 conflicts.

## DPLL first, because CDCL is DPLL with a memory

The plain version is short. Pick a variable, try true, and if that fails try
false. Before each choice, unit propagation: any clause with every literal false
but one forces that last one. That is all `dpll` does. It rescans every clause
each time it propagates, which is honest and slow, and when it fails it backs up
one choice and forgets why it failed. CDCL changes both.

## Why two watched literals

Propagation is where nearly all the time goes, and the question it asks is "is
this clause now unit, or false?" A clause cannot become unit while two of its
literals are not false. So each clause watches two such literals and is only
looked at when one of those becomes false. Then it either finds another literal
that is not false to watch instead, or it is unit (or a conflict) on the other
watch.

The pleasant surprise is backtracking: it costs nothing. Undoing assignments can
only make literals un-false, which can never break the "two not false" promise,
so no watch moves when the solver backs up. Clauses whose watches never become
false are never touched at all. On the Inkala sudoku DPLL spends 0.45 s for 18
conflicts, rescanning about 12,000 clauses at every step; CDCL spends 0.036 s for
55.

The one detail that matters: in `propagate` the false watch is always swapped
into position 1, so position 0 is the other watch and, when the clause forces
something, the forced literal. A forced literal's reason clause therefore has it
first, which conflict analysis relies on.

## What a learned clause says

When a clause comes out all false, the solver walks back through the reasons. Each
forced literal was forced by a clause, so each can be replaced by the literals
that forced it: "x is true because a and b were false". Keep replacing and you
get a set of earlier assignments that together lead to the conflict. The learned
clause is the negation of that set: "not all of these at once". It is implied by
the original formula, never a new fact, just one that took work to see, and the
test checks exactly that on 330 small formulas: every learned clause must hold in
every model brute force finds.

## Where to stop: the first UIP

Replace too little and the clause is long and specific; replace everything and
you are back to the decisions, which is what DPLL learns implicitly. The standard
stop is the first unique implication point: walk the current level backwards
until exactly one literal of that level is left in the clause. That literal is
a single point every path from the decision to the conflict passes through.

It makes the clause asserting. After jumping back to the second highest level in
it, every literal but that one is false, so the clause immediately forces it. The
solver does not decide its way back: it learns and lands on a forced
assignment.

`analyze` is twenty lines and they are the solver. `count` is how many literals
of the current level are still waiting to be resolved away; walking the trail
backwards and skipping anything not `seen` visits them in reverse order of
assignment, and the walk stops when `count` hits zero.

## Backjumping is why levels exist

The jump goes to the second highest level in the learned clause, not one level
back. Decisions in between had nothing to do with the conflict, and they are
dropped with everything they forced. Over six random formulas of 40 and 60
variables the test sees 39 jumps of more than one level.

Jumping back only one level, chronologically, turns out to be correct. The
learned clause is still unit there. It is just slower: on the ten formulas
below it took 20,348 conflicts against 16,106. Jumping too far is wrong, and
fast to show: the clause is not unit yet, so the "forced" literal is a guess
with a reason attached, and four-variable formulas came back UNSAT.

## The heuristic, measured, not assumed

Each conflict bumps every variable that took part in it, and the bump grows by
1/0.95 each conflict, which is the same as decaying every older bump by 5%
without touching them. The next decision takes the free variable with the
highest score from a heap.

I expected decay to be the important part. Measured over ten instances (pigeonhole
8 into 7, and three random formulas each of 100, 125 and 150 variables), total
conflicts:

| variant | pigeonhole 8 into 7 | nine random formulas |
| --- | --- | --- |
| everything on | 3,654 | 12,452 |
| no bumping at all | 322 | 250,158 |
| bumping, no decay | 2,986 | (15,264 on twelve; 14,883 with decay) |
| chronological backjumping | 4,589 | 15,759 |
| no restarts | 2,943 | 14,522 |

Bumping is what matters: without it the random formulas take 20 times as many
conflicts, 116,983 against 2,826 for one of them. Decay made no real difference
on these. Pigeonhole goes the other way: with no bumping at all it took 322
conflicts. My guess is that its symmetry makes a fixed order as good as any and
the bumping only stirs it, but I have not checked that. These are small Python
instances; real solvers report decay mattering on large industrial ones, which I
have none of.

## Why restarts help, and here mostly do not

A restart throws away every decision and keeps every learned clause and score.
The idea is that an early bad choice can trap the search in a hard corner, and
starting over with what has been learned lets the heuristic pick a better
first move. Phase saving makes it cheap: each variable gets back its last value,
so the solver rebuilds most of where it was in a few propagations.

Restarts here follow the Luby sequence times 100 conflicts: 1, 1, 2, 1, 1, 2, 4,
1, 1, ... It is the schedule that is provably within a log factor of the best
fixed one when you do not know which that is. Measured, restarts saved about 14%
of conflicts on the random formulas and cost 24% on pigeonhole. The formulas that
restarts are meant for, with structure and heavy-tailed run times, are not ones I
had here, so the honest finding is "no harm on average, not shown to help".

## Pigeonhole is hard by mathematics

n+1 pigeons in n holes cannot fit, and a person sees why at once: count them. A
solver cannot count. Clauses say "each pigeon is in some hole" and "no hole holds
two"; every proof by resolution, and a CDCL run is one, needs a number of steps
exponential in n (Haken proved this in 1985). Learning cannot shortcut it:

| pigeons into holes | 5 into 4 | 6 into 5 | 7 into 6 | 8 into 7 |
| --- | --- | --- | --- | --- |
| CDCL conflicts | 28 | 145 | 805 | 3,654 |
| DPLL conflicts | 52 | 375 | 3,246 | 32,781 |

Each extra hole is four to six times the conflicts for CDCL, seven to ten for
DPLL. That makes it a good test, too: the answer is UNSAT by counting, not because
my solver said so, and a broken solver that learns one clause too many finds that
out quickly.

## CDCL against DPLL

The first unsatisfiable random formula at 4.26 clauses per variable for each size,
in one process, median of five runs:

| instance | DPLL conflicts | DPLL time | CDCL conflicts | CDCL time |
| --- | --- | --- | --- | --- |
| random 3-SAT, 20 variables | 28 | 0.003s | 15 | 0.001s |
| random 3-SAT, 40 variables | 293 | 0.070s | 49 | 0.004s |
| random 3-SAT, 60 variables | 2,711 | 1.30s | 138 | 0.012s |
| random 3-SAT, 80 variables | 2,411 | 1.54s | 192 | 0.021s |
| random 3-SAT, 100 variables | 20,659 | 16.6s | 434 | 0.053s |
| pigeonhole 8 into 7 | 32,781 | 6.35s | 3,654 | 1.69s |
| 8 queens | 24 | 0.011s | 14 | 0.002s |
| Inkala sudoku | 18 | 0.454s | 55 | 0.036s |

Two things are mixed in the time column. Conflicts measure the search: on the
random and pigeonhole formulas learning and backjumping cut them by 2 to 48 times.
On the two puzzles, which are easy for both, it is about even, and the sudoku
took CDCL 55 conflicts against DPLL's 18. Time per conflict measures propagation:
DPLL rescans every clause, so on that sudoku it found fewer dead ends and still
took 12 times as long. A random formula at a given size varies a lot, which is
why 80 variables came out easier than 60 for DPLL. At 125 variables DPLL was still
running after several minutes, and I stopped it.

## The checks, and how each was shown to work

No check trusts the solver's own structures. A SATISFIABLE answer is checked
against every clause with a plain set of true literals. UNSAT is checked three
ways: brute force on 330 random formulas of 4 to 14 variables, pigeonhole
formulas that are unsatisfiable by counting, and N-queens for 2 and 3. Counting
solutions is the best check of all: forbidding each answer and solving again must
find exactly 10, 4, 40 and 92 boards for 5 to 8 queens, which are known, and
exactly one solution to each sudoku, the published one. A solver that wrongly
says UNSAT halfway loses solutions and the count comes out short.

At these small sizes most random formulas at 4.26 are satisfiable (269 of 330):
the 50% point sits higher for small n and moves to 4.26 as n grows.

Then each check was shown to fail. A script copied the solver, broke one thing,
ran the tests, and put it back. 25 breakages, each one alone (ten more for
deletion are further down):

| breakage | what caught it |
| --- | --- |
| a watch not moved to the new literal | a model that breaks a clause, 4 variables |
| conflict analysis stopping one literal early | learned `[-3]`, not implied by the formula |
| learned clause missing a literal | learned `[2, 3]`, not implied |
| backjumping one level too far | UNSAT where brute force found a model |
| backjumping one level only (chronological) | the first-UIP check: jumped to 10, should be 7 |
| decay never called | activity never decayed after thousands of conflicts |
| decay doing nothing | the same |
| restarts never happening | pigeonhole 8 into 7 never restarted |
| Luby sequence off by one | the sequence check |
| `seen` flags not cleared after analysis | UNSAT where brute force found a model |
| propagation queue not reset on backtrack | a model that breaks a clause |
| a unit clause in the input ignored | pigeonhole 2 into 1 "satisfied" |
| a false clause not reported as a conflict | hangs in `propagate`; the watchdog kills it |
| forced literal stored without its reason | crash in analysis |
| conflict analysis bumping nothing | 8,116 conflicts on three formulas, budget 4,000 |
| a clause cannot span lines | the parser check |
| SATLIB's `%` ending not handled | the parser check |
| a literal past the declared variables accepted | the parser check |
| DPLL never trying false | DPLL disagrees with brute force |
| DPLL missing a false clause | DPLL's model breaks a clause |
| N-queens without the diagonal rule | 2 queens "satisfiable" |
| sudoku without the box rule | 101 solutions where there is one |
| `v` lines dropping the last variable | the command-line model check |
| UNSAT exiting 0 instead of 20 | the command-line check |
| propagations not counted | the stats check |

Five of them passed or hung the first time, which is the useful part:

- Chronological backjumping passed everything, because it is correct. Only a
  check of the jump itself catches it, so the test now watches every conflict:
  the learned clause has exactly one literal from the conflict level, and the
  jump goes to the highest level among the rest.
- Bumping nothing passed too, also correct, just slow. The test now runs three
  125-variable formulas measured at 1,532 conflicts with bumping and 8,116
  without, and allows 4,000.
- Sudoku without boxes hung: the solution counter had no limit and the puzzle
  had thousands of answers. It stops at 100 now.
- A conflict not reported hung inside `propagate`, which a conflict budget
  cannot stop because no conflict is ever counted. `faulthandler` now kills the
  test after 600 seconds with a traceback of where it was. It was 120, but the
  whole suite takes 90 to 150 seconds, so a busy machine tripped it with no hang.
- The propagation count was only checked to be printed, not to be counted.

One I caught before running it. The first decay check bumped two variables and
did the decay itself, in the test, so removing decay from `solve` would have
passed. Decay is now a method that `solve` calls, and the pigeonhole check asks
that thousands of conflicts left the bump larger than it started.

The solver itself passed every test on its first run, so there is no bug story to
tell from writing it. The breakages are the evidence that the tests would have
told me if there had been one.

## Deleting learned clauses

Every conflict adds a clause, and until now none ever left. Each one sits in two
watch lists, so a propagation that walks a list walks past all of them. Now, every
so many conflicts, the solver deletes about half of what it has learned.

### Which half: LBD

I score each learned clause by its LBD, literal block distance, from Glucose
(Audemard and Simon, 2009): the number of distinct decision levels among its
literals, counted when it is learned. A clause with LBD 2 has the asserting
literal and one other level, so once that level's decisions are back it forces
the literal straight away. Glucose calls these glue clauses, and they are never
deleted here. Everything else is sorted by LBD, and from the worse half every
clause that may go, goes.

I picked LBD over clause activity (bumping a clause each time it takes part in a
conflict) because it costs one number per clause, set once, and needs nothing
during the search. Glucose also lowers a clause's LBD when it is used again; I
left that out to keep it simple.

The schedule is Glucose 3's: the first reduction at 2,000 conflicts, and each
interval 300 longer than the one before. The interval has to grow, or the solver
could keep deleting the clauses it needs to finish and go round forever.
`reduce_first=None` turns deletion off, and so does `--keep`.

### What "locked" means

A clause is locked while it is the reason for an assigned literal. Conflict
analysis reads the reasons, so a reduction leaves those alone, and they become
fair game once the literal is unassigned. Original clauses are never touched:
deleting one changes the formula.

Deleting a locked clause anyway turned out to be harmless here, and I checked:
every answer stayed right. In Python the `reason` array still points at the
clause, so the object lives on and analysis can read it. In C the memory would
be freed and reused, which is why solvers there are strict about it. I kept the
rule, and the test still checks it.

### Measured

With and without deletion, in one Python process, the two versions alternating,
median of five runs (three for 9 into 8). The solver is deterministic, so
conflicts and peak do not vary between runs; only time does. Peak is the most
learned clauses held at once.

| instance | answer | conflicts, kept | conflicts, deleted | peak, kept | peak, deleted | reductions | time, kept | time, deleted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| random 3-SAT, 175 variables, a | UNSAT | 6,925 | 5,632 | 6,924 | 3,302 | 2 | 3.43s | 1.94s |
| random 3-SAT, 175 variables, b | UNSAT | 6,992 | 6,730 | 6,991 | 4,076 | 2 | 2.99s | 2.37s |
| random 3-SAT, 200 variables, a | SAT | 14,174 | 16,751 | 14,174 | 6,365 | 6 | 10.85s | 8.22s |
| random 3-SAT, 200 variables, b | SAT | 7,852 | 13,750 | 7,852 | 5,721 | 5 | 3.78s | 6.13s |
| random 3-SAT, 200 variables, c | UNSAT | 23,348 | 25,194 | 23,347 | 7,597 | 8 | 23.32s | 11.26s |
| pigeonhole 8 into 7 | UNSAT | 3,654 | 3,829 | 3,653 | 2,828 | 1 | 1.77s | 1.60s |
| pigeonhole 9 into 8 | UNSAT | 49,555 | 26,647 | 49,554 | 7,594 | 8 | 223.7s | 18.6s |

The random formulas are 4.26 clauses per variable from `random.Random(1)`: the
first and third of 175 variables (the second was easy), then three of 200.

Deletion did not save conflicts in general. It saved some on three of these and
cost some on four, up to 75% more on the second 200-variable formula, which was
also the one where it was slower overall (6.13s against 3.78s). What it did
every time was hold far fewer clauses, 1.3 to 6.5 times fewer at the peak, and
each conflict got cheaper. Pigeonhole 9 into 8 shows it most: 4.5 ms per
conflict with every clause kept, 0.70 ms with deletion, and 12 times faster in
total. The longer a run goes, the more the kept clauses fill the watch lists, so
short runs see little of this. I have not profiled where the time goes; the
watch lists are my explanation, not a measurement.

Pigeonhole 9 into 8 also needed fewer conflicts with deletion, 26,647 against
49,555. I do not know why. A smaller clause database changes which clauses
propagate first and so every later decision; one formula is not enough to say
more.

### How it is checked

The tests run every solve through a subclass whose `reduce` checks, after every
reduction, from outside the solver:

- no original clause is gone, and no clause that was a reason is gone;
- no glue clause is gone, and every deleted clause has an LBD at least as high
  as every clause that could have gone and stayed;
- at least half the learned clauses went, less those that had to stay;
- every original and kept clause sits in exactly the watch lists of its first
  two literals, once each, and no list holds anything else;
- the stored LBDs match LBDs it computes itself, with levels taken from the
  trail and the decision points instead of the solver's level array;
- the interval to the next reduction is longer than the last one.

Those tests use a schedule far more eager than the solver's (first reduction at
10 conflicts, each interval 5 longer), so that even the four-variable formulas
reduce, and every answer in the file (brute force, pigeonhole, queens counts,
sudoku) is checked with deletion running: 1,479 reductions and 94,121 deleted
clauses in one run. Two 200-variable formulas also run on the real schedule,
through 11 reductions, and their models are checked clause by clause. The whole
test took 33 and 43 seconds on two runs.

The eager schedule makes pigeonhole 8 into 7 take 23,652 conflicts instead of
3,829. Deleting that often throws away clauses the proof still needs.

Ten breakages, each alone, all caught:

| breakage | what caught it |
| --- | --- |
| deleting locked clauses | a reason clause deleted |
| deleting one original clause each round | the watch lists check |
| a deleted clause left in one of its two watch lists | the watch lists check |
| deleted clauses left in every watch list | the watch lists check |
| never deleting anything | "deleted 0 of 11" |
| LBD from variables instead of levels | stored LBDs are not the number of levels |
| glue clauses deleted too | a glue clause deleted |
| deleting the better half | kept a worse clause than one deleted |
| the LBD list not pruned with the clauses | stored LBDs are not the number of levels |
| the interval never growing | the interval went from 10 to 10 |

All of them were caught by the reduction checks, so I ran four again with those
checks switched off, leaving only the answers to catch them:

- Deleting an original clause gave a wrong model on pigeonhole 5 into 4.
- Deleting locked clauses passed everything, for the reason above.
- Never deleting, and leaving deleted clauses in every watch list, both gave
  right answers everywhere. Both are sound: a clause left watched is still
  implied by the formula. Each run failed only on the count of reductions on
  the real schedule (8, not the 10 required), because the search went
  differently.

So the answers alone would have missed three of the four. That is why the
invariants are checked directly.

## Minimizing learned clauses

First-UIP analysis stops as soon as one literal of the conflict level is left.
It does nothing about the lower levels: whatever literals from them it met on
the way go into the clause as they are. Some of those are redundant. Now, after
analysis, the solver removes them, the way MiniSat does (Sorensson and Biere,
"Minimizing Learned Clauses", 2009). `minimize=False` turns it off, and so does
`--no-minimize`.

### What makes a literal redundant

Every literal in a learned clause is false. Take one, `q`, that was forced: its
reason clause had every other literal false, and that is why `q` went false.
If each of those other literals is also in the learned clause, then the rest of
the clause already says `q` is false, and `q` adds nothing. Drop it and the
clause says the same thing, shorter.

A decision is never redundant. Nothing forced it, so nothing else in the clause
implies it.

### Why the check recurses

Asking only "is every reason literal in the clause?" misses most of them. A
reason literal that is not in the clause can still follow from the clause: its
own reason may be covered, or its reason's reason. So the check walks back
through reasons, depth first, and a literal goes when every path from it ends
at a literal of the clause or at level 0. Python's recursion limit is 1,000 and
a chain of reasons can be as long as the trail, so `redundant` keeps its own
stack instead of calling itself.

Removing several literals at once is safe because reasons only point back along
the trail. Each removed literal follows from literals assigned before it, and
by induction from the ones that stay.

### The abstract-level trick

Most walks fail, and the shortcut is about failing fast. Before the walk, the
solver ORs together one bit per decision level in the clause (the level modulo
64). A literal at a level whose bit is not set can be given up on at once. The
reason it is safe: propagation runs to a fixed point before every decision, so
a literal forced at level L has another level-L literal in its reason. Follow
that back and you reach the decision of level L, which cannot be removed. If no
literal of level L is in the clause, no literal of level L can follow from it.
The modulo means two levels can share a bit, so the test lets through some
literals that will fail anyway, never one that would pass.

The same argument says something I did not expect. The earliest literal of the
clause at each level can never be removed: following its reasons back only
meets literals of that level from earlier on the trail, none of them in the
clause, down to the decision. So minimizing never empties a level. The backjump
level and the LBD come out the same before and after, every time. The solver
still takes both from the minimized clause, and the test now checks the claim
on every conflict it runs.

The memo stores what each walk found. A variable whose walk succeeded is
removable for the rest of this clause; when a walk fails, every variable on the
path to the failure needed the failing one, so they are all marked not
removable. The memo starts empty for each learned clause.

### Measured

With and without minimization, in one Python process, the two versions
alternating, median of five runs. The search is deterministic, so conflicts and
lengths do not vary between runs; only time does. Length is the average learned
clause length; for the minimized runs, "before" is what first-UIP gave and
"after" is what was learned.

| instance | answer | conflicts, off | length, off | time, off | conflicts, on | length before, on | length after, on | literals removed | time, on |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| random 3-SAT, 100 variables, a | SAT | 320 | 9.1 | 0.05s | 332 | 8.7 | 6.8 | 622 | 0.07s |
| random 3-SAT, 100 variables, b | SAT | 177 | 8.2 | 0.02s | 130 | 8.4 | 7.5 | 120 | 0.01s |
| random 3-SAT, 150 variables, a | SAT | 1,922 | 12.3 | 0.53s | 1,794 | 11.2 | 9.0 | 3,959 | 0.50s |
| random 3-SAT, 150 variables, b | UNSAT | 1,480 | 10.9 | 0.40s | 1,308 | 10.0 | 7.4 | 3,405 | 0.41s |
| random 3-SAT, 200 variables, a | SAT | 3,332 | 14.6 | 1.19s | 5,164 | 14.0 | 11.3 | 13,729 | 2.14s |
| random 3-SAT, 200 variables, b | SAT | 6,577 | 15.7 | 2.40s | 25,918 | 15.0 | 11.7 | 85,993 | 12.94s |
| pigeonhole 8 into 7 | UNSAT | 3,829 | 18.9 | 1.53s | 3,271 | 18.0 | 15.3 | 8,954 | 1.11s |
| pigeonhole 9 into 8 | UNSAT | 26,647 | 25.9 | 22.26s | 35,148 | 26.2 | 22.0 | 148,197 | 29.49s |
| 20 queens | SAT | 105 | 88.9 | 0.03s | 120 | 84.3 | 83.4 | 104 | 0.03s |
| 40 queens | SAT | 206 | 201.7 | 0.13s | 194 | 215.8 | 214.4 | 277 | 0.17s |

The random formulas are 4.26 clauses per variable from `random.Random(3)`, the
first two of each size. The script that ran this is not in the repository.

Minimization did what it says: it removed 11 to 26% of the literals of each
learned clause on the random formulas and 15 to 16% on pigeonhole. On queens it
removed about 1%. It did not make the solver faster here. It took fewer
conflicts on five of the ten and more on five, and the second 200-variable
formula went from 6,577 conflicts to 25,918. Over all ten it took 46.9 seconds
against 28.5 without. Time per conflict hardly moved (0.84 ms on pigeonhole 9
into 8 both ways), so the cost is not the walk itself; it is that a different
clause sends the search somewhere else, and on these formulas the somewhere
else was as often worse as better. That is my reading of the per-conflict
numbers, not a profile. Runs under a tenth of a second are too noisy to read
anything from.

So the honest finding is: shorter clauses every time, no gain in conflicts or
time on these small instances. The paper reports gains on industrial formulas,
which I have none of.

### How it is checked

The test subclass that checks reductions now also checks every minimization,
on every conflict of every solve it runs:

- the minimized clause is a subset of the first-UIP clause, with the same
  asserting literal first;
- it still has exactly one literal at the conflict level, with levels read off
  the trail, not the solver's level array;
- it has the same set of levels as before, which is the claim above;
- the backjump goes to the highest level among the other literals;
- it is exactly the clause a second method gives. That method shares no code
  with `redundant`: one pass forward along the trail collects every variable
  that follows from the clause (a variable follows if it is in the clause, at
  level 0, or its reason's other variables all follow), and a literal goes
  exactly when all of its reason follows. No stack, no memo, no level bits;
  since reasons point back along the trail, one pass is enough.

Soundness is checked apart from all of that: on the 330 brute-force formulas
every clause ever learned, including the ones deleted along the way, must hold
in every model. Before this the check only looked at the clauses still kept at
the end, so with deletion it missed most of them. The command line is checked
to print a nonzero `c minimized` count normally and 0 with `--no-minimize`.

The whole test took 43, 50 and 43 seconds on three runs with these checks. With
minimization the two 200-variable formulas on the real schedule take 15,653
and 8,044 conflicts instead of 16,751 and 13,750, and go through 8 reductions
instead of 11, so that check now asks for 6.

Fourteen breakages, each alone, run on a copy:

| breakage | what caught it |
| --- | --- |
| a literal removed when only the first of its reason's literals is covered | the second method: `[-5, 2]`, should be `[-5, 2, -3]` |
| no recursion: reason literals must be in the clause itself | the second method: removed too little |
| abstract levels shifted by one | the second method: removed too little |
| abstract levels letting everything through | passed, see below |
| the memo marking a failed path removable | the second method: removed too much |
| the memo kept from one clause to the next | the second method: removed too much |
| the asserting literal dropped | the subset check: `[2, 1]` minimized to `[1]` |
| backjump level taken from the clause before minimizing | passed, see below |
| the second watched literal picked before minimizing | jumped to 1 with `[4, 1, 2]` at levels `[3, 1, 2]` |
| every literal at the level of the clause's last literal dropped | minimizing `[2, 1]` to `[2]` emptied a level |
| `seen` not cleared for removed literals | UNSAT where brute force found a model |
| level 0 literals not skipped in the walk | the second method: removed too little |
| minimization never run | the command-line count |
| `--no-minimize` not passed through | the command-line count |

Two passed, and both are correct code:

- Letting every level through the shortcut only makes failing walks longer.
  The answers and the removed literals are the same, and the test took 52
  seconds against 43 unbroken.
- Taking the backjump level from the clause before minimizing gives the same
  number, because no level is ever emptied. The level check now states that
  directly. The real version of this bug is picking the second watched literal
  before minimizing: it can be a literal that then goes, and the clause ends up
  watching a lower level. The backjump check caught that one.

The second method catches most of them, so I ran the four unsound ones again
with it switched off, leaving the answers and the soundness check:

- Removing a literal whose reason is not covered: learned `[6, 4, 3]` on a
  10-variable formula, not implied.
- The memo marking a failed path removable, and the memo kept between clauses:
  both found 3 solutions to 6 queens, not 4.
- Dropping the asserting literal: still the subset check, which does not depend
  on the second method.

So the soundness check and the solution counts would have caught each unsound
one on their own. The second method is what catches the ones that are only
weaker, removing too little, which no answer ever shows.

## Proofs of UNSAT

A SAT answer is easy to check: plug it in. An UNSAT answer says no assignment
works, and the only way to check that without trusting the solver is a proof.
CDCL already makes one as it goes. Every learned clause follows from the
clauses before it by unit propagation: make all its literals false, propagate,
and a conflict comes out. That property is called RUP, and the conflict
analysis is what guarantees it. Minimization keeps it, because each literal it
drops is one whose falsity propagation already derives. So the proof is the
learned clauses in order, then the empty clause, which is RUP when propagation
on the formula and lemmas alone conflicts. That is the level-0 conflict where
the solver gives up.

Deletions go in too, as `d` lines, so a checker can drop the clause and keep
its own work small. They cannot make a wrong proof right, only a right one
wrong, if the solver deleted something a later step needed and still wrote
that step. DRAT also allows RAT steps, which some preprocessing needs; this solver
never writes one, but the checker takes them (see "RAT steps" below).

`check_proof` shares no code with the solver. It keeps clauses in a dictionary
with plain occurrence lists, no watches, and propagates from scratch for every
step, so it is slow (1.4 seconds for 7 pigeons in 6 holes, against 0.15 to
solve it) and simple. A deletion is matched by the set of its literals, not
their order, since the solver reorders literals as it moves its watches.

The test checks 46 proofs: random UNSAT formulas of 20 to 50 variables and
pigeonhole up to 6 into 5, each with minimization on and off and with deletion
forced every few conflicts, 249 deletions in all. The checker has to refuse a
proof with no empty clause, an empty clause that does not follow, a clause used
after it was deleted, a deletion of a clause that is not there, and the real
6-into-5 proof given a formula without the clause that seats one pigeon, which
is satisfiable.

Thirteen breakages, solver side and checker side, each caught: a lemma not
logged, logged with its first literal flipped, the empty clause left out at
either place the solver finds it, clauses still in use logged as deleted, and
in the checker no RUP check, units ignored, the wrong occurrence list, a
falsified clause not counted as a conflict, implied literals not propagated
on, deletions ignored, deletions matched by literal order, and a missing empty
clause accepted. "Deletions ignored" passed at first. The case meant to catch
it deleted a unit, and the broken checker still dropped units from its unit
list, so the test now also deletes a two-literal clause the empty clause
needs.

## What is not here

The tables before the deletion section were measured before deletion existed,
and the deletion tables before minimization existed. I have not rerun them;
pigeonhole 8 into 7, for one, took 3,654 conflicts, then 3,829 with deletion,
and now 3,271 with minimization too. The minimization is MiniSat's recursive
one; Glucose's extra pass with binary clauses is not here. There is no LBD
update when a clause is used again; it was tried and measured, below. The one preprocessing step is variable
elimination, below; subsumption and the rest of SatELite are not here.

## Variable elimination, which did not pay

Resolution on a variable v takes a clause with v and one with -v and joins
what is left of them: from `a b v` and `c -v`, the clause `a b c`. Replace
every clause holding v with every resolvent and v is gone, and the formula is
satisfiable exactly when the old one was. It usually grows, since p clauses
with v and n with -v make up to p times n resolvents, so SatELite only does it
when they are no more than the p + n clauses they replace, and none is longer
than 20 literals. A variable with only one sign has no resolvents at all and
goes for free, which is pure literal elimination falling out of the same rule.
The cheapest variables are tried first, by p times n, and after each pass only
those whose clauses changed are tried again.

The search never sees v, so its answer leaves v at whatever value. Each
eliminated variable keeps the clauses it had with v, and `extend` goes back
through them newest first: v is false unless one of those clauses has every
other literal false, then true. Both cannot be needed, since then the
resolvent of the two clauses would be false as well, and the search satisfied
every resolvent. Newest first matters because a variable eliminated early
kept clauses that mention ones eliminated later, never the other way round.

For proofs, each resolvent follows by unit propagation from its two parents,
so it is written as an added clause before the parents are written as
deleted, and the checker that reads the search's learned clauses sees the
smaller formula exactly as the solver did.

It does what it should. In gate-level circuits, where a gate's variable is
defined by its inputs, it removes a third to a half of the variables: 1,495
of 2,810 in SATLIB's bmc-ibm-2, 4,984 of 9,396 in bmc-ibm-5 (41,207 clauses
down to 31,077). In planning formulas, which have no such definitions, it
finds about ten. But fewer variables did not mean faster here, measured both
ways in one process:

| formula | conflicts | conflicts with --elim | seconds | with --elim |
| --- | --- | --- | --- | --- |
| two 64-bit adders, 8 shuffled copies | 13,690 | 12,453 | 4.0 | 3.6 |
| 5-bit multiplier commutes, 8 copies | 19,376 | 19,888 | 8.1 | 7.4 |
| 6-bit multiplier commutes, 8 copies | 88,566 | 101,539 | 61.0 | 63.5 |
| bmc-ibm-2 | 44 | 21 | 0.07 | 0.45 |
| bmc-ibm-5 | 132 | 185 | 0.3 | 1.4 |
| bmc-ibm-13 | 14,917 | 23,496 | 55 | 63 |
| bmc-ibm-3 | 1,782 | 1,797 | 4.5 | 4.8 |

The SATLIB formulas are all satisfiable and mostly easy for this solver, so
the second or two elimination takes in Python is the whole cost, and on the
harder ones the conflict count moves by as much as a different shuffle of
the same formula moves it. Where MiniSat gains from elimination it is paired
with subsumption and run on formulas a hundred times larger. So it is off
unless asked for. Elimination alone takes about a second on bmc-ibm-5, most
of it building resolvents; looking up each literal's negation in a dict
instead of a list took it from 1.21 to 1.05 seconds, measured in turn.

Ten breakages fail the test. A wrong value for an eliminated variable (the
rule inverted, the wrong sign's clauses kept, oldest first, or no values at
all) loses a solution of a random formula, and resolvents left out of the
proof make its check fail. With no bound, or tautologies kept, elimination
runs until the test's two-minute limit stops it. Two were missed at first:
stopping after one pass only finds fewer variables, which is still right,
so now each random formula is eliminated again and nothing more may go; and
the command line was checked for an `eliminated` line, which is printed with
0 even when `--elim` is not passed on, so now it must not be 0.

## Assumptions, and which of them failed

An assumption is a literal held true for one call to `solve`, not added as a
clause. MiniSat does it the cheapest way: the first decisions are the
assumptions, one level each, in order, before the heuristic picks anything.
Nothing learned depends on them, because a learned clause follows from the
clauses alone and a decision is never part of why, only where. So the same
solver can be asked again with other assumptions and keeps every learned
clause, which is what incremental use (bounded model checking, finding a
minimal unsatisfiable set) relies on. `solve` starts with a jump to level 0
for that reason, and a level-0 conflict now sets `ok` to false, since the
second call would not find it again.

An assumption that already holds still gets its own empty level, so level i
is always assumption i and the next one to try is `assumptions[len(limits)]`.
Leaving the empty level out made the index skip ahead and the test hang.
Restarts jump to level 0 as before and then decide the assumptions again.

When the next assumption p is already false, the search stops with no
conflict to analyze. `failed`, MiniSat's analyzeFinal, walks the trail back
from the top to level 1 through the reasons of everything p's falsity came
from, and every decision it meets is an assumption, since nothing below p is
anything else. Those and p are the core: the formula with just them true has
no solution. It is not minimal, only no bigger than what propagation used; on
the random tests 434 of 542 cores were smaller than the assumptions given. An
empty core means the formula is UNSAT outright.

`--assume` refuses `--dpll`, which has no levels to put them on, and `--proof`, since an UNSAT answer
under assumptions has no empty clause to end the proof in.

The test asks one solver eight times on each of 150 random formulas, deleting
every few conflicts, with 0 to 5 assumptions and sometimes a repeat, and checks
each answer against brute force: a solution must hold every assumption, and a
core must be made of assumptions and leave no solution when made true. Four
breakages fail it: a core of p alone, a core that ignores reasons, no empty
level for an assumption that already holds (the hang), and no jump back to
level 0 before the next call.

## Adding clauses between solves

Assumptions let one solver answer many questions about the same clauses.
The other half of incremental solving, as in MiniSat, is adding clauses
between calls. Everything learned stays true, since a learned clause follows
from the clauses and adding more only removes solutions, so the solver keeps
it all.

`add` was written for building the solver, before any search, and needed two
changes to be safe afterwards. It goes back to level 0 first: a solve that
answers SAT leaves its whole answer on the trail, and a clause added on top
of that would be watched by literals that are only false for now. And it
drops the literals false at level 0. Propagation has already gone past those
assignments, so a clause watching one of them would never be woken, and a
unit or a conflict it should cause would be missed.

`count_models` now uses this: one solver, and each solution, once found, is
forbidden by a clause it alone breaks. Before, it built a new solver for each
solution from a growing list of clauses. Alternated in one process, median of
three: eight queens' 92 solutions take 0.24s instead of 6.88s, seven queens'
40 take 0.04s instead of 0.48s.

The test runs 480 solves on 60 solvers, adding up to three random clauses
after each, with up to three assumptions, and checks each answer against
brute force over the clauses so far. Two breakages fail it: no return to
level 0 before adding, and keeping the literals false at level 0, which the
two-minute watchdog catches as a hang while counting queens.

## Assumptions after elimination: frozen variables

`--assume` used to refuse `--elim`, because elimination may remove an assumed
variable. Then the solver would hold the assumption on a variable no clause
mentions, and `extend` would afterwards give it whatever value the clauses it
was taken from need, so a model could break its own assumption, or a formula
with no solution under the assumptions could be called satisfiable. MiniSat's
answer is to freeze such variables: `eliminate` now takes `frozen`, and
`solve` passes the variables of every assumption, which elimination skips.

That is enough for the core too. Assumptions are unit clauses on frozen
variables, so eliminating any other variable from the formula with them
added gives the eliminated formula with the same units added. The formula
left after elimination fails under a set of assumptions exactly when the
original does, and a core found on one is a core of the other.

The test solves 300 random formulas with elimination and one to three
assumptions, and checks each answer against brute force on the original
formula: a model must satisfy it and hold every assumption, and a core must be
made of assumptions and leave no solution. It also checks a formula worked by
hand, `1 2` and `-2 3` with 3 assumed false, where 1 and 2 go but 3 stays and
the only answer is 1, -2, -3, and the command line with `--queens 4 --elim
--assume 1`. Eight breakages were tried and all eight fail it: frozen ignored,
frozen inverted, only positive assumptions frozen, only the first one, none,
no elimination at all under assumptions, the model not extended, and the
command line still refusing the pair.

## Compressed input

SAT Competition benchmarks are published as `.cnf.xz`, and MiniSat reads gzip
without being asked, so `read_cnf` unpacks gzip, xz and bzip2 with the standard
library before parsing. It goes by the file's first bytes, not its name, so a
renamed file still works and a plain file whose name ends in `.gz` is not
mangled. A truncated or corrupt archive is reported as a bad file, exit 1, with
no traceback. The whole file is read into memory either way, as before.

That last claim was only half tested. The test cut the archive short, which
every codec reports as `EOFError` or `OSError`. A gzip file damaged in the
middle raises `zlib.error` instead, which is neither, and it came out as a
traceback. It is caught now, and the test flips a byte in each archive as well
as cutting it.

## What counts as a number

The parser turned each token into a literal with `int()`, and Python's `int()`
reads more than DIMACS allows: `1_2` is 12, `+1` is 1, and the digits of other
scripts count too. So a file with a typo such as `1_2` was not refused, it was
solved as a different formula, and the answer was for a problem nobody wrote.
Tokens are now checked to be an optional minus and the digits 0 to 9 before
`int()` sees them, and the clause count on the `p cnf` line, which was not
looked at, must be a number too. It is still not compared with the number of
clauses that follow, since real files get that wrong and solve fine.

Three smaller things in the same place. A second `p cnf` line used to replace
the first, so a file could declare 2 variables, then 9, and use 9; it is now
an error. A byte-order mark, which some Windows editors write, hid the `p` of
the first line and gave the misleading "a clause before the 'p cnf' line"; it
is skipped. And a byte that is not UTF-8, say a Latin-1 accent in a comment,
refused the whole file; such bytes now decode as a replacement character,
which is harmless in a comment and still "not a literal" in a clause.

## A board of 0 or fewer queens

`--queens 0` was taken for no board at all, because the check was whether the
option was truthy, so it answered "give a CNF file, --queens or --sudoku" when
one had been given. `--queens -1` went the other way: the formula builder made
one empty-range clause set over a single variable and printed
"s SATISFIABLE" with `v -1 0`, a solution to no puzzle. Both now stop with
"--queens needs a board of 1 by 1 or more". `test_sat.py` runs the command
line with 0 and -1 and fails on the old code.

## --count with --assume

`--assume` was read after `--count` had already printed and returned, so
`--count --assume 1` counted every solution, with or without variable 1, and
said nothing. The literals are now read straight after the formula, and
`--count` adds each one as a unit clause, which counts exactly the solutions
where they hold. `--cnf`, `--verify` and `--check-proof` only read the formula,
so they now refuse `--assume` instead of ignoring it too. `test_sat.py` counts
20 random formulas of 8 variables under two held literals and compares each
with a count of all 256 assignments; the old code fails on the first.

## --verify on an answer with no model

`--verify` only checks a model, but it ran on anything. Given another
solver's `s UNSATISFIABLE`, or an empty file, it found no true literals and
reported the first clause as `unsatisfied clause: 1 2 0`, which reads as if
the solver's model were wrong. Now an UNSAT claim says that a model cannot
show it and points to `--check-proof`, and an answer with no `v` lines says
there is no model to check. Both exit 1. The test runs both, plus a lone
`s SATISFIABLE`; the old code names a clause for all three.

## A proof file that cannot be written

`--proof FILE` opened its file only after the solver had finished, so a
missing folder threw a traceback at the end of the search, and on a hard
formula that is a long time to wait for nothing. The file is now opened
before solving starts. A bad path prints `sat: FILE: reason` and exits 1
without solving. The test asks for a proof in a folder that does not exist;
the old code prints its answer and then the traceback.

## A time limit

Every competition runs a solver under a time limit, and a solver that runs out says `s UNKNOWN` and exits 0, neither 10 nor 20. This one had no limit at all, so a hard formula ran until it was killed, and the kill left nothing a script could read. `--timeout SECONDS` sets a deadline that `Solver.solve` checks once per conflict, the same place `max_conflicts` is checked. Conflicts here come a few hundred microseconds apart, so it stops within a hair of the limit: 11 pigeons into 10 holes with `--timeout 1` reports 1.000s.

Out of time is not UNSAT, so `solve` returns no model and sets `stats["timed_out"]`, and the command line prints `s UNKNOWN` before it would look at the model. A `--proof` file of a search cut short has no empty clause, so it proves nothing; it is removed rather than left where it could be checked and fail, or be taken for a proof. The test runs that pigeonhole formula with 0.3 seconds, checks the answer and that the proof is gone, and checks that 0, negatives, nan and inf are refused. Leaving the proof in place is caught.

## Binary proofs

`--check-proof` read text DRAT only, but kissat and CaDiCaL write binary DRAT unless told otherwise, so their proofs could not be checked here. In binary, each clause is the byte `a` or `d`, then each literal as an unsigned number, 2v for v and 2v+1 for -v, in 7-bit groups lowest first with the top bit set on all but the last, then a 0 byte. `proof_text` turns that into the text form and the checker runs unchanged. Every binary clause ends in a 0 byte and text never has one, so that byte is how the two are told apart, even for a binary proof whose first clause is a deletion and so starts with `d`.

The test decodes the example from the format's own description, `d -63 -8193`, and a real pigeonhole proof encoded by an encoder in the test, and refuses a bad tag, a proof cut off inside a clause, variable 0 and bytes that are neither form. On the command line the binary proof is verified and a cut one is refused in one line. Swapping the signs and reading the file as text are each caught.

## RAT steps

The checker refused any step that unit propagation could not prove, so a proof from a solver whose preprocessing writes RAT steps failed at that line. A clause C is RAT on its first literal p when, for every clause D in the database holding -p, the resolvent C plus D without -p follows by unit propagation. Adding such a clause can lose solutions but never all of them, so a proof of "no solution" stays sound. The pivot is the first literal as written, which is what drat-trim takes too. RUP is tried first, since it is cheaper and covers nearly every step; RAT is only tried when it fails, and the empty clause has no first literal, so it must be RUP.

The test uses the example from drat-trim's README, whose first step `-1 0` is RAT but not RUP, adds a clause on a new variable that is RAT only when that variable comes first, and keeps a clause that is neither refused. Taking every non-RUP clause, and pivoting on the last literal instead of the first, are each caught.

## Updating LBD on reuse, which did not pay

Glucose recounts a learned clause's LBD each time conflict analysis uses it as a reason, and keeps the new count when it is lower, so a clause that has become more useful since it was learned is less likely to be deleted. I tried it on 2026-12-18: at the start of each step of the walk back from a conflict, a learned clause above LBD 2 gets its levels counted again. The LBDs moved from a list beside `learnts` to a dict keyed by the clause, so a reason can be looked up. The test harness checked every lowered value independently, by counting levels off the trail, and over the suite 103,349 LBDs were lowered, each one right.

It did not pay. Measured against the version without it in one Python process, alternating, median of three runs, on the first three random 3-SAT formulas of 175 and of 200 variables from `random.Random(1)` (4.26 clauses per variable) and pigeonhole 8 into 7:

| instance | answer | conflicts, without | conflicts, with | time, without | time, with |
| --- | --- | --- | --- | --- | --- |
| random 175 #0 | UNSAT | 4,495 | 4,862 | 2.07s | 2.36s |
| random 175 #1 | SAT | 697 | 697 | 0.20s | 0.24s |
| random 175 #2 | UNSAT | 6,821 | 6,914 | 3.21s | 3.26s |
| random 200 #0 | SAT | 15,653 | 14,448 | 9.27s | 8.51s |
| random 200 #1 | SAT | 8,044 | 11,211 | 5.14s | 7.95s |
| random 200 #2 | UNSAT | 19,395 | 19,931 | 12.70s | 13.51s |
| pigeonhole 8 into 7 | UNSAT | 3,271 | 3,206 | 1.56s | 1.63s |

It was faster on one formula and slower on six, by up to 55% on the second 200-variable one. Conflicts went up on four and down on two. Even where the count fell, as on pigeonhole, the recount cost more than it saved, since every reason now pays a dict lookup and a learned one a set of its levels. These formulas are small and random, and Glucose's gain was reported on industrial ones whose clauses keep their structure; formulas like those are not in this test set, so this says only that it does not help here. The change was not kept.

## Reading the formula from a pipe

`sat.py -` reads standard input through the same unpacking as a file, so `zcat big.cnf.gz | python sat.py -` and a generator piped straight in both work. Before, `-` was looked up as a file called `-` and failed. The test feeds one formula plain, gzipped, xz'd and bzip2'd, checks each model against the clauses, then an UNSAT formula and a bad one for the one-line error. Making `-` an ordinary file name again fails the first run, which is the only breakage it needs to catch.

## --verify and an answer for another formula

`--verify` took any integers on a `v` line, so an answer file written for a bigger formula passed as long as the clauses it did know were satisfied, and a stray word on a `v` line gave Python's own `invalid literal for int()` message. Now a literal past the formula's declared variables is refused with `the answer sets variable 3, but the formula has only 2`, and a token that is not a number is named as `'x'`, which is not a literal. The test writes both answers against a two variable formula. Two breakages turn it red: dropping the variable check lets the answer through with `c verified`, and dropping the friendly message lets Python's text show.

## A reader that quits early

`python sat.py --queens 14 --cnf | head -1` printed the first line and then a BrokenPipeError traceback, because head closes the pipe while the rest of the formula is still being written. The same happened to a long `v` line printed into a closed pipe. The entry point now catches it, points standard output at the null device so the flush at exit has nothing to complain about, and exits 141, the status a shell reports for a process killed by SIGPIPE.

The test starts the real solver on a 4,200 clause formula, far more than a pipe holds, reads one line, closes the pipe and demands an empty stderr and status 141. Not catching the error and exiting 0 instead of 141 each fail it. Removing the redirect to the null device is not caught: the error is raised inside the write, so nothing is left to flush on this path, and the redirect stays as the safeguard Python's documentation recommends.
