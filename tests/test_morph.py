"""The shape of the hide / show movement: eased at both ends, a small bounce past the target, ending exactly on it."""

import unittest

from meeting_transcriber.bar.morph import BOUNCE, GLIDE, MOST, bounce, duration, glide_at, glide_duration, knots, pose_at, rest_pose, smooth

BAR = rest_pose(False, 24.0, 500.0, 64.0, 588.0)
TAB = rest_pose(True, 0.0, 500.0, 42.0, 105.0)


def movement(a, b, hiding, step=0.002):
    return [pose_at(a, b, hiding, i * step) for i in range(int(duration(hiding) / step) + 2)]


class Curve(unittest.TestCase):
    def test_it_eases_out_of_rest_runs_past_and_settles(self):
        seen = [bounce(i / 1000, 0.1) for i in range(1001)]
        self.assertEqual(seen[0], 0.0)
        self.assertAlmostEqual(seen[-1], 1.0)
        self.assertAlmostEqual(max(seen), 1.1, places=3)
        self.assertLess(seen[1], 0.0001)  # no jolt at the start
        self.assertLess(abs(seen[-1] - seen[-2]), 0.0001)  # nor at the end
        self.assertLess(max(abs(q - p) for p, q in zip(seen, seen[1:])), 0.004)  # and no jump anywhere

    def test_smooth_stays_between_its_ends(self):
        self.assertEqual((smooth(-1), smooth(0), smooth(1), smooth(2)), (0.0, 0.0, 1.0, 1.0))


class Movement(unittest.TestCase):
    def test_it_starts_and_ends_exactly_on_the_two_layouts(self):
        for a, b, hiding in ((BAR, TAB, True), (TAB, BAR, False)):
            for pose, end in ((pose_at(a, b, hiding, 0.0), a), (pose_at(a, b, hiding, duration(hiding)), b)):
                for key, value in end.items():
                    self.assertAlmostEqual(pose[key], value, msg=key)

    def test_hiding_closes_up_first_and_bounces_by_a_few_points(self):
        seen = movement(BAR, TAB, True)
        closed_while_still_in_place = [p for p in seen if p["h"] < 300 and p["gap"] > 23]
        self.assertTrue(closed_while_still_in_place)
        self.assertAlmostEqual(min(p["h"] for p in seen), TAB["h"] - BOUNCE["close"], delta=0.1)
        reach = [p["gap"] + p["w"] for p in seen]  # how far the side you see is from the screen edge
        self.assertAlmostEqual(min(reach), 42 - BOUNCE["swipe"], delta=0.1)

    def test_showing_swipes_out_first_and_bounces_open(self):
        seen = movement(TAB, BAR, False)
        self.assertTrue([p for p in seen if p["gap"] > 20 and p["h"] < 120])
        self.assertAlmostEqual(max(p["h"] for p in seen), BAR["h"] + BOUNCE["open"], delta=0.1)
        self.assertAlmostEqual(max(p["gap"] + p["w"] for p in seen), 88 + BOUNCE["swipe"], delta=0.1)

    def test_turning_around_with_hardly_any_way_to_go_does_not_fling_it(self):
        nearly = pose_at(BAR, TAB, True, 0.02)
        past = max(p["h"] for p in movement(nearly, BAR, False)) - BAR["h"]
        self.assertLessEqual(past, MOST * (BAR["h"] - nearly["h"]) + 0.01)  # not the full bounce of a long way

    def test_the_knots_cover_the_whole_movement(self):
        for hiding, step in ((True, "close"), (True, "swipe"), (False, "open"), (False, "swipe")):
            moments = knots(hiding, step, True)
            self.assertEqual((moments[0], moments[-1]), (0.0, duration(hiding)))
            self.assertEqual(moments, sorted(set(moments)))


class Gliding(unittest.TestCase):
    """Letting go of a drag: a straight line from the pointer to the edge, on the same curve."""

    def test_it_goes_from_where_you_let_go_to_the_edge_and_bounces_by_a_few_points(self):
        released = {**rest_pose(True, 300.0, 700.0, 42.0, 105.0), "tail": 0.0}
        docked = rest_pose(True, 0.0, 300.0, 42.0, 105.0)
        total = glide_duration(500.0)  # (300 across, 400 down)
        seen = [glide_at(released, docked, total * i / 500) for i in range(501)]
        for pose, end in ((seen[0], released), (seen[-1], docked)):
            for key, value in end.items():
                self.assertAlmostEqual(pose[key], value, msg=key)
        past = max(((released["gap"] - p["gap"]) ** 2 + (released["y"] - p["y"]) ** 2) ** 0.5 for p in seen) - 500.0
        self.assertAlmostEqual(past, BOUNCE["glide"], delta=0.05)
        for p in seen:  # a straight line
            self.assertAlmostEqual((p["gap"] - 300.0) * -400.0, (p["y"] - 700.0) * -300.0, places=6)
        self.assertEqual({(p["w"], p["h"]) for p in seen}, {(42.0, 105.0)})

    def test_longer_ways_take_a_little_longer_within_limits(self):
        self.assertEqual((glide_duration(0), glide_duration(5000)), GLIDE)
        self.assertLess(glide_duration(100), glide_duration(400))


if __name__ == "__main__":
    unittest.main()
