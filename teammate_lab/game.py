"""前哨补给 (Outpost Supply) —— 一个原创的最小双人合作测试环境。

两名角色（人类玩家 + AI 队友）在网格地图上采集三种资源并送回中央仓库，
仓库按"最早截止优先"自动结算滚动出现的订单。规则刻意简单，目的是把
注意力放在"队友智能体"的架构上，而不是游戏本身。

服务器权威、固定 10 Hz tick；同一份代码既供浏览器实时对局，也供无头评测。
"""
from __future__ import annotations

import random
from collections import Counter, deque
from dataclasses import dataclass, field

TICK_HZ = 10
EPISODE_TICKS = 180 * TICK_HZ

MAP = [
    "##################",
    "#TT...#.....#..CC#",
    "#T....#.....#...C#",
    "#.....#.....#....#",
    "#................#",
    "#.......DD.......#",
    "#.......DD.......#",
    "#................#",
    "#.....#.....#....#",
    "#S....#.....#...T#",
    "#SS...#.....#..TT#",
    "##################",
]
W, H = len(MAP[0]), len(MAP)

RESOURCES = ("wood", "stone", "crystal")
NODE_CHARS = {"T": "wood", "S": "stone", "C": "crystal"}
RES_CN = {"wood": "木头", "stone": "石头", "crystal": "水晶"}

CARRY_CAP = 2          # 背包容量
GATHER_TICKS = 8       # 采集一件耗时 0.8 s
MOVE_TICKS = 2         # 每 2 tick 走一格 = 5 格/秒
MAX_ORDERS = 3
ORDER_INTERVAL = 90    # 每 9 s 尝试生成一张订单
ORDER_TTL = 400        # 订单时限 40 s
REWARD_PER_ITEM = 10
EXPIRE_PENALTY = 5
DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))


class Grid:
    """静态地图 + 预计算的距离场（到每类资源/仓库的可交互站位）。"""

    def __init__(self) -> None:
        self.walkable = [[c == "." for c in row] for row in MAP]
        self.nodes: dict[str, list[tuple[int, int]]] = {r: [] for r in RESOURCES}
        self.depot: list[tuple[int, int]] = []
        for y, row in enumerate(MAP):
            for x, c in enumerate(row):
                if c in NODE_CHARS:
                    self.nodes[NODE_CHARS[c]].append((x, y))
                elif c == "D":
                    self.depot.append((x, y))
        targets = {**self.nodes, "depot": self.depot}
        # stand[key]: 与目标相邻、可站立的格子；dist[key][pos]: 到最近站位的步数
        self.stand = {k: self._adjacent(v) for k, v in targets.items()}
        self.dist = {k: self._bfs(self.stand[k]) for k in targets}

    def is_walkable(self, x: int, y: int) -> bool:
        return 0 <= x < W and 0 <= y < H and self.walkable[y][x]

    def _adjacent(self, tiles) -> set[tuple[int, int]]:
        out = set()
        for x, y in tiles:
            for dx, dy in DIRS:
                if self.is_walkable(x + dx, y + dy):
                    out.add((x + dx, y + dy))
        return out

    def _bfs(self, sources) -> dict[tuple[int, int], int]:
        dist = {s: 0 for s in sources}
        q = deque(sources)
        while q:
            x, y = q.popleft()
            for dx, dy in DIRS:
                n = (x + dx, y + dy)
                if n not in dist and self.is_walkable(*n):
                    dist[n] = dist[(x, y)] + 1
                    q.append(n)
        return dist

    def step_toward(self, pos, key: str):
        """沿距离场下降一步，走向某类目标的站位。已到位返回 None。"""
        d = self.dist[key]
        here = d.get(pos)
        if not here:
            return None
        for dx, dy in DIRS:
            if d.get((pos[0] + dx, pos[1] + dy), 10**9) < here:
                return (dx, dy)
        return None

    def path_step(self, pos, goal):
        """向任意格子走一步（目标不可达时走向最近的可达格）。"""
        if pos == goal:
            return None
        d = self._bfs([goal]) if self.is_walkable(*goal) else {}
        if pos not in d:
            return None
        for dx, dy in DIRS:
            if d.get((pos[0] + dx, pos[1] + dy), 10**9) < d[pos]:
                return (dx, dy)
        return None


GRID = Grid()


@dataclass
class Action:
    move: tuple[int, int] | None = None
    interact: bool = False


@dataclass
class Player:
    pid: str
    name: str
    x: int
    y: int
    inv: list[str] = field(default_factory=list)
    move_cd: int = 0
    gather: list | None = None  # [resource, ticks_left]

    @property
    def pos(self) -> tuple[int, int]:
        return (self.x, self.y)


@dataclass
class Order:
    oid: int
    need: dict[str, int]
    deadline: int
    created: int

    @property
    def reward(self) -> int:
        return REWARD_PER_ITEM * sum(self.need.values())


