"""Where a key's sources went: the pure re-keying (renames.py) and the reading of git's rename listing (git_renames.py)."""
from __future__ import annotations

import unittest
from typing import Dict, Optional

from ratchets import git_renames
from ratchets import renames


class Moved:
    def __init__(self, where: Dict[str, Optional[str]]) -> None:
        self.where = where

    def follow(self, path: str) -> Optional[str]:
        return self.where.get(path, path)


class RenamesTest(unittest.TestCase):
    def test_rename_target_reads_the_rename_triples_of_a_name_status_listing(self) -> None:
        fields = ["R100", "old.py", "new.py", "M", "kept.py", "R087", "a.py", "b.py"]
        self.assertEqual(git_renames.rename_target(fields, "old.py"), "new.py")
        self.assertEqual(git_renames.rename_target(fields, "a.py"), "b.py")
        self.assertIsNone(git_renames.rename_target(fields, "kept.py"))

    def test_a_key_is_re_keyed_to_where_each_source_went_and_gone_sources_have_no_key(self) -> None:
        self.assertEqual(renames.moved_key("old.py:f#2", Moved({"old.py": "new.py"})), "new.py:f#2")
        self.assertEqual(renames.moved_key("a.py|b.py", Moved({"a.py": "c.py"})), "b.py|c.py")
        self.assertIsNone(renames.moved_key("gone.py:f", Moved({"gone.py": None})))

    def test_a_moved_row_is_recognised_only_at_or_above_its_value(self) -> None:
        before = {"old.py:f": 12.0}
        self.assertEqual(renames.moved_from("new.py:f", 12.0, before, {}, Moved({"old.py": "new.py"})), "old.py:f")
        self.assertIsNone(renames.moved_from("new.py:f", 13.0, before, {}, Moved({"old.py": "new.py"})))


if __name__ == "__main__":
    unittest.main()
