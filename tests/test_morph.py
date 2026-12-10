"""The shape of the hide / show movement: eased at both ends, a small bounce past the target, ending exactly on it."""

import unittest

from meeting_transcriber.bar.motion import BOUNCE, GLIDE, MOST, bounce, Departure, duration, glide_at, glide_duration, gone_pose, knots, pose_at, rest_pose, smooth, Arrival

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


class Leaving(unittest.TestCase):
    """Quitting: the bar closes up and goes off the screen; the tab just goes. Each draws back from the edge first."""

    def seen(self, standing, tab):
        way, out = Departure(tab), gone_pose(standing, (TAB["w"], TAB["h"]))
        poses = [way.pose(standing, out, way.total * i / 500) for i in range(501)]
        for pose, end in ((poses[0], standing), (poses[-1], out)):
            for key, value in end.items():
                self.assertAlmostEqual(pose[key], value, msg=key)
        self.assertLessEqual(out["gap"] + out["w"], 0)  # nothing left on the screen
        return way, poses

    def middle(self, pose):
        return pose["gap"] + pose["w"] / 2  # from the screen edge

    def test_the_bar_closes_up_into_the_tab_before_it_has_gone(self):
        way, poses = self.seen(BAR, False)
        closed = [p for i, p in enumerate(poses) if way.total * i / 500 >= way.steps["close"][1] and p["gap"] + p["w"] > 30]
        self.assertTrue(closed)
        for p in closed:
            self.assertEqual((round(p["w"], 6), round(p["h"], 6), p["tab"], p["buttons"], p["tail"]), (TAB["w"], TAB["h"], 1.0, 0.0, 0.0))
        self.assertAlmostEqual(max(self.middle(p) for p in poses) - self.middle(BAR), BOUNCE["leave"], delta=0.1)  # drawing back

    def test_narrowing_does_not_move_the_middle(self):
        way, poses = self.seen(BAR, False)
        for i, p in enumerate(poses):
            if way.total * i / 500 <= way.steps["leave"][0]:
                self.assertAlmostEqual(self.middle(p), self.middle(BAR))

    def test_the_tab_keeps_its_shape_and_stays_square_against_the_edge(self):
        _way, poses = self.seen(TAB, True)
        self.assertEqual({(p["w"], p["h"], p["tab"]) for p in poses}, {(42.0, 105.0, 1.0)})
        self.assertAlmostEqual(max(p["gap"] for p in poses) - TAB["gap"], BOUNCE["leave"], delta=0.1)
        self.assertTrue(all(p["tail"] > BOUNCE["leave"] for p in poses))  # drawing back never opens a gap at the edge

    def test_the_knots_cover_the_whole_movement(self):
        for tab in (False, True):
            way = Departure(tab)
            for what in ("across", "width", "down", "buttons", "tab", "corners"):
                moments = way.knots(*way.track(what))
                self.assertEqual((moments[0], moments[-1]), (0.0, way.total))
                self.assertEqual(moments, sorted(set(moments)))

class Entering(unittest.TestCase):
    """Opening the app: leaving the other way round."""

    def seen(self, standing, tab):
        way, away = Arrival(tab), gone_pose(standing, (TAB["w"], TAB["h"]))
        poses = [way.pose(away, standing, way.total * i / 500) for i in range(501)]
        for pose, end in ((poses[0], away), (poses[-1], standing)):
            for key, value in end.items():
                self.assertAlmostEqual(pose[key], value, msg=key)
        middle = lambda p: p["gap"] + p["w"] / 2  # noqa: E731
        self.assertAlmostEqual(max(middle(p) for p in poses) - middle(standing), BOUNCE["leave"], delta=0.1)  # runs past, settles
        return way, poses

    def test_the_tab_comes_on_and_then_opens_into_the_bar(self):
        way, poses = self.seen(BAR, False)
        coming = [p for i, p in enumerate(poses) if way.total * i / 500 <= way.steps["open"][0]]
        self.assertEqual({(p["w"], p["h"], p["tab"], p["buttons"]) for p in coming}, {(TAB["w"], TAB["h"], 1.0, 0.0)})
        self.assertAlmostEqual(max(p["h"] for p in poses) - BAR["h"], BOUNCE["open"], delta=0.1)

    def test_a_hidden_tab_comes_on_square_against_the_edge(self):
        _way, poses = self.seen(TAB, True)
        self.assertEqual({(p["w"], p["h"], p["tab"]) for p in poses}, {(42.0, 105.0, 1.0)})
        self.assertTrue(all(p["tail"] > BOUNCE["leave"] for p in poses))

    def test_the_knots_cover_the_whole_movement(self):
        for tab in (False, True):
            way = Arrival(tab)
            for what in ("across", "width", "down", "buttons", "tab", "corners"):
                moments = way.knots(*way.track(what))
                self.assertEqual((moments[0], moments[-1]), (0.0, way.total))
                self.assertEqual(moments, sorted(set(moments)))


if __name__ == "__main__":
    unittest.main()
