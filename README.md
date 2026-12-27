# AgentContractLab

**An experimental reliability control plane for multi-agent development, with reproducible offline failure injection.**

AgentContractLab is designed to answer a simple question: can a team of agents recover from interruption and prove its work before downstream tasks proceed? This first alpha runs entirely locally using a deterministic worker fixture and the Python standard library. No provider keys, AI calls, or external services are required.

## See the demo

**[Open the live interactive replay](https://makooslee.github.io/AgentContractLab/)** · [Chinese dashboard](https://makooslee.github.io/AgentContractLab/dashboard-zh.html) · [Presentation](https://makooslee.github.io/AgentContractLab/overview.html)

![Actual offline reliability replay](docs/media/workbench-final.png)

[Demo instructions](docs/README.md) · [Recorded demo video (MP4)](docs/media/replay.mp4) · [Bilingual overview](docs/overview.html) · [Recorded evidence](docs/proof.json)

This is an independent local Python workbench and reliability layer, **not a shipped plugin, Skill, MCP server, or model provider**. It is for developers who already coordinate multiple coding agents and want an independently checked completion gate. The included runnable fixture deliberately crashes after a durable commit, then demonstrates resuming without repeating that fixture operation. A failing prerequisite blocks publishing. These examples do not execute real external-model tasks.

The web demo replays a verified local controlled run: actual worker failure, persistence, dependency blocking, independent evidence and restart recovery. It is intentionally not a live AI model.

## Quick start

Requires Python 3.9+ and a POSIX host (Linux or macOS). From a clean checkout:

```sh
python3 -m unittest state_kernel_candidate evidence_gate test_secure_receipts_candidate test_integrated_kernel_candidate test_artifact_snapshot test_session_adapter_fixture test_dependency_controller test_release_boundaries
python3 demo_reliable_pipeline.py --out ./demo-local
```

Open `demo-local/dashboard.html` with your browser. `demo-local` must be a new directory; `proof.json` and the local SQLite databases document the run. The demo exhibits nine checks: dependency blocking, a persistent worker with two requests, committed work with a lost response, resumption without duplicate fixture execution, independent verification, snapshot isolation, failure propagation, and state recovery. The dashboard is mostly Chinese; the source is English.

## Design

```text
  stable session / cwd
          |
   persisted requests ----> immutable dependency graph
          |                       |
       worker                 ready tasks only
          |                       |
  digest-addressed snapshot ----> trusted fixture checker
          |                       |
    append-only events <---- signed receipt + nonce transaction
          |
    inspectable status / replay
```

- SQLite WAL and deterministic task transitions; immutable event IDs and independent evidence acceptance.
- Fenced leases and atomic consumption of authenticated, task-bound receipts.
- A content-addressed snapshot store: seal before registering a command contract. The checker command binds the exact resolved snapshot path; replacing it with a different path intentionally fails verification.
- A real child-process fixture with a persisted request ledger. The demo kills the worker after a durable commit but before its response and resumes the same session without executing the fixture twice.
- A fixed dependency DAG: only independently verified dependencies unblock downstream tasks.

## Where it fits with Orca, Multica, or T3

An orchestrator can own task assignment, terminal/worktree lifecycle and agent sessions. A reliability layer can accept a normalized task contract, persist an execution ID, verify an immutable artifact, and return a gate decision. AgentContractLab demonstrates those mechanics locally. There is **no verified native adapter** for Orca, Multica, or T3 in this alpha; the integration interface and example workflow are described in the [demo guide](docs/README.md). Do not install it as a plugin or MCP server yet.

## Repository map

- `demo_reliable_pipeline.py`: runnable controlled scenario and output generation.
- `state_kernel_candidate.py`, `integrated_kernel_candidate.py`, `dependency_controller.py`: local task and dependency state.
- `artifact_snapshot.py`, `secure_receipts_candidate.py`, `evidence_gate.py`: evidence and acceptance primitives.
- `session_adapter_fixture.py`, `fixture_session_worker.py`: deterministic local subprocess, not a vendor connector.
- `test_*.py`: reproducible unit checks; `docs/`: public-facing demo, recorded evidence, images and video.

## Important limits

**Experimental alpha, not a production sandbox or a multi-provider integration.** The fixture is not a language model, and the checked-in CLI capability observations only describe help output. Live Claude Code / Gemini / Codex adapters are not enabled. The controller and ledger must be trusted; a separate OS-level boundary is required to protect keys, SQLite files and immutable snapshots from untrusted worker processes. Same-UID file permissions alone are insufficient. The legacy educational `evidence_gate.py` and `state_kernel_candidate.Journal` are lower-level fixtures, not the integrated acceptance boundary. Use the integrated controller and explicit signing keys. No automatic external publishing, arbitrary command execution, credential collection, or production exactly-once guarantee is provided.

## Validation

This alpha includes 37 unit tests and a reproducible nine-check integration demo. The tests cover replay rejection, invalid identities, stale leases, artifact tampering, ambiguous command paths, dependency cycles and failure propagation. Results are scoped to the included offline fixture, not externally deployed models. See [SECURITY.md](SECURITY.md) for the trust boundary and [中文说明](README.zh-CN.md) for a Chinese overview.

## Roadmap

- Select a real provider adapter and verify interruption/resume semantics under explicit permission.
- Test independent isolated runners and immutable artifact boundaries on supported operating systems.
- Add a public benchmark and solicit feedback from developers with genuine multi-agent workflows.

Current source-available license: [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). The first release, `v0.1.0-alpha`, was published under MIT and retains its original license. The project is not OSI Open Source under MITNC. Independent users may use their own tools for non-Anthropic purposes as described by the license. No endorsement by model providers is implied.
