import unittest

from meeting_transcriber.recording import selection as S  # (the geometry; screenshot.py draws it)

SCREEN = (840.0, 540.0)


class Geometry(unittest.TestCase):
    def test_buttons_sit_inside_the_frame_at_the_bottom_right(self):
        cancel, add, where = S.button_rects((100, 80, 420, 260), SCREEN)
        self.assertEqual(where, "inside")
        self.assertLess(cancel[0], add[0])  # cancel (✕) left of add (✓)
        self.assertEqual(add[0] + add[2], 100 + 420 - S.INSET)  # 8 points from the right edge
        self.assertEqual(add[1] + add[3], 80 + 260 - S.INSET)  # and from the bottom

    def test_small_area_puts_them_outside_and_they_stay_on_screen(self):
        _c, _a, where = S.button_rects((100, 80, 70, 40), SCREEN)
        self.assertEqual(where, "below")
        _c, add, where = S.button_rects((700, 480, 70, 40), SCREEN)  # no room below
        self.assertEqual(where, "above")
        c, add, _w = S.button_rects((0, 0, 840, 540), SCREEN)  # the whole screen
        for r in (c, add):
            self.assertTrue(0 <= r[0] and r[0] + r[2] <= SCREEN[0] and 0 <= r[1] and r[1] + r[3] <= SCREEN[1])

    def test_what_the_pointer_is_on(self):
        sel = (100.0, 80.0, 420.0, 260.0)
        self.assertIsNone(S.hit(None, (5, 5), SCREEN, ready=True))  # nothing chosen yet
        self.assertEqual(S.hit(sel, (100, 80), SCREEN, ready=True), "nw")  # a corner, with some reach around it
        self.assertEqual(S.hit(sel, (100 + 420 + 15, 80 + 260 + 15), SCREEN, ready=False), "se")
        self.assertEqual(S.hit(sel, (300, 80 + 5), SCREEN, ready=True), "n")  # near the top edge line, inside or out
        self.assertEqual(S.hit(sel, (300, 80 - 10), SCREEN, ready=True), "n")
        self.assertEqual(S.hit(sel, (300, 200), SCREEN, ready=True), "inside")
        self.assertIsNone(S.hit(sel, (20, 20), SCREEN, ready=True))
        cancel, add, _ = S.button_rects(sel, SCREEN)
        middle = lambda r: (r[0] + r[2] / 2, r[1] + r[3] / 2)  # noqa: E731
        self.assertEqual(S.hit(sel, middle(cancel), SCREEN, ready=True), "cancel")
        self.assertEqual(S.hit(sel, middle(add), SCREEN, ready=True), "add")
        self.assertEqual(S.hit(sel, middle(add), SCREEN, ready=False), "inside")  # no buttons while it is being chosen

    def test_a_small_area_keeps_some_inside_to_move_it_by(self):
        sel = (100.0, 100.0, 60.0, 60.0)  # (smaller than twice the corners' reach, it is all corners)
        self.assertEqual(S.hit(sel, (130, 130), SCREEN, ready=False), "inside")  # the edge bands shrink to leave a middle
        self.assertEqual(S.hit(sel, (130, 112), SCREEN, ready=False), "n")
        self.assertEqual(S.handle_point(sel, "s"), (130.0, 160.0))

    def test_normalized_corners_and_clamping(self):
        self.assertEqual(S.normalized(300, 200, 100, 50, SCREEN), (100, 50, 200, 150))  # dragged up and to the left
        self.assertEqual(S.normalized(-20, -5, 900, 600, SCREEN), (0, 0, 840, 540))  # kept on the screen

    def test_points_to_pixels_on_a_retina_screen(self):
        self.assertEqual(S.to_pixels((100, 80, 420, 260), SCREEN, (1680, 1080)), (200, 160, 840, 520))
        self.assertEqual(S.to_pixels((0, 0, 840, 540), SCREEN, (1680, 1080)), (0, 0, 1680, 1080))
        x, y, w, h = S.to_pixels((839.6, 539.6, 0.2, 0.2), SCREEN, (1680, 1080))  # never empty, never past the picture
        self.assertTrue(w >= 1 and h >= 1 and x + w <= 1680 and y + h <= 1080)


class Snapping(unittest.TestCase):
    def test_the_front_window_under_the_pointer_wins(self):
        from meeting_transcriber.recording import snap

        wins = [(1, (200, 100, 300, 200)), (2, (0, 0, 800, 600))]
        self.assertEqual(snap.window_at(wins, (250, 150)), wins[0])
        self.assertEqual(snap.window_at(wins, (50, 50)), wins[1])
        self.assertIsNone(snap.window_at(wins, (900, 50)))

    def test_boxes_run_from_the_smallest_part_to_the_window(self):
        from meeting_transcriber.recording import snap

        win = (100, 100, 800, 600)
        parts = [(300, 300, 50, 20), (280, 250, 200, 150), (50, 50, 2000, 2000)]  # the last is bigger than the window
        boxes = snap.boxes_from(win, parts, (310, 310))
        self.assertEqual(boxes, [(300, 300, 50, 20), (280, 250, 200, 150), win])
        self.assertEqual(snap.boxes_from(win, [(300, 300, 3, 3)], (301, 301)), [win])  # too small to snap to
        self.assertEqual(snap.boxes_from(win, parts, (50, 50)), [])  # the pointer is outside the window


if __name__ == "__main__":
    unittest.main()
