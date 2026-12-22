"""bump_lock.take under an interleaving: two bumps that both read the same dead holder must not both end up holding the lock.
The steps are injected (a hook on the first `alive` question), no threads and no sleeps. Names are placeholders."""
import unittest
from typing import Callable, Dict, List, Optional, Set, Tuple, cast

from ratchets import bump_lock
from ratchets.bump_ports import Host

LOCKS = "/runs/locks"
LOCK = f"{LOCKS}/service-b"
DEAD = bump_lock.Holder(777, "laptop", "v0.9.9", 500, "")


class MemoryHost:
    """Just the lock's side of Host: a set of directories and a dict of files, one process identity."""

    def __init__(self, pid: int, folders: Set[str], files: Dict[str, str], alive: Set[int]):
        self.pid, self.folders, self.files, self.live = pid, folders, files, alive
        self.on_alive: Optional[Callable[[], object]] = None

    def identity(self) -> Tuple[int, str]:
        return self.pid, "laptop"

    def alive(self, pid: int) -> bool:
        hook, self.on_alive = self.on_alive, None
        if hook:
            hook()
        return pid in self.live

    def claim(self, path: str) -> bool:
        if path in self.folders:
            return False
        self.folders.add(path)
        return True

    def read_text(self, path: str) -> Optional[str]:
        return self.files.get(path)

    def write_text(self, path: str, text: str) -> None:
        self.files[path] = text

    def remove_tree(self, path: str) -> None:
        self.folders -= {f for f in self.folders if f == path or f.startswith(path + "/")}
        for name in [n for n in self.files if n.startswith(path + "/")]:
            del self.files[name]


def as_host(host: MemoryHost) -> Host:
    return cast(Host, host)  # only the lock's side of Host is implemented


class TakeoverRaceTest(unittest.TestCase):
    def test_two_bumps_that_read_the_same_dead_holder_do_not_both_take_the_lock(self):
        folders, files = {LOCK}, {f"{LOCK}/holder": DEAD.render()}
        live = {4242, 5252}  # both bumps run; 777 is dead
        first = MemoryHost(4242, folders, files, live)
        second = MemoryHost(5252, folders, files, live)
        said: List[str] = []
        outcomes: Dict[str, Optional[str]] = {}
        # the second bump has read the dead holder and is about to judge it; the first bump runs its whole takeover in that gap
        second.on_alive = lambda: outcomes.setdefault("first", bump_lock.take(as_host(first), LOCKS, "service-b", "v1", "", 1000, said.append))
        outcomes["second"] = bump_lock.take(as_host(second), LOCKS, "service-b", "v1", "", 1001, said.append)
        self.assertIsNone(outcomes["first"], "the first bump took the dead holder's lock")
        self.assertIsNotNone(outcomes["second"], "the second bump removed the first one's fresh lock and took it too")
        self.assertEqual(bump_lock.parse_holder(files[f"{LOCK}/holder"]).pid, 4242)  # type: ignore[union-attr]

    def test_a_dead_holders_lock_is_still_taken_over_when_nobody_else_is(self):
        folders, files = {LOCK}, {f"{LOCK}/holder": DEAD.render()}
        host = MemoryHost(4242, folders, files, {4242})
        self.assertIsNone(bump_lock.take(as_host(host), LOCKS, "service-b", "v1", "", 1000, lambda _: None))
        self.assertEqual(bump_lock.parse_holder(files[f"{LOCK}/holder"]).pid, 4242)  # type: ignore[union-attr]
        self.assertNotIn(f"{LOCK}.takeover", folders, "the takeover guard is released")


if __name__ == "__main__":
    unittest.main()
