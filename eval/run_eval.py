"""无头评测：python -m eval.run_eval [--seeds 30]

用一个"人类代理"（贪心补单、不看队友、带 10% 反应迟滞）代替真人，对比四种条件：
  solo        只有人类代理，队友原地待命
  duo-naive   队友自主补给，但不推断玩家在干什么（各干各的）
  duo-aware   队友推断玩家意图并补位（默认策略）
  duo-role    开局一句话分工："你负责石头和水晶，我来采木头"（走完整的指令→计划→执行链路）

并在多个订单压力档位下重复（订单间隔越短、时限越紧，压力越大），避免在轻负载下
所有条件都顶到满分而看不出差别。

注意：人类代理不是真人。这里测的是系统链路和策略的相对差异，不是"玩家是否喜欢这个队友"。
"""
from __future__ import annotations

import argparse
import json
import random
import statistics as st
from pathlib import Path

from teammate_lab.agent import Teammate
from teammate_lab.game import RESOURCES, Action, Game
from teammate_lab.planner import RulePlanner, build_context, normalize_plan

ROLE_TEXT = "你负责石头和水晶，我来采木头"
CONDITIONS = ("solo", "duo-naive", "duo-aware", "duo-role")
# (名称, 订单间隔 tick, 订单时限 tick)；"默认" 是浏览器对局用的参数
LOADS = (("默认", 90, 400), ("中压", 55, 300), ("高压", 40, 250), ("极限", 30, 200))


def run_episode(cond: str, seed: int, interval: int, ttl: int) -> dict:
    game = Game(seed=seed, order_interval=interval, order_ttl=ttl)
    noise = random.Random(seed * 7919 + 1)
    human = Teammate(game, pid="human", partner="mate", partner_aware=False, prestock=False)
    mate = Teammate(game, partner_aware=(cond != "duo-naive"))
    if cond == "solo":
        mate.mode = "stay"
    if cond == "duo-role":
        plan = normalize_plan(RulePlanner().plan(ROLE_TEXT, build_context(game, mate)))
        assert plan.ok and plan.role == frozenset({"stone", "crystal"}), plan
        mate.apply_plan(plan)
        human.role = frozenset({"wood"})
    while not game.done:
        h = human.tick() if noise.random() > 0.10 else Action()
        game.step({"human": h, "mate": mate.tick()})
    total = game.delivered + game.expired
    mate_got = game.gathered["mate"]
    n_mate = sum(mate_got.values())
    return {
        "score": game.score,
        "delivered": game.delivered,
        "expired": game.expired,
        "on_time_pct": 100 * game.delivered / total if total else 0.0,
        "surplus_items": sum(game.stock.values()) + sum(len(p.inv) for p in game.players.values()),
        "mate_items": n_mate,
        "mate_idle_pct": 100 * mate.idle_ticks / game.episode_ticks,
        "role_compliance_pct": 100 * sum(mate_got[r] for r in (mate.role or RESOURCES)) / n_mate if n_mate else 100.0,
    }


def paired(a: list[dict], b: list[dict]) -> dict:
    d = [x["score"] - y["score"] for x, y in zip(a, b)]
    return {"mean": st.mean(d), "sd": st.pstdev(d), "wins": sum(v > 0 for v in d),
            "losses": sum(v < 0 for v in d), "n": len(d)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    args = ap.parse_args()

    keys = ("score", "delivered", "expired", "on_time_pct", "surplus_items", "mate_items", "mate_idle_pct")
    head = ("得分", "完成单数", "超时单数", "按时率%", "剩余物资", "队友采集数", "队友空闲%")
    report = {"seeds": args.seeds, "loads": {}}
    print(f"每个条件 {args.seeds} 局 × 180 秒，均值 ± 标准差")
    for name, interval, ttl in LOADS:
        res = {c: [run_episode(c, s, interval, ttl) for s in range(args.seeds)] for c in CONDITIONS}
        summary = {c: {k: {"mean": st.mean(r[k] for r in rows), "sd": st.pstdev(r[k] for r in rows)} for k in keys}
                   for c, rows in res.items()}
        print(f"\n### {name}：每 {interval / 10:g} s 一张订单，时限 {ttl / 10:g} s\n")
        print("| 条件 | " + " | ".join(head) + " |")
        print("|---|" + "---|" * len(head))
        for c in CONDITIONS:
            print(f"| {c} | " + " | ".join(f"{summary[c][k]['mean']:.1f} ± {summary[c][k]['sd']:.1f}" for k in keys) + " |")
        comp = st.mean(r["role_compliance_pct"] for r in res["duo-role"])
        diffs = {"aware_minus_naive": paired(res["duo-aware"], res["duo-naive"]),
                 "role_minus_aware": paired(res["duo-role"], res["duo-aware"]),
                 "aware_minus_solo": paired(res["duo-aware"], res["solo"])}
        for label, d in diffs.items():
            print(f"配对得分差 {label}: {d['mean']:+.1f} ± {d['sd']:.1f}（胜 {d['wins']} / 负 {d['losses']} / 共 {d['n']}）")
        print(f"duo-role 分工遵守率：{comp:.1f}%")
        report["loads"][name] = {"order_interval_ticks": interval, "order_ttl_ticks": ttl, "summary": summary,
                                 "paired": diffs, "role_compliance_pct": comp}

    out = Path("results") / "evaluation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入 {out}")


if __name__ == "__main__":
    main()
