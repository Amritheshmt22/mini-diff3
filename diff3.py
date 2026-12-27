#!/usr/bin/env python3
"""minidiff3 - three-way merge, the way git and diff3 do it.

Given a common ancestor (base) and two edited copies (ours, theirs), work out
what each side changed and combine them:

  * only one side touched a region  -> take that side
  * both sides made the same change -> take it once, no conflict
  * both sides changed it differently, and the regions overlap -> conflict

Conflicts are written with the familiar markers so the result can be opened in an
editor and fixed by hand.
"""

import difflib
import sys

__all__ = ["merge", "Hunk"]

OURS = "<<<<<<< ours"
SEPARATOR = "======="
THEIRS = ">>>>>>> theirs"


class Hunk:
    """One changed region: base[start:end] becomes `lines`."""

    __slots__ = ("start", "end", "lines")

    def __init__(self, start, end, lines):
        self.start = start
        self.end = end
        self.lines = list(lines)

    def __repr__(self):
        return "Hunk(%d, %d, %r)" % (self.start, self.end, self.lines)

    def is_insertion(self):
        return self.start == self.end


def diff_hunks(base, other):
    """The edits that turn `base` into `other`, as base-range hunks."""
    matcher = difflib.SequenceMatcher(None, base, other, autojunk=False)
    hunks = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        hunks.append(Hunk(i1, i2, other[j1:j2]))
    return hunks


def _overlap(a, b):
    """Do two hunks need to be decided together?

    Strict overlap of their base ranges, plus the special case of two insertions
    at the same point: those have no range at all, and both writing at the same
    spot is exactly the case a merge has to ask about. Two changes that merely
    touch (one ends where the other begins) are independent and merge cleanly.
    """
    if a.is_insertion() and b.is_insertion():
        return a.start == b.start
    if a.start < b.end and b.start < a.end:
        return True
    if a.is_insertion():
        return b.start < a.start < b.end
    if b.is_insertion():
        return a.start < b.start < a.end
    return False


def _apply(base, hunks, start, end):
    """Apply the hunks that fall inside base[start:end] and return the result."""
    out = []
    position = start
    for hunk in sorted(hunks, key=lambda h: (h.start, h.end)):
        if hunk.start < start or hunk.start > end:
            continue
        out.extend(base[position:hunk.start])
        out.extend(hunk.lines)
        position = max(position, hunk.end)
    out.extend(base[position:end])
    return out


def merge(base, ours, theirs, ours_label=OURS, theirs_label=THEIRS):
    """Return (merged_lines, conflict_count)."""
    base = list(base)
    ours_hunks = diff_hunks(base, list(ours))
    theirs_hunks = diff_hunks(base, list(theirs))

    events = sorted([(h.start, h.end, "ours", h) for h in ours_hunks] +
                    [(h.start, h.end, "theirs", h) for h in theirs_hunks],
                    key=lambda event: (event[0], event[1]))

    merged = []
    conflicts = 0
    position = 0
    index = 0

    while index < len(events):
        start = events[index][0]
        merged.extend(base[position:start])
        position = start

        cluster = [events[index]]
        end = events[index][1]
        index += 1
        while index < len(events):
            candidate = events[index]
            # Strict overlap only. An earlier version also clustered anything
            # that merely touched the end of the region, which turned "theirs
            # deletes line 3, ours appends after it" into a conflict even though
            # both edits can be applied. Two insertions at the same point are the
            # one touching case that must conflict, and _overlap covers that.
            if candidate[0] < end or _overlap(cluster[-1][3], candidate[3]):
                cluster.append(candidate)
                end = max(end, candidate[1])
                index += 1
                continue
            break

        ours_here = [event[3] for event in cluster if event[2] == "ours"]
        theirs_here = [event[3] for event in cluster if event[2] == "theirs"]

        if ours_here and not theirs_here:
            merged.extend(_apply(base, ours_here, start, end))
        elif theirs_here and not ours_here:
            merged.extend(_apply(base, theirs_here, start, end))
        else:
            ours_result = _apply(base, ours_here, start, end)
            theirs_result = _apply(base, theirs_here, start, end)
            if ours_result == theirs_result:
                merged.extend(ours_result)          # both made the same edit
            else:
                conflicts += 1
                merged.append(ours_label + "\n")
                merged.extend(ours_result)
                merged.append(SEPARATOR + "\n")
                merged.extend(theirs_result)
                merged.append(theirs_label + "\n")

        position = end

    merged.extend(base[position:])
    return merged, conflicts


# ----------------------------------------------------------------------
# command line
# ----------------------------------------------------------------------

def _usage(stream=sys.stdout):
    print("usage: diff3.py OURS BASE THEIRS [-o OUT] [-q]", file=stream)


def main(argv):
    if len(argv) < 4:
        _usage(sys.stderr)
        return 2

    ours_path, base_path, theirs_path = argv[1:4]
    output_path = None
    quiet = False

    index = 4
    while index < len(argv):
        if argv[index] == "-o" and index + 1 < len(argv):
            output_path = argv[index + 1]
            index += 2
            continue
        if argv[index] == "-q":
            quiet = True
            index += 1
            continue
        _usage(sys.stderr)
        return 2

    try:
        with open(base_path, "r", encoding="utf-8") as handle:
            base = handle.readlines()
        with open(ours_path, "r", encoding="utf-8") as handle:
            ours = handle.readlines()
        with open(theirs_path, "r", encoding="utf-8") as handle:
            theirs = handle.readlines()
    except OSError as err:
        print("diff3: %s" % err, file=sys.stderr)
        return 2

    merged, conflicts = merge(base, ours, theirs, ours_label=OURS, theirs_label=THEIRS)

    if output_path:
        with open(output_path, "w", encoding="utf-8") as handle:
            handle.writelines(merged)
        if not quiet:
            print("%s: %d conflict%s" % (output_path, conflicts, "" if conflicts == 1 else "s"))
    else:
        sys.stdout.writelines(merged)

    if conflicts and quiet:
        print("diff3: %d conflict%s" % (conflicts, "" if conflicts == 1 else "s"), file=sys.stderr)
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
