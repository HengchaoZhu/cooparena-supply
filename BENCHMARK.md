# Coordination experiment

Each run pairs a scripted player with one teammate policy. The player greedily fills orders and has a simulated reaction delay. All four policies face the same seeds within each of four order loads.

| Condition | Teammate behavior |
| --- | --- |
| solo | Waits in place |
| duo-naive | Gathers resources independently |
| duo-aware | Infers the partner's intent and fills gaps |
| duo-role | Accepts an explicit division of resources at the start |

Run `python -m eval.run_eval --seeds 30`. The JSON file is replaced on each run. Save a local copy before changing the policy.

Start with `loads` → a load name → `paired` → `aware_minus_naive`. A positive mean indicates that awareness helped on average for that load. Read wins, losses and spread alongside the mean. Inspect role compliance separately from score. A compliant teammate may still deliver fewer orders.

The evaluator uses the rule planner. It does not estimate network latency, model quality, speech recognition or player preference.

## Replay provenance

The [demo](docs/demo.mp4) follows the first 260 simulation ticks of `duo-role` with seed 1, order interval 90 ticks and deadline 400 ticks. The scripted player takes wood. The teammate takes stone and crystal. Orders complete at steps 90, 145 and 231, earning 30, 20 and 40 points. The renderer interpolates positions at 20 frames per second. All scores come from the game engine.

Run `python tools/check_replay.py` from the project root to verify the events without a browser or video decoder.
