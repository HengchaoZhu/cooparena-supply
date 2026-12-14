"""python -m unittest discover -s tests -v"""
import unittest

from teammate_lab.agent import Teammate
from teammate_lab.game import CARRY_CAP, GRID, RESOURCES, Action, Game
from teammate_lab.planner import (HybridPlanner, LLMPlanner, RulePlanner, build_context,
                                  normalize_plan)
from teammate_lab.skills import FastController, Step


def rule(text, game=None):
    game = game or Game(seed=0)
    return normalize_plan(RulePlanner().plan(text, build_context(game, Teammate(game))))


class MapTests(unittest.TestCase):
    def test_every_target_reachable_and_stand_sets_disjoint(self):
        keys = list(GRID.stand)
        for k in keys:
            self.assertTrue(GRID.stand[k], k)
            self.assertIn((7, 4), GRID.dist[k])   # 玩家出生点能走到
            self.assertIn((10, 7), GRID.dist[k])  # 队友出生点能走到
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                self.assertFalse(GRID.stand[a] & GRID.stand[b], (a, b))


class GameTests(unittest.TestCase):
    def test_gather_deliver_fulfils_order(self):
        g = Game(seed=3)
        g.step({})
        order = g.orders[0]
        ctrl = FastController(g, "mate", "human")
        for r, n in order.need.items():
            for step in (Step("gather", resource=r, count=n), Step("deliver")):
                for _ in range(600):
                    act, done = ctrl.act(step)
                    if done:
                        break
                    g.step({"mate": act})
                self.assertTrue(done, step)
        self.assertEqual(g.delivered, 1)
        self.assertEqual(g.score, order.reward)
        self.assertLessEqual(len(g.players["mate"].inv), CARRY_CAP)

    def test_move_interrupts_gather_and_walls_block(self):
        g = Game(seed=0)
        p = g.players["human"]
        p.x, p.y = 1, 3  # 木头 (1,2) 正下方
        g.step({"human": Action(interact=True)})
        self.assertIsNotNone(p.gather)
        g.step({"human": Action(move=(1, 0))})
        self.assertIsNone(p.gather)
        p.x, p.y, p.move_cd = 1, 1 + 2, 0
        g.step({"human": Action(move=(-1, 0))})  # 撞墙
        self.assertEqual(p.pos, (1, 3))

    def test_order_expires_with_penalty(self):
        g = Game(seed=0, order_ttl=5, order_interval=1000)
        for _ in range(10):
            g.step({})
        self.assertEqual((g.expired, g.score), (1, -5))


class PlannerTests(unittest.TestCase):
    def test_rule_gather_with_counts(self):
        p = rule("帮我采两块石头和3个水晶")
        self.assertTrue(p.ok)
        self.assertEqual([(s.skill, s.resource, s.count) for s in p.steps],
                         [("gather", "stone", 2), ("gather", "crystal", 3), ("deliver", None, 1)])

    def test_rule_role_split(self):
        for text in ("你负责石头和水晶，我来采木头", "你负责石头和水晶我采木头",
                     "you take stone and crystal, I'll do wood", "分工：我来采木头"):
            p = rule(text)
            self.assertEqual((p.mode, p.role), ("auto", frozenset({"stone", "crystal"})), text)

    def test_rule_modes(self):
        self.assertEqual(rule("跟着我").mode, "follow")
        self.assertEqual(rule("原地等一下").mode, "stay")
        p = rule("自由发挥")
        self.assertEqual((p.mode, p.role_set, p.role), ("auto", True, None))
        self.assertFalse(rule("今天天气怎么样").ok)

    def test_rule_refuses_negation_instead_of_doing_the_opposite(self):
        for text in ("你别再拿木头，去搞点紫色的那个", "不要采石头了", "don't get more wood",
                     "除了水晶都行"):
            self.assertFalse(rule(text).ok, text)

    def test_normalize_rejects_untrusted_output(self):
        self.assertFalse(normalize_plan("rm -rf /").ok)
        self.assertFalse(normalize_plan({"mode": "shell", "steps": []}).ok)
        p = normalize_plan({"mode": "queue", "say": "x" * 500, "steps": [
            {"skill": "exec", "cmd": "calc"},                    # 不在白名单
            {"skill": "gather", "resource": "gold", "count": 2},  # 非法资源
            {"skill": "goto", "x": 0, "y": 0},                    # 墙里
            {"skill": "goto", "x": 999, "y": 3},                  # 越界
            {"skill": "gather", "resource": "wood", "count": 999},
        ]})
        self.assertTrue(p.ok)
        self.assertEqual([(s.skill, s.resource, s.count) for s in p.steps], [("gather", "wood", 6)])
        self.assertLessEqual(len(p.say), 120)
        self.assertFalse(normalize_plan({"mode": "queue", "steps": [{"skill": "exec"}]}).ok)

    def test_hybrid_routes_and_survives_llm_failure(self):
        class Broken(LLMPlanner):
            name = "broken"
            def _complete(self, prompt):
                raise TimeoutError
        h = HybridPlanner(Broken())
        ctx = build_context(Game(seed=0), Teammate(Game(seed=0)))
        self.assertEqual(h.plan("跟着我", ctx)["_route"], "rule")
        raw = h.plan("今天天气怎么样", ctx)
        self.assertEqual(raw["_route"], "broken")
        self.assertFalse(normalize_plan(raw).ok)


class TeammateTests(unittest.TestCase):
    def test_queue_then_back_to_auto(self):
        g = Game(seed=1)
        mate = Teammate(g)
        mate.apply_plan(rule("采两块石头", g))
        self.assertEqual(mate.mode, "queue")
        for _ in range(400):
            g.step({"mate": mate.tick()})
            if mate.mode == "auto":
                break
        self.assertEqual(mate.mode, "auto")
        self.assertEqual(g.deposited["mate"]["stone"], 2)

    def test_role_restricts_auto_gathering(self):
        g = Game(seed=2)
        mate = Teammate(g)
        mate.apply_plan(rule("你负责水晶", g))
        for _ in range(900):
            g.step({"mate": mate.tick()})
        got = g.gathered["mate"]
        self.assertGreater(got["crystal"], 0)
        self.assertEqual(got["wood"] + got["stone"], 0)

    def test_partner_aware_skips_what_player_carries(self):
        g = Game(seed=0, order_interval=10**6)
        g.step({})
        g.orders[0].need = {"wood": 2}
        g.players["human"].inv = ["wood", "wood"]
        aware, naive = Teammate(g, prestock=False), Teammate(g, partner_aware=False, prestock=False)
        self.assertEqual(aware._wanted(), [])
        self.assertEqual([r for r, _ in naive._wanted()], ["wood", "wood"])

    def test_resources_constant(self):
        self.assertEqual(set(GRID.nodes), set(RESOURCES))


if __name__ == "__main__":
    unittest.main()
