"""Tests for minidiff3: which edits combine cleanly, which conflict, and what
the conflict output looks like."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import diff3
from diff3 import merge


def lines(*items):
    return [item + "\n" for item in items]


class TestCleanMerges(unittest.TestCase):
    def test_no_changes(self):
        merged, conflicts = merge(lines("a", "b"), lines("a", "b"), lines("a", "b"))
        self.assertEqual(merged, lines("a", "b"))
        self.assertEqual(conflicts, 0)

    def test_only_ours_changed(self):
        merged, conflicts = merge(lines("a", "b"), lines("A", "b"), lines("a", "b"))
        self.assertEqual(merged, lines("A", "b"))
        self.assertEqual(conflicts, 0)

    def test_only_theirs_changed(self):
        merged, conflicts = merge(lines("a", "b"), lines("a", "b"), lines("a", "B"))
        self.assertEqual(merged, lines("a", "B"))
        self.assertEqual(conflicts, 0)

    def test_both_made_the_same_change(self):
        merged, conflicts = merge(lines("a", "b", "c"), lines("a", "X", "c"), lines("a", "X", "c"))
        self.assertEqual(merged, lines("a", "X", "c"))
        self.assertEqual(conflicts, 0)

    def test_changes_at_opposite_ends_both_apply(self):
        base = lines("1", "2", "3", "4", "5")
        ours = lines("ONE", "2", "3", "4", "5")
        theirs = lines("1", "2", "3", "4", "FIVE")
        merged, conflicts = merge(base, ours, theirs)
        self.assertEqual(merged, lines("ONE", "2", "3", "4", "FIVE"))
        self.assertEqual(conflicts, 0)

    def test_adjacent_changes_do_not_conflict(self):
        # Ours edits line 2, theirs edits line 3: different lines, no conflict.
        base = lines("a", "b", "c", "d")
        merged, conflicts = merge(base, lines("a", "B", "c", "d"), lines("a", "b", "C", "d"))
        self.assertEqual(merged, lines("a", "B", "C", "d"))
        self.assertEqual(conflicts, 0)

    def test_insertions_at_different_points_both_apply(self):
        base = lines("a", "b", "c", "d")
        ours = lines("a", "x", "b", "c", "d")
        theirs = lines("a", "b", "c", "y", "d")
        merged, conflicts = merge(base, ours, theirs)
        self.assertEqual(merged, lines("a", "x", "b", "c", "y", "d"))
        self.assertEqual(conflicts, 0)

    def test_a_deletion_and_an_insertion_at_its_boundary_both_apply(self):
        # Theirs deletes line "c"; ours appends "d" after it. Both edits survive:
        # this used to be reported as a conflict because the regions touched.
        base = lines("a", "b", "c")
        merged, conflicts = merge(base, lines("a", "b", "c", "d"), lines("a", "b"))
        self.assertEqual(merged, lines("a", "b", "d"))
        self.assertEqual(conflicts, 0)

    def test_both_delete_the_same_line(self):
        base = lines("a", "b", "c")
        merged, conflicts = merge(base, lines("a", "c"), lines("a", "c"))
        self.assertEqual(merged, lines("a", "c"))
        self.assertEqual(conflicts, 0)

    def test_empty_base_with_the_same_new_content(self):
        merged, conflicts = merge([], lines("new"), lines("new"))
        self.assertEqual(merged, lines("new"))
        self.assertEqual(conflicts, 0)


class TestConflicts(unittest.TestCase):
    def test_the_same_line_changed_differently(self):
        merged, conflicts = merge(lines("a", "b", "c"), lines("a", "X", "c"), lines("a", "Y", "c"))
        self.assertEqual(conflicts, 1)
        self.assertEqual(merged, [
            "a\n",
            "<<<<<<< ours\n", "X\n",
            "=======\n",
            "Y\n",
            ">>>>>>> theirs\n",
            "c\n",
        ])

    def test_two_insertions_at_the_same_point(self):
        base = lines("a", "b")
        merged, conflicts = merge(base, lines("a", "x", "b"), lines("a", "z", "b"))
        self.assertEqual(conflicts, 1)
        self.assertIn("<<<<<<< ours\n", merged)
        self.assertIn(">>>>>>> theirs\n", merged)

    def test_delete_against_modify(self):
        base = lines("a", "b", "c")
        merged, conflicts = merge(base, lines("a", "c"), lines("a", "B", "c"))
        self.assertEqual(conflicts, 1)

    def test_both_append_different_lines(self):
        base = lines("a", "b")
        merged, conflicts = merge(base, lines("a", "b", "ours"), lines("a", "b", "theirs"))
        self.assertEqual(conflicts, 1)

    def test_a_multi_line_block_changed_both_ways(self):
        base = lines("a", "b", "c", "d", "e")
        merged, conflicts = merge(base, lines("a", "X", "Y", "e"), lines("a", "P", "Q", "e"))
        self.assertEqual(conflicts, 1)
        self.assertEqual(merged[0], "a\n")
        self.assertEqual(merged[-1], "e\n")

    def test_empty_base_with_different_content(self):
        merged, conflicts = merge([], lines("one"), lines("two"))
        self.assertEqual(conflicts, 1)

    def test_two_separate_conflicts_are_counted_separately(self):
        base = lines("a", "b", "c", "d", "e", "f")
        ours = lines("a", "X", "c", "d", "Y", "f")
        theirs = lines("a", "P", "c", "d", "Q", "f")
        merged, conflicts = merge(base, ours, theirs)
        self.assertEqual(conflicts, 2)
        self.assertEqual(merged.count("<<<<<<< ours\n"), 2)
        self.assertEqual(merged.count("=======\n"), 2)

    def test_a_conflict_keeps_the_untouched_lines_around_it(self):
        base = lines("keep1", "b", "keep2")
        merged, conflicts = merge(base, lines("keep1", "X", "keep2"), lines("keep1", "Y", "keep2"))
        self.assertEqual(conflicts, 1)
        self.assertEqual(merged[0], "keep1\n")
        self.assertEqual(merged[-1], "keep2\n")

    def test_custom_labels(self):
        merged, conflicts = merge(lines("a"), lines("x"), lines("y"),
                                  ours_label="<<<<<<< feature", theirs_label=">>>>>>> main")
        self.assertEqual(conflicts, 1)
        self.assertIn("<<<<<<< feature\n", merged)
        self.assertIn(">>>>>>> main\n", merged)


class TestLineHandling(unittest.TestCase):
    def test_trailing_newlines_are_preserved(self):
        merged, _ = merge(["a\n", "b"], ["a\n", "B"], ["a\n", "b"])
        self.assertEqual(merged, ["a\n", "B"])

    def test_a_file_without_a_final_newline_still_merges(self):
        merged, conflicts = merge(["a", "b"], ["A", "b"], ["a", "b"])
        self.assertEqual(merged, ["A", "b"])
        self.assertEqual(conflicts, 0)

    def test_blank_lines_are_content(self):
        base = ["a\n", "\n", "b\n"]
        merged, conflicts = merge(base, ["a\n", "\n", "B\n"], base)
        self.assertEqual(merged, ["a\n", "\n", "B\n"])
        self.assertEqual(conflicts, 0)


class TestCommandLine(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.base = self.write("base.txt", "a\nb\nc\n")
        self.ours = self.write("ours.txt", "a\nX\nc\n")
        self.theirs = self.write("theirs.txt", "a\nY\nc\n")
        self.clean_ours = self.write("clean_ours.txt", "A\nb\nc\n")

    def write(self, name, text):
        path = os.path.join(self.directory, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = diff3.main(["diff3.py"] + list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_clean_merge_exits_0(self):
        code, out, _ = self.run_cli(self.clean_ours, self.base, self.theirs)
        self.assertEqual(code, 0)
        self.assertEqual(out, "A\nY\nc\n")

    def test_conflict_exits_1(self):
        code, out, _ = self.run_cli(self.ours, self.base, self.theirs)
        self.assertEqual(code, 1)
        self.assertIn("<<<<<<< ours", out)

    def test_output_file(self):
        target = os.path.join(self.directory, "merged.txt")
        code, out, _ = self.run_cli(self.ours, self.base, self.theirs, "-o", target)
        self.assertEqual(code, 1)
        self.assertIn("1 conflict", out)
        with open(target, encoding="utf-8") as handle:
            self.assertIn("<<<<<<< ours", handle.read())

    def test_quiet(self):
        code, out, err = self.run_cli(self.ours, self.base, self.theirs, "-o",
                                      os.path.join(self.directory, "m2.txt"), "-q")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("1 conflict", err)

    def test_bad_usage_exits_2(self):
        self.assertEqual(self.run_cli(self.base)[0], 2)
        self.assertEqual(self.run_cli("a", "b", "c", "--nonsense")[0], 2)

    def test_missing_file_exits_2(self):
        code, _, err = self.run_cli(os.path.join(self.directory, "nope"), self.base, self.theirs)
        self.assertEqual(code, 2)
        self.assertIn("diff3:", err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
