# Security and trust model

AgentContractLab v0.1.0-alpha is a local experimental fixture. It assumes a trusted controller, trusted SQLite storage, a controller-owned immutable artifact store, and an independently protected HMAC key. It does **not** establish OS process isolation or protect against a malicious same-user process that can alter the controller, its filesystem, or the database. Do not run arbitrary untrusted workloads or expose the demo as a network service. The demo checker runs one bounded fixture command; it does not execute model-provided shell commands.

Receipts bind run/task identity, exact command and artifact digests, exit status and a single-use nonce; an independently issued receipt over the same immutable artifact may be committed after recovery by a newly authorized lease holder. An expired lease itself cannot commit evidence. Actual providers must independently demonstrate their resumption and idempotency semantics. Keep signing keys and provider credentials out of repositories, logs and task payloads.

Report security issues privately to the repository maintainer using GitHub's private vulnerability reporting if available; otherwise use a sanitized issue without secrets or exploitable personal data.
