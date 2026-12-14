![CoopArena Supply](docs/banner.svg)

# CoopArena Supply

[Release notes](CHANGELOG.md) · [Security](SECURITY.md) · [MIT](LICENSE)

[中文说明](README.zh-CN.md) · [Evaluation guide](BENCHMARK.md) · [Contributing](CONTRIBUTING.md)

Play a two-person resource delivery game with an AI teammate. Try giving it a job, then watch how the team handles overlapping orders. The browser interface is in Chinese. The rule planner accepts English and Chinese commands.

[Watch the 26-second replay](docs/demo.mp4) · A scripted partner and rule-based teammate fulfill three orders for 90 points. The replay uses a custom view of engine state. The playable browser UI looks different.

[![Two teammates carrying supplies back to the depot](docs/poster.png)](docs/demo.mp4)

## Play locally

Use Python 3.11 or 3.12 in a fresh virtual environment. From the project root run

```sh
python -m pip install -r requirements.txt
python -m teammate_lab.server --planner rule
```

Open [127.0.0.1:8501](http://127.0.0.1:8501) in one tab. Move with **WASD** or the arrow keys. Press **E** or **Space** to gather and deliver. Press **Enter** to type. Try `follow me` or click **采两块石头** to ask for two stones. **重开一局** starts a new round.

The rule planner runs offline. The server shares one room across connected tabs. Keep it on loopback. Read [data handling](SECURITY.md) before choosing a model endpoint.

## Measure coordination

```sh
python -m eval.run_eval --seeds 2
```

Open `results/evaluation.json`. Compare the aware and naive teammates at the same order pressure. Increase to 30 seeds for a larger run. The scripted partner is a simulator. These scores do not measure human satisfaction.

## How commands become actions

The server advances the game at 10 Hz. A planner interprets commands in a background thread. `normalize_plan` checks the returned mode, resources and skills before the teammate acts. The fast controller continues moving while planning is in progress.

The default is `rule`. Optional planners include `ollama`, `openai`, `hybrid:ollama` and `hybrid:openai`. Hybrid mode tries rules first. Use `TEAMMATE_OLLAMA_MODEL` and `OLLAMA_HOST` for Ollama, or `TEAMMATE_LLM_BASE_URL`, `TEAMMATE_LLM_MODEL` and optionally `TEAMMATE_LLM_API_KEY` for a compatible endpoint. MIT licensed.


## Architecture

![Runtime data flow](docs/architecture.svg)
