"""队友智能体：把慢脑的计划和快脑的技能执行粘在一起。

- mode = auto   自主补给：读订单缺口 → 推断玩家在干什么 → 补位（不重复劳动）
- mode = queue  执行玩家指令给出的技能步队列，做完自动回到 auto
- mode = follow / stay
- role          玩家分配的资源分工（只在 auto 下生效）

所有决策每 tick 都能在微秒级完成；语言理解（慢脑）在别处异步进行，
结果通过 apply_plan() 注入，不会卡住游戏循环。
"""
from __future__ import annotations

from collections import Counter, deque

from .game import CARRY_CAP, RES_CN, RESOURCES, Action, Game
from .skills import FastController, Step

PRESTOCK_LEVEL = 2  # 没有缺口时，把每种库存预存到这个水位


class Teammate:
    def __init__(self, game: Game, pid: str = "mate", partner: str = "human",
                 partner_aware: bool = True, prestock: bool = True) -> None:
        self.game = game
        self.pid = pid
        self.partner_id = partner
        self.ctrl = FastController(game, pid, partner)
        self.partner_aware = partner_aware
        self.prestock = prestock
        self.mode = "auto"
        self.role: frozenset[str] | None = None
        self.queue: deque[Step] = deque()
        self.current: Step | None = None
        self.intent = "待命"
        self.outbox: list[str] = []
        self.idle_ticks = 0
        self._hist: deque[tuple[int, int]] = deque(maxlen=12)
        self._last_say_tick = -10**6
        self._last_goal: str | None = None

    @property
    def me(self):
        return self.game.players[self.pid]

    @property
    def partner(self):
        return self.game.players[self.partner_id]

    # ---- 慢脑 → 队友 -------------------------------------------------
    def apply_plan(self, plan) -> None:
        if not plan.ok:
            return
        if plan.role_set:
            self.role = plan.role
        self.mode = plan.mode
        self.queue = deque(plan.steps) if plan.mode == "queue" else deque()
        self.current = None
        self._last_goal = None

    def drain(self) -> list[str]:
        out, self.outbox = self.outbox, []
        return out

    def status(self) -> dict:
        return {"mode": self.mode, "role": sorted(self.role) if self.role else None,
                "intent": self.intent, "queue": [s.label() for s in self.queue],
                "partner_aware": self.partner_aware}

    # ---- 每 tick ------------------------------------------------------
    def tick(self) -> Action:
        self._hist.append(self.partner.pos)
        if self.mode == "stay":
            self.intent = "原地待命"
            return Action()
        if self.mode == "follow":
            self.intent = "跟随玩家"
            return self.ctrl.follow()
        if self.mode == "queue":
            while self.queue:
                act, done = self.ctrl.act(self.queue[0])
                if not done:
                    self.intent = "按指令：" + self.queue[0].label()
                    return act
                self.queue.popleft()
            self.mode = "auto"
            self.current = None
            self._say("指令完成，我继续自主补给。")
        return self._auto()

    def _auto(self) -> Action:
        g, me = self.game, self.me
        cur = self.current
        # 走向资源点的途中周期性复核：目标若已不再需要（比如玩家抢先了）就改主意
        if cur and cur.skill == "gather" and me.gather is None and g.tick % 5 == 0:
            if all(r != cur.resource for r, _ in self._wanted()):
                self.current = None
        for _ in range(2):
            if self.current is None:
                self.current = self._choose()
                if self.current is None:
                    self.intent = "暂无缺口，待命"
                    self.idle_ticks += 1
                    return Action()
                self._announce(self.current)
            act, done = self.ctrl.act(self.current)
            if not done:
                why = f"（{self.current.why}）" if self.current.why else ""
                self.intent = self.current.label() + why
                return act
            self.current = None
        return Action()

    # ---- 自主策略 -----------------------------------------------------
    def _partner_heading(self) -> str | None:
        """意图推断：玩家最近 1.2 s 明显在靠近哪类资源点。"""
        pt = self.partner
        if len(pt.inv) >= CARRY_CAP or len(self._hist) < self._hist.maxlen:
            return None
        old, new = self._hist[0], self._hist[-1]
        best, gain = None, 2
        for r in RESOURCES:
            d = self.game.grid.dist[r]
            delta = d.get(old, 0) - d.get(new, 0)
            if delta > gain:
                best, gain = r, delta
        return best

    def _unmet(self) -> list[tuple[str, str]]:
        """按截止时间排序的缺口列表 [(资源, 原因)]，已扣除库存、自己和（可选）玩家手上的货。"""
        g = self.game
        have = Counter(g.stock)
        have.update(self.me.inv)
        if self.partner_aware:
            pt = self.partner
            have.update(pt.inv)
            if pt.gather:
                have[pt.gather[0]] += 1
            else:
                heading = self._partner_heading()
                if heading:
                    have[heading] += 1
        out = []
        for o in sorted(g.orders, key=lambda o: o.deadline):
            for r in RESOURCES:
                n = o.need.get(r, 0)
                take = min(have[r], n)
                have[r] -= take
                out.extend([(r, f"订单#{o.oid}")] * (n - take))
        return out

    def _wanted(self) -> list[tuple[str, str]]:
        allowed = self.role or RESOURCES
        out = [u for u in self._unmet() if u[0] in allowed]
        if not out and self.prestock and not self.me.inv:
            # Resolve equal stock in map order, independent of Python's hash seed.
            low = min(allowed, key=lambda r: (self.game.stock[r], RESOURCES.index(r)))
            if self.game.stock[low] < PRESTOCK_LEVEL:
                out = [(low, "预存")]
        return out

    def _completes_order(self) -> bool:
        """把手上的货交掉，是否能立刻结掉一张库存本来不够的订单。"""
        g = self.game
        mine = Counter(self.me.inv)
        for o in g.orders:
            lacking = {r: n - g.stock[r] for r, n in o.need.items() if n > g.stock[r]}
            if lacking and all(mine[r] >= n for r, n in lacking.items()):
                return True
        return False

    def _choose(self) -> Step | None:
        me = self.me
        if len(me.inv) >= CARRY_CAP or (me.inv and self._completes_order()):
            return Step("deliver")
        wanted = self._wanted()
        if wanted and wanted[0][1] != "预存":
            return Step("gather", resource=wanted[0][0], count=1, why=wanted[0][1])
        if me.inv:
            return Step("deliver")
        if wanted:
            return Step("gather", resource=wanted[0][0], count=1, why=wanted[0][1])
        return None

    # ---- 可读性：把意图说出来 ------------------------------------------
    def _say(self, text: str) -> None:
        self.outbox.append(text)
        self._last_say_tick = self.game.tick

    def _announce(self, step: Step) -> None:
        if step.skill != "gather" or step.resource == self._last_goal:
            return
        self._last_goal = step.resource
        if self.game.tick - self._last_say_tick >= 40:
            self._say(f"我去采{RES_CN[step.resource]}（{step.why}）。")
