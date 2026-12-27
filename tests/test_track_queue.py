import unittest

from raccoon.player.track_queue import Track, TrackQueue


def make_queue(titles: str, index: int = 0) -> TrackQueue:
    queue = TrackQueue()
    for title in titles:
        queue.add(Track(title, f"https://example.com/{title}"))
    queue.index = index
    return queue


def titles(queue: TrackQueue) -> str:
    return "".join(track.title for track in queue.tracks)


class TrackQueueTest(unittest.TestCase):
    def test_advance_moves_to_next_and_ends_after_last(self):
        queue = make_queue("AB")
        queue.advance()
        self.assertEqual(queue.current.title, "B")
        queue.advance()
        self.assertIsNone(queue.current)

    def test_repeat_stays_on_advance_but_not_on_skip(self):
        queue = make_queue("AB")
        queue.repeat = True
        queue.advance()
        self.assertEqual(queue.current.title, "A")
        queue.skip()
        self.assertEqual(queue.current.title, "B")

    def test_previous_stops_at_first(self):
        queue = make_queue("AB", index=1)
        self.assertTrue(queue.previous())
        self.assertEqual(queue.current.title, "A")
        self.assertFalse(queue.previous())

    def test_shuffle_only_touches_upcoming(self):
        queue = make_queue("ABCDEFGHIJ", index=2)
        orders = set()
        for _ in range(20):
            queue.shuffle()
            self.assertEqual(titles(queue)[:3], "ABC")
            self.assertEqual(sorted(titles(queue)[3:]), list("DEFGHIJ"))
            orders.add(titles(queue))
        self.assertGreater(len(orders), 1)

    def test_remove_keeps_or_replaces_current(self):
        for position, expected in [(0, "B"), (1, "C"), (2, "B")]:
            with self.subTest(position=position):
                queue = make_queue("ABC", index=1)
                queue.remove(position)
                self.assertEqual(queue.current.title, expected)

    def test_remove_current_last_ends_queue(self):
        queue = make_queue("AB", index=1)
        queue.remove(1)
        self.assertIsNone(queue.current)

    def test_move_never_changes_current_track(self):
        for source in range(5):
            for target in range(5):
                with self.subTest(source=source, target=target):
                    queue = make_queue("ABCDE", index=2)
                    moved = queue.move(source, target)
                    self.assertEqual(queue.current.title, "C")
                    self.assertIs(queue.tracks[target], moved)
