"""Verify the demo's event sequence using the same engine and planner as the game."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.run_eval import ROLE_TEXT
from teammate_lab.game import Action, Game
from teammate_lab.agent import Teammate
from teammate_lab.planner import RulePlanner, build_context, normalize_plan


def main():
    game = Game(seed=1, order_interval=90, order_ttl=400)
    noise = random.Random(7920)
    player = Teammate(game, pid="human", partner="mate", partner_aware=False, prestock=False)
    teammate = Teammate(game)
    plan = normalize_plan(RulePlanner().plan(ROLE_TEXT, build_context(game, teammate)))
    if not plan.ok or plan.role != frozenset({"stone", "crystal"}):
        raise RuntimeError("Role assignment changed")
    teammate.apply_plan(plan)
    player.role = frozenset({"wood"})
    deliveries = []
    for step in range(1, 261):
        action = player.tick() if noise.random() > 0.10 else Action()
        events = game.step({"human": action, "mate": teammate.tick()})
        deliveries.extend((step, e["reward"]) for e in events if e["type"] == "order_done")
    if deliveries != [(90, 30), (145, 20), (231, 40)] or game.score != 90:
        raise RuntimeError(f"Replay mismatch: {deliveries}, score={game.score}")
    print("Verified 260 ticks, three deliveries and 90 points.")


if __name__ == "__main__":
    main()
