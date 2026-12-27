# mini-diff3

Three-way merge in one Python file. Give it a common ancestor and two edited
copies, and it works out what each side changed and combines them: taking either
side where only one changed something, taking the change once where both made the
same one, and writing a conflict where they disagree.

```
$ python3 diff3.py ours.py base.py theirs.py -o merged.py
merged.py: 0 conflicts
$ echo $?
0
```

With a real conflict:

```
$ python3 diff3.py ours.py base.py theirs.py
<<<<<<< ours
OURS_REPLACED_LINE_40
=======
THEIRS_REPLACED_LINE_40
>>>>>>> theirs
$ echo $?
1
```

## What it does

- Diffs `base -> ours` and `base -> theirs` as line edits.
- Groups edits that overlap into regions, and decides each region once.
- Emits a merged file, or conflict markers in the familiar format.
- Exits 0 when the merge is clean and 1 when there are conflicts, so it works in
  a script.
- `-o FILE` writes the result, `-q` keeps the output quiet.

## How it works

```
base --diff--> ours hunks      \
                                >-- cluster overlapping hunks --> decide each region
base --diff--> theirs hunks    /
```

**Step 1: two diffs, one ancestor.** Each side is diffed against the same base,
so every edit is expressed as a range of *base* lines and a replacement. A hunk
is `base[start:end]` becomes `lines`, which makes edits from opposite sides
directly comparable.

**Step 2: cluster overlapping edits.** All hunks from both sides are sorted by
their base position. Any hunk that strictly overlaps the region being collected
joins that region; the region grows until the next hunk starts after it ends.

**Step 3: decide each region.** One rule per case:

| in the region | result |
| --- | --- |
| only ours changed | take ours |
| only theirs changed | take theirs |
| both changed, and the results are identical | take it once, no conflict |
| both changed, results differ | conflict markers |

That third row is why two branches making the same edit merge cleanly instead of
producing a conflict nobody needs to resolve.

**The subtle part is what counts as overlapping.** Strict overlap only: edits that
merely touch, where one ends exactly where the other begins, are independent and
both apply. The one exception is two insertions at the same point — they have no
range at all, and both writing at the same spot is exactly the case a merge has
to ask about. Getting this wrong is how a merge tool earns a reputation: see the
bug section.

## Run it

```bash
python3 diff3.py OURS BASE THEIRS              # merged text on stdout
python3 diff3.py OURS BASE THEIRS -o out.txt   # write it, report the conflict count
python3 diff3.py OURS BASE THEIRS -q           # only report conflicts on stderr
sh tests/run_tests.sh                          # 28 tests
```

```python
import diff3
merged_lines, conflicts = diff3.merge(base_lines, ours_lines, theirs_lines)
```

No dependencies beyond the Python 3 standard library (`difflib` does the diffs).

## Real output

Two independent edits on a real source file — one branch adds a header comment,
the other adds a trailing comment:

```
$ python3 diff3.py ours.py base.py theirs.py -o merged.py
merged.py: 0 conflicts
$ head -1 merged.py
# OURS: a header comment added by one branch
$ tail -1 merged.py
        return obj, end  # THEIRS: trailing comment
```

Both edits are in the output and nothing else moved. The same file with both
branches rewriting the same line:

```
$ python3 diff3.py ours2.py base.py theirs2.py -o merged2.py
merged2.py: 1 conflict
$ echo $?
1
$ sed -n '41,45p' merged2.py
<<<<<<< ours
OURS_REPLACED_LINE_40
=======
THEIRS_REPLACED_LINE_40
>>>>>>> theirs
```

Speed, on a 10,000-line file with edits at both ends:

| file | time | conflicts |
| --- | --- | --- |
| 10,000 lines, 3 independent edits | 10 ms | 0 |

## Tests

28 tests in `tests/test_diff3.py`, run with `sh tests/run_tests.sh`:

- clean merges: no changes, one side only, both sides the same change, opposite
  ends, adjacent lines, insertions at different points, both deleting the same
  line, an empty base with identical content
- conflicts: the same line changed two ways, two insertions at one point,
  delete against modify, both appending, a multi-line block, an empty base with
  different content, two separate conflicts counted separately, custom labels
- a deletion and an insertion at the boundary of each other both applying
- line handling: trailing newlines kept, a file without a final newline, blank
  lines as content
- the command line: exit 0 and 1, `-o`, `-q`, bad usage, a missing file

## Two bugs this caught in itself

**1. A deletion and an insertion that merely touched were reported as a
conflict.** Theirs deletes line 3; ours appends a line after it. Both edits can
be applied — the result is the deletion plus the appended line — but the
clustering rule treated "the next hunk starts exactly where this region ends" as
overlap, so the merge asked the user to resolve something that was never in
question. Found by probing boundary cases after the tests passed: the tests only
covered changes that clearly overlapped or clearly did not. The fix is strict
overlap, with two insertions at one point as the single touching case that still
conflicts.

**2. One of my own tests asserted a merge that could not happen.** The CLI test
expected `A\nb\nY\nc\n` from a base of `a,b,c` where one side changed line 1 and
the other replaced line 2 — which is four lines out of a three-line file. The
merge was right (`A\nY\nc\n`) and the expectation was wrong, written by eye
instead of by working the case through. Worth keeping in mind: in a merge tool,
the test is the specification, so a careless expectation is worse than no test.

## Limits

- Line-based only: a change of one word in a line conflicts with any other change
  to that line, which is why real tools can feel smarter than this.
- Conflicts show only `ours` and `theirs`. `diff3 -m` also shows the base version
  inside the conflict, which is genuinely useful when resolving by hand.
- No rename detection, no binary handling, no CRLF normalisation: bytes are lines
  and lines are compared exactly.
- No `--ours` / `--theirs` resolution shortcut, no `git merge-file` compatibility
  flags.
- The diff is `difflib.SequenceMatcher`, which is not the same algorithm as git's
  Myers diff, so the same inputs can produce different (both valid) hunk shapes.
- Everything is held in memory; there is no streaming for very large files.

## What I learned

- Three-way merge is mostly bookkeeping about *ranges in the ancestor*, not about
  text. Once every edit is expressed against the base, the decision table is four
  lines long.
- The hard part is the definition of overlap, and it is hard because the intuitive
  definition is wrong: touching is not overlapping, except for insertions at the
  same point. That exception is not a special case to be embarrassed about; it is
  the case where the tool must ask a human.
- "Both sides made the same change" has to be decided by comparing results, not
  by comparing edits. Two different hunks can produce identical text, and
  reporting that as a conflict is noise.
- Testing a merge tool means testing the decision table, not the diff. Every case
  that failed here was a boundary question, not a diff question.

## AI assistance

Built with an AI coding agent (Instinct), directed and reviewed by Amrithesh Mt:
the merge algorithm, the tests and this README were produced in that session, and
every output above is copied from real runs of this code on real files from this
machine. It is not a copy of an existing implementation. The bugs listed above
were real failures hit while building it, kept in rather than tidied away.
