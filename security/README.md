# Security monitoring starter

Member 2 owns `src/security_monitor/`. `SecurityDetectors` in `detectors.py` implements small in-memory detectors and emits canonical events through `events.py`:

- `record_failed_login(...)` emits `FAILED_LOGIN_BURST` on the configured threshold (default 5 failures in 60 seconds) for an account/source pair. The rolling state is bounded by `history_limit`; account names are represented by a one-way fingerprint.
- `detect_privilege_change(...)` emits `UNAUTHORIZED_PRIVILEGE_CHANGE` for an unauthorized role change. Authorized changes produce no alert.
- `detect_connection(...)` emits `UNEXPECTED_NETWORK_CONNECTION` unless the normalized IP/port pair is in the configured `expected_connections` allowlist.

Each detector returns an event dictionary or `None`; callers can pass the event to `send_security_event`. Adapters should normalize source records before calling these functions. Evidence must not contain passwords, tokens, raw usernames, or personal data. These detectors are an integration foundation, not a production IDS: the allowlist and observations are supplied by the caller, and state is process-local.

Run from this directory with `pip install -r requirements.txt`, `PYTHONPATH=src pytest`, and `PYTHONPATH=src python -m security_monitor.sample_sender` (backend must be running for the sender).
