"""本地对局服务器：python -m teammate_lab.server [--planner rule] [--port 8501]

一个进程里跑三件事，互不阻塞：
  1. 10 Hz 权威游戏循环（快脑在这里每 tick 出动作）
  2. WebSocket：收玩家输入 / 推状态
  3. 慢脑：玩家每说一句话，起一个后台任务去规划，结果回来再注入队友
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

from aiohttp import WSMsgType, web

from .agent import Teammate
from .game import DIRS, TICK_HZ, Action, Game
from .planner import build_context, make_planner, normalize_plan

WEB = Path(__file__).resolve().parent.parent / "web"


class Room:
    def __init__(self, planner, seed: int) -> None:
        self.planner = planner
        self.seed = seed
        self.clients: set[web.WebSocketResponse] = set()
        self.partner_aware = True
        self.latencies: list[float] = []
        self.reset()

    def reset(self) -> None:
        self.latencies.clear()
        self.game = Game(seed=self.seed)
        self.mate = Teammate(self.game, partner_aware=self.partner_aware)
        self.move: tuple[int, int] = (0, 0)   # 当前按住的方向
        self.tap: tuple[int, int] = (0, 0)    # 锁存的一次短按
        self.interact = False
        self.seed += 1

    async def send(self, msg: dict) -> None:
        data = json.dumps(msg, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_str(data)
            except ConnectionError:
                self.clients.discard(ws)

    def telemetry(self) -> dict:
        ms = self.latencies
        return {"planner": self.planner.name, "plans": len(ms),
                "last_ms": ms[-1] if ms else None,
                "avg_ms": round(sum(ms) / len(ms)) if ms else None}

    async def say(self, text: str) -> None:
        """慢脑路径：异步规划，不占游戏循环。"""
        text = text.strip()[:200]
        if not text:
            return
        await self.send({"type": "chat", "who": "human", "text": text})
        game, mate = self.game, self.mate
        ctx = build_context(game, mate)
        t0 = time.perf_counter()
        if self.planner.slow:
            # 延迟遮掩：慢脑思考时先口头应答，快脑继续干手上的活
            await self.send({"type": "chat", "who": "mate", "text": "收到，我想一下…", "pending": True})
        raw = await asyncio.to_thread(self.planner.plan, text, ctx)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        plan = normalize_plan(raw)
        if self.game is not game:
            return
        mate.apply_plan(plan)
        route = raw.get("_route", self.planner.name) if isinstance(raw, dict) else self.planner.name
        self.latencies.append(ms)
        del self.latencies[:-256]
        await self.send({"type": "chat", "who": "mate", "text": plan.say, "ms": ms,
                         "route": route, "ok": plan.ok})


ROOM = web.AppKey("room", Room)
LOOP_TASK = web.AppKey("loop_task", asyncio.Task)


async def game_loop(app: web.Application) -> None:
    room: Room = app[ROOM]
    period = 1 / TICK_HZ
    nxt = time.perf_counter()
    while True:
        if room.clients and not room.game.done:
            g, mate = room.game, room.mate
            # 按住 = 持续移动；短按（按下和松开落在同一个 tick 内）锁存为走一格，
            # 并且等到移动冷却结束再消费，避免轻点被吞掉
            d = room.move
            if d == (0, 0) and room.tap != (0, 0) and g.players["human"].move_cd <= 1:
                d, room.tap = room.tap, (0, 0)
            human = Action(move=d if d != (0, 0) else None, interact=room.interact)
            room.interact = False
            events = g.step({"human": human, "mate": mate.tick()})
            for line in mate.drain():
                await room.send({"type": "chat", "who": "mate", "text": line, "auto": True})
            await room.send({"type": "state", "s": g.to_dict(), "mate": mate.status(),
                             "events": events, "tele": room.telemetry()})
        nxt = max(nxt + period, time.perf_counter() - period)
        await asyncio.sleep(max(0.0, nxt - time.perf_counter()))


async def ws_handler(request: web.Request) -> web.WebSocketResponse:
    room: Room = request.app[ROOM]
    port = request.transport.get_extra_info("sockname")[1]
    if request.host not in {f"127.0.0.1:{port}", f"localhost:{port}"} or request.headers.get("Origin") != f"http://{request.host}":
        raise web.HTTPForbidden()
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4096)
    await ws.prepare(request)
    room.clients.add(ws)
    await ws.send_str(json.dumps({"type": "hello", "static": room.game.static_dict(),
                                  "tele": room.telemetry()}, ensure_ascii=False))
    tasks: set[asyncio.Task] = set()
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                m = json.loads(msg.data)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            kind = m.get("type")
            if kind == "move":
                d = tuple(m["d"]) if isinstance(m.get("d"), list) and all(type(i) is int for i in m["d"]) else (0, 0)
                room.move = d if d in DIRS else (0, 0)
                if room.move != (0, 0):
                    room.tap = room.move
            elif kind == "interact":
                room.interact = True
            elif kind == "say" and isinstance(m.get("text"), str) and len(tasks) < 3:
                t = asyncio.create_task(room.say(m["text"]))
                tasks.add(t)
                t.add_done_callback(tasks.discard)
            elif kind == "reset":
                room.reset()
                await room.send({"type": "reset"})
            elif kind == "config":
                room.partner_aware = bool(m.get("partner_aware", True))
                room.mate.partner_aware = room.partner_aware
    finally:
        for task in tasks:
            task.cancel()
        room.clients.discard(ws)
        room.move = (0, 0)
    return ws


async def index(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})


async def on_startup(app: web.Application) -> None:
    app[LOOP_TASK] = asyncio.create_task(game_loop(app))


async def on_cleanup(app: web.Application) -> None:
    app[LOOP_TASK].cancel()


def make_app(planner_spec: str = "rule", seed: int = 1) -> web.Application:
    app = web.Application()
    app[ROOM] = Room(make_planner(planner_spec), seed)
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description="CoopArena 本地测试床")
    ap.add_argument("--planner", default="rule",
                    help="rule | ollama | openai | hybrid:ollama | hybrid:openai")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    print(f"慢脑后端: {args.planner}   打开 http://127.0.0.1:{args.port}")
    web.run_app(make_app(args.planner, args.seed), host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()
