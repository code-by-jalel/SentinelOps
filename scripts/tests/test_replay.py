import glob
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

import record_events
import replay_events
from testsupport.contract import assert_valid_event

HERE = os.path.dirname(__file__)
REPLAYS = sorted(glob.glob(os.path.join(HERE, "..", "replays", "*.json")))
SCRIPT = os.path.join(HERE, "..", "replay_events.py")


def test_replay_files_exist():
    assert len(REPLAYS) >= 2


@pytest.mark.parametrize("path", REPLAYS)
def test_every_recorded_event_is_valid_contract(path):
    for event in replay_events.load_events(path):
        assert_valid_event(event)


@pytest.mark.parametrize("path", REPLAYS)
def test_prepared_events_are_valid_unique_and_rebased(path):
    events = replay_events.load_events(path)
    now = datetime.now(timezone.utc)
    plan = replay_events.prepare_events(events, now, speed=2.0)
    ids = [e["event_id"] for _, e in plan]
    assert len(set(ids)) == len(ids)
    assert all(e["event_id"] != o["event_id"] for (_, e), o in zip(plan, events))  # fresh ids
    assert [d for d, _ in plan] == sorted(d for d, _ in plan)
    assert plan[0][0] == 0
    for _, e in plan:
        assert_valid_event(e)
        assert e["timestamp"] >= now.strftime("%Y-%m-%dT%H:%M:%SZ")  # rebased to "now" onwards


def test_speed_divides_the_gaps():
    events = replay_events.load_events(REPLAYS[0])
    now = datetime.now(timezone.utc)
    slow = replay_events.prepare_events(events, now, speed=1.0)
    fast = replay_events.prepare_events(events, now, speed=4.0)
    assert fast[-1][0] == pytest.approx(slow[-1][0] / 4)


def test_keep_ids_and_times():
    events = replay_events.load_events(REPLAYS[0])
    plan = replay_events.prepare_events(events, datetime.now(timezone.utc), fresh_ids=False, rebase=False)
    assert [e["event_id"] for _, e in plan] == [e["event_id"] for e in events]
    assert [e["timestamp"] for _, e in plan] == [e["timestamp"] for e in events]


def test_dry_run_cli_prints_every_event_and_sends_nothing():
    out = subprocess.run([sys.executable, SCRIPT, REPLAYS[0], "--dry-run"], capture_output=True, text=True)
    assert out.returncode == 0
    assert len(out.stdout.strip().splitlines()) == len(replay_events.load_events(REPLAYS[0]))


def test_bad_file_is_a_clean_error(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    out = subprocess.run([sys.executable, SCRIPT, str(bad), "--dry-run"], capture_output=True, text=True)
    assert out.returncode == 2 and "cannot read" in out.stderr


def test_record_extracts_contract_keys_from_list_or_items():
    raw = {"event_id": "evt-12345678", "event_type": "CPU_SPIKE", "message": "m", "extra": "x", "incident_id": "INC-001"}
    expected = [{"event_id": "evt-12345678", "event_type": "CPU_SPIKE", "message": "m"}]
    assert record_events.extract_events([raw]) == expected
    assert record_events.extract_events({"items": [raw], "count": 1}) == expected
    assert record_events.since_to_iso("10m") > "2026"
