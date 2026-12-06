# Security monitoring starter

Member 2 owns `src/security_monitor/`. The starter creates canonical security events and sends them to `POST /api/v1/events`; it does not implement production detection. Add bounded detectors for failed logins, privilege changes, and unexpected connections. Keep evidence in `attributes` without secrets or personal data. Run from this directory with `pip install -r requirements.txt`, `PYTHONPATH=src pytest`, and `PYTHONPATH=src python -m security_monitor.sample_sender` (backend must be running).
