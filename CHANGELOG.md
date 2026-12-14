# CoopArena Supply release notes

## v0.1.0-rc.2 · Unreleased

- Play a three-minute cooperative resource game with a rule-based teammate on loopback.
- Compare four policies across four order loads using paired simulation seeds.
- Watch the 26-second [engine replay](docs/demo.mp4) with Chinese overlays.

## Quick verification

Install with `python -m pip install -r requirements.txt`, run `python -m unittest discover -s tests`, then start `python -m teammate_lab.server --planner rule`. Open [the local game](http://127.0.0.1:8501).

## Scope

The browser interface is Chinese. The default planner accepts Chinese and English instructions. All tabs share one unauthenticated room. Keep the server local. The evaluation uses simulated players and the replay has no audio.

Optional live provider integrations were not exercised in the offline checks. See [data handling](SECURITY.md) before using them.
