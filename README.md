# AgentContractLab

**An experimental reliability control plane for multi-agent development, with reproducible offline failure injection.**

AgentContractLab is designed to answer a simple question: can a team of agents recover from interruption and prove its work before downstream tasks proceed? This first alpha runs entirely locally using a deterministic worker fixture and the Python standard library. No provider keys, AI calls, or external services are required.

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

## Important limits

**Experimental alpha, not a production sandbox or a multi-provider integration.** The fixture is not a language model, and the checked-in CLI capability observations only describe help output. Live Claude Code / Gemini / Codex adapters are not enabled. The controller and ledger must be trusted; a separate OS-level boundary is required to protect keys, SQLite files and immutable snapshots from untrusted worker processes. Same-UID file permissions alone are insufficient. The legacy educational `evidence_gate.py` and `state_kernel_candidate.Journal` are lower-level fixtures, not the integrated acceptance boundary. Use the integrated controller and explicit signing keys. No automatic external publishing, arbitrary command execution, credential collection, or production exactly-once guarantee is provided.

## Validation

This alpha includes 37 unit tests and a reproducible nine-check integration demo. The tests cover replay rejection, invalid identities, stale leases, artifact tampering, ambiguous command paths, dependency cycles and failure propagation. Results are scoped to the included offline fixture, not externally deployed models. See [SECURITY.md](SECURITY.md) for the trust boundary and [中文说明](README.zh-CN.md) for a Chinese overview.

## Roadmap

- Select a real provider adapter and verify interruption/resume semantics under explicit permission.
- Test independent isolated runners and immutable artifact boundaries on supported operating systems.
- Add a public benchmark and solicit feedback from developers with genuine multi-agent workflows.

Current source-available license: [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). The first release, `v0.1.0-alpha`, was published under MIT and retains its original license. The project is not OSI Open Source under MITNC. Independent users may use their own tools for non-Anthropic purposes as described by the license. No endorsement by model providers is implied.