class Game:
    def __init__(self, seed: int = 0, order_interval: int = ORDER_INTERVAL,
                 order_ttl: int = ORDER_TTL, episode_ticks: int = EPISODE_TICKS) -> None:
        self.grid = GRID
        self.seed = seed
        self.rng = random.Random(seed)
        self.order_interval = order_interval
        self.order_ttl = order_ttl
        self.episode_ticks = episode_ticks
        self.tick = 0
        self.players = {
            "human": Player("human", "玩家", 7, 4),
            "mate": Player("mate", "队友", 10, 7),
        }
        self.stock = {r: 0 for r in RESOURCES}
        self.orders: list[Order] = []
        self._next_oid = 1
        self._next_order_tick = 0
        self.score = 0
        self.delivered = 0
        self.expired = 0
        self.gathered = {pid: {r: 0 for r in RESOURCES} for pid in self.players}
        self.deposited = {pid: {r: 0 for r in RESOURCES} for pid in self.players}
        self._spawn_order()  # 开局就有一张订单，队友第一步不至于无事可做
        self._next_order_tick = order_interval

    @property
    def done(self) -> bool:
        return self.tick >= self.episode_ticks

    def standing_at(self, p: Player) -> str | None:
        """玩家当前站位可交互的目标：'depot' / 资源名 / None。"""
        for key, tiles in self.grid.stand.items():
            if p.pos in tiles:
                return key
        return None

    def _spawn_order(self) -> None:
        n = self.rng.choice((2, 3, 3, 4))
        need = Counter(self.rng.choice(RESOURCES) for _ in range(n))
        self.orders.append(Order(self._next_oid, dict(need), self.tick + self.order_ttl, self.tick))
        self._next_oid += 1

    def step(self, actions: dict[str, Action]) -> list[dict]:
        events: list[dict] = []
        if self.done:
            return events

        if self.tick >= self._next_order_tick and len(self.orders) < MAX_ORDERS:
            self._spawn_order()
            self._next_order_tick = self.tick + self.order_interval
            events.append({"type": "order_new", "oid": self.orders[-1].oid})

        for pid, p in self.players.items():
            a = actions.get(pid) or Action()
            if p.move_cd > 0:
                p.move_cd -= 1
            if a.move and a.move != (0, 0):
                p.gather = None  # 移动会打断采集
                nx, ny = p.x + a.move[0], p.y + a.move[1]
                if p.move_cd == 0 and a.move in DIRS and self.grid.is_walkable(nx, ny):
                    p.x, p.y = nx, ny
                    p.move_cd = MOVE_TICKS
                continue
            if a.interact and p.gather is None:
                at = self.standing_at(p)
                if at == "depot" and p.inv:
                    for r in p.inv:
                        self.stock[r] += 1
                        self.deposited[pid][r] += 1
                    events.append({"type": "deposit", "pid": pid, "items": list(p.inv)})
                    p.inv.clear()
                elif at in RESOURCES and len(p.inv) < CARRY_CAP:
                    p.gather = [at, GATHER_TICKS]
            if p.gather is not None:
                p.gather[1] -= 1
                if p.gather[1] <= 0:
                    r = p.gather[0]
                    p.inv.append(r)
                    self.gathered[pid][r] += 1
                    p.gather = None
                    events.append({"type": "gathered", "pid": pid, "resource": r})

        for o in sorted(self.orders, key=lambda o: o.deadline):
            if all(self.stock[r] >= n for r, n in o.need.items()):
                for r, n in o.need.items():
                    self.stock[r] -= n
                self.orders.remove(o)
                self.score += o.reward
                self.delivered += 1
                events.append({"type": "order_done", "oid": o.oid, "reward": o.reward})

        for o in [o for o in self.orders if o.deadline <= self.tick]:
            self.orders.remove(o)
            self.score -= EXPIRE_PENALTY
            self.expired += 1
            events.append({"type": "order_expired", "oid": o.oid})

        self.tick += 1
        return events

    def static_dict(self) -> dict:
        return {"map": MAP, "w": W, "h": H, "tick_hz": TICK_HZ, "carry_cap": CARRY_CAP,
                "gather_ticks": GATHER_TICKS, "episode_ticks": self.episode_ticks}

    def to_dict(self) -> dict:
        return {
            "tick": self.tick,
            "done": self.done,
            "score": self.score,
            "delivered": self.delivered,
            "expired": self.expired,
            "stock": dict(self.stock),
            "orders": [
                {"oid": o.oid, "need": o.need, "left": o.deadline - self.tick, "ttl": self.order_ttl}
                for o in sorted(self.orders, key=lambda o: o.deadline)
            ],
            "players": [
                {"pid": p.pid, "x": p.x, "y": p.y, "inv": list(p.inv),
                 "gather": p.gather[0] if p.gather else None,
                 "progress": 1 - p.gather[1] / GATHER_TICKS if p.gather else 0}
                for p in self.players.values()
            ],
        }
