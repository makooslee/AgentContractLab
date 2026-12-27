"""Authenticated evidence receipts for a local multi-agent workbench.

Legacy educational fixture only; the integrated controller uses secure_receipts_candidate.
All callers must supply an explicit HMAC key.
The agent only needs :func:`verify_receipt`.
"""

import hashlib
import hmac
import json
import unittest



_PAYLOAD_FIELDS = (
    "run_id",
    "task_id",
    "command_hash",
    "artifact_hash_before",
    "artifact_hash_after",
    "exit_code",
    "nonce",
)
_RECEIPT_FIELDS = _PAYLOAD_FIELDS + ("signature",)


def _valid_text(value):
    return type(value) is str and bool(value)


def _validate_payload(payload):
    if type(payload) is not dict or set(payload) != set(_PAYLOAD_FIELDS):
        raise ValueError("malformed receipt payload")
    for field in _PAYLOAD_FIELDS:
        value = payload[field]
        if field == "exit_code":
            if type(value) is not int:
                raise ValueError("invalid exit code")
        elif not _valid_text(value):
            raise ValueError("invalid receipt field")


def _validate_key(key):
    if type(key) is not bytes or not key:
        raise ValueError("invalid signing key")


def canonical_json(payload):
    """Return the strict, deterministic JSON representation of a payload."""
    _validate_payload(payload)
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _sign(payload, key):
    _validate_key(key)
    return hmac.new(
        key,
        canonical_json(payload).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def issue_receipt(
    run_id,
    task_id,
    command_hash,
    artifact_hash_before,
    artifact_hash_after,
    exit_code,
    nonce,
    *, key,
):
    """Issue a receipt as the separate trusted test-runner helper."""
    payload = {
        "run_id": run_id,
        "task_id": task_id,
        "command_hash": command_hash,
        "artifact_hash_before": artifact_hash_before,
        "artifact_hash_after": artifact_hash_after,
        "exit_code": exit_code,
        "nonce": nonce,
    }
    return {**payload, "signature": _sign(payload, key)}


def verify_receipt(
    receipt,
    expected_run_id,
    expected_task_id,
    expected_command_hash,
    expected_artifact_hash,
    *, key,
):
    """Return whether receipt is an authentic, successful unchanged-artifact receipt."""
    try:
        if type(receipt) is not dict or set(receipt) != set(_RECEIPT_FIELDS):
            return False
        if not all(_valid_text(value) for value in (
            expected_run_id,
            expected_task_id,
            expected_command_hash,
            expected_artifact_hash,
        )):
            return False
        payload = {field: receipt[field] for field in _PAYLOAD_FIELDS}
        _validate_payload(payload)
        signature = receipt["signature"]
        if (
            type(signature) is not str
            or len(signature) != hashlib.sha256().digest_size * 2
            or any(character not in "0123456789abcdef" for character in signature)
        ):
            return False
        if not hmac.compare_digest(signature, _sign(payload, key)):
            return False
        return (
            payload["run_id"] == expected_run_id
            and payload["task_id"] == expected_task_id
            and payload["command_hash"] == expected_command_hash
            and payload["artifact_hash_before"] == expected_artifact_hash
            and payload["artifact_hash_after"] == expected_artifact_hash
            and payload["artifact_hash_before"] == payload["artifact_hash_after"]
            and payload["exit_code"] == 0
            and bool(payload["nonce"])
        )
    except (TypeError, ValueError):
        return False


class EvidenceGateTests(unittest.TestCase):
    TEST_RUNNER_KEY = b"fake-test-runner-key-only-for-unit-tests"
    def _receipt(self, **changes):
        values = {
            "run_id": "run-1",
            "task_id": "task-1",
            "command_hash": "command-hash",
            "artifact_hash_before": "artifact-hash",
            "artifact_hash_after": "artifact-hash",
            "exit_code": 0,
            "nonce": "nonce-1",
        }
        values.update(changes)
        return issue_receipt(key=self.TEST_RUNNER_KEY, **values)

    def test_valid_receipt(self):
        receipt = self._receipt()
        self.assertTrue(verify_receipt(
            receipt, "run-1", "task-1", "command-hash", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))

    def test_tampered_receipt(self):
        receipt = self._receipt()
        receipt["nonce"] = "tampered"
        self.assertFalse(verify_receipt(
            receipt, "run-1", "task-1", "command-hash", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))

    def test_wrong_hash_or_run(self):
        receipt = self._receipt()
        self.assertFalse(verify_receipt(
            receipt, "other-run", "task-1", "command-hash", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))
        self.assertFalse(verify_receipt(
            receipt, "run-1", "task-1", "other-command", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))

    def test_mutated_artifact(self):
        receipt = self._receipt(artifact_hash_after="new-artifact-hash")
        self.assertFalse(verify_receipt(
            receipt, "run-1", "task-1", "command-hash", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))

    def test_failed_exit(self):
        receipt = self._receipt(exit_code=1)
        self.assertFalse(verify_receipt(
            receipt, "run-1", "task-1", "command-hash", "artifact-hash", key=self.TEST_RUNNER_KEY
        ))


if __name__ == "__main__":
    unittest.main()
