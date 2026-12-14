"""快脑：技能执行器。

每个 tick 把"技能步"（gather / deliver / goto / follow / stay）翻译成一个原子动作。
纯本地、无模型调用、微秒级 —— 这是队友能跟上 10 Hz 游戏循环的原因。
慢脑（规划器）只负责决定"执行哪些技能步"，从不直接输出按键。
"""
from __future__ import annotations

from dataclasses import dataclass

from .game import CARRY_CAP, Action, Game

SKILLS = ("gather", "deliver", "goto")  # 规划器可以写进 steps 的技能白名单


@dataclass
class Step:
    skill: str
    resource: str | None = None
    count: int = 1
    x: int | None = None
    y: int | None = None
    why: str = ""
    _base: int | None = None  # gather: 开始时已采集的累计数

    def label(self) -> str:
        from .game import RES_CN
        if self.skill == "gather":
            return f"采集{RES_CN[self.resource]}×{self.count}"
        if self.skill == "deliver":
            return "送回仓库"
        if self.skill == "goto":
            return f"前往({self.x},{self.y})"
        return self.skill


class FastController:
    def __init__(self, game: Game, pid: str, partner: str) -> None:
        self.game = game
        self.pid = pid
        self.partner = partner

    @property
    def me(self):
        return self.game.players[self.pid]

    def act(self, step: Step) -> tuple[Action, bool]:
        """返回 (本 tick 的动作, 该技能步是否已完成)。"""
        return getattr(self, "_" + step.skill)(step)

    def _deliver_action(self) -> Action:
        g, p = self.game, self.me
        if g.standing_at(p) == "depot":
            return Action(interact=True)
        return Action(move=g.grid.step_toward(p.pos, "depot"))

    def _gather(self, st: Step) -> tuple[Action, bool]:
        g, p = self.game, self.me
        got = g.gathered[self.pid][st.resource]
        if st._base is None:
            st._base = got
        if got - st._base >= st.count:
            return Action(), True
        if p.gather is not None:
            return Action(), False            # 采集读条中，保持不动
        if len(p.inv) >= CARRY_CAP:
            return self._deliver_action(), False  # 背包满了先送一趟
        if g.standing_at(p) == st.resource:
            return Action(interact=True), False
        return Action(move=g.grid.step_toward(p.pos, st.resource)), False

    def _deliver(self, st: Step) -> tuple[Action, bool]:
        if not self.me.inv:
            return Action(), True
        return self._deliver_action(), False

    def _goto(self, st: Step) -> tuple[Action, bool]:
        mv = self.game.grid.path_step(self.me.pos, (st.x, st.y))
        return Action(move=mv), mv is None

    def follow(self) -> Action:
        p, o = self.me, self.game.players[self.partner]
        if abs(p.x - o.x) + abs(p.y - o.y) <= 2:
            return Action()
        return Action(move=self.game.grid.path_step(p.pos, o.pos))
