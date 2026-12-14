![CoopArena Supply](docs/banner.svg)

# CoopArena Supply

[发布说明](CHANGELOG.md) · [实验设计](BENCHMARK.md) · [English](README.md)

和 AI 队友分工采集木头、石头和水晶，在订单到期前完成交付。你可以随时改变分工，观察队友如何补位。

[观看 26 秒演示](docs/demo.mp4) · 规则规划器，模拟玩家，3 单共 90 分。根据引擎状态重绘，浏览器界面略有不同。

[![Two teammates carrying supplies back to the depot](docs/poster.png)](docs/demo.mp4)

使用 Python 3.11 或 3.12 虚拟环境，在项目根目录运行

```sh
python -m pip install -r requirements.txt
python -m teammate_lab.server --planner rule
```

在一个标签页打开 [本机游戏](http://127.0.0.1:8501)。用 WASD 或方向键移动，按 E 或空格采集和交付。按回车输入“你负责石头和水晶，我来采木头”，再试试“跟着我”和“自由发挥”。

默认使用离线规则。多个标签页会共享同一个房间和聊天消息。请勿把服务暴露到公网。选用外部模型时，指令和游戏上下文会发送到你配置的服务，详见[隐私说明](SECURITY.md)。

运行 `python -m eval.run_eval --seeds 2` 可以在无浏览器环境下比较四种协作策略。结果保存在 `results/evaluation.json`，只反映模拟玩家的表现。参见[评测设计](BENCHMARK.md)。


## 工作流程

![Runtime data flow](docs/architecture.svg)
