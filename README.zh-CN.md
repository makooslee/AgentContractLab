# AgentContractLab：多智能体可靠协作实验室

本项目是可复现的离线可靠性控制层原型，而不是另一个聊天壳。它用真实本地子进程、SQLite WAL、任务依赖、租约防重放、内容摘要与独立验收，将普通任务成功、失败阻断、断线接续和结果证据清楚展示。

**[直接打开互动演示](https://makooslee.github.io/AgentContractLab/)** · [中文验收面板](https://makooslee.github.io/AgentContractLab/dashboard-zh.html) · [中英文演示文稿](https://makooslee.github.io/AgentContractLab/overview.html)

![真实工作台验收截图](docs/media/dashboard-zh.png)

[演示使用说明](docs/README.md) · [真实回放视频（MP4）](docs/media/replay.mp4) · [中英文演示文稿](docs/overview.html) · [原始验收记录](docs/proof.json)

这是独立的本地 Python 工作台和可靠性验证层，不是已发布的插件、Skill 或 MCP。适用于同时管理多个编码智能体的开发者：上游负责派任务和运行会话，本项目验证任务是否真的完成，失败是否应阻断下游，以及中途断线是否能够恢复。演示回放真实受控本地子进程，并非实时 AI。

## 如何运行

Linux 或 macOS，Python 3.9 以上。在仓库根目录执行：

```sh
python3 -m unittest state_kernel_candidate evidence_gate test_secure_receipts_candidate test_integrated_kernel_candidate test_artifact_snapshot test_session_adapter_fixture test_dependency_controller test_release_boundaries
python3 demo_reliable_pipeline.py --out ./demo-local
```

打开新目录中的 `dashboard.html` 查看实际运行结果；本地交互回放可执行 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，然后打开 `http://127.0.0.1:8080/`。

## 与 Orca、Multica、T3 的组合设想

现有编排工具负责工作树、终端、任务和会话管理；本项目可作为独立可靠性层，记录任务契约、执行身份、不可变快照和审核结果，向上游反馈放行或阻断。当前尚未完成上述工具的原生适配及实际模型调用，不能作为已验证的插件安装。

## 目录说明

- `demo_reliable_pipeline.py`：从故障到恢复的可复现演示。
- `state_kernel_candidate.py`、`integrated_kernel_candidate.py`、`dependency_controller.py`：状态和依赖执行。
- `artifact_snapshot.py`、`secure_receipts_candidate.py`、`evidence_gate.py`：证据快照和验收。
- `session_adapter_fixture.py`、`fixture_session_worker.py`：真实本地测试子进程，不连接模型供应商。
- `test_*.py`：单元复测；`docs/`：演示、原始证据、工作台截图与视频。

运行方式和验证边界见 [English README](README.md)。本版不连接外部模型，不需要 API Key；真实 Claude Code、Gemini、Codex 适配器尚未启用或验收。37项单测和9项端到端验收针对可控工作负载，不证明线上模型或生产沙箱已可用。

设计思路：先对每次任务的真实执行、身份、证据和结果负责，再谈自动编排。欢迎使用原型并提出可复现的真实开发场景。

## 许可证

当前及新版本采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，这是源码可见许可，不是 OSI 认可的开源许可。先前已发布的 v0.1.0-alpha 仍沿用当时的 MIT 许可；新许可不追溯撤销此前授予的权利。
