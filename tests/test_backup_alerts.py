"""Backup success is signalled only after verification, never on a failed job."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, call

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import backup

URL = "https://monitor.invalid/private"


@pytest.fixture
def job(monkeypatch):
    for name in (
        "REEF_MIGRATION_DATABASE_URL",
        "REEF_S3_ENDPOINT",
        "REEF_S3_BUCKET",
        "REEF_S3_ACCESS_KEY",
        "REEF_S3_SECRET_KEY",
    ):
        monkeypatch.setenv(name, "private")
    monkeypatch.delenv("REEF_BACKUP_DATABASE_URL", raising=False)
    monkeypatch.setenv("REEF_BACKUP_PING_URL", URL)
    events = Mock()
    events.run.return_value.stdout = b"x" * 3000
    events.head_object.return_value = {"ContentLength": 3000}
    events.post.return_value = httpx.Response(200)
    monkeypatch.setattr(backup, "subprocess", events)
    monkeypatch.setattr(backup.boto3, "client", lambda *a, **kw: events)
    monkeypatch.setattr(backup.httpx, "post", events.post)
    return events


def test_only_ping_after_verification(job):
    backup.main()
    assert [c[0] for c in job.mock_calls] == [
        "run",
        "put_object",
        "head_object",
        "post",
    ]
    assert job.post.call_args.args == (URL,)


@pytest.mark.parametrize("reason", ["empty", "crash", "size", "missing"])
def test_failed_backup(job, monkeypatch, reason):
    if reason == "empty":
        monkeypatch.setenv("REEF_MIGRATION_DATABASE_URL", "")
    elif reason == "missing":
        monkeypatch.setenv("REEF_S3_ACCESS_KEY", "")
    elif reason == "crash":
        job.run.side_effect = subprocess.CalledProcessError(1, ["pg_dump", "private"])
    else:
        job.head_object.return_value = {"ContentLength": 12}
    with pytest.raises(SystemExit) as exc:
        backup.main()
    assert "private" not in str(exc.value)
    assert job.post.call_args_list == [
        call(URL + "/fail", timeout=5, follow_redirects=False)
    ]


def test_ping_failure_does_not_skip_backup_or_expose_url(job, capsys):
    job.post.side_effect = httpx.ConnectError(URL)
    with pytest.raises(SystemExit, match="heartbeat failed"):
        backup.main()
    assert job.head_object.called
    assert job.post.call_count == 3
    assert "private" not in capsys.readouterr().err


def test_missing_monitor_still_runs_backup(job, monkeypatch, capsys):
    monkeypatch.delenv("REEF_BACKUP_PING_URL")
    backup.main()
    assert job.head_object.called and not job.post.called
    assert "monitoring disabled" in capsys.readouterr().err


def test_missed_schedule_excludes_yesterday_and_late_manual_repair():
    from datetime import UTC, datetime, timedelta

    from restore_drill import check_window

    due = datetime(2026, 12, 10, 3, tzinfo=UTC)
    late = [
        {"LastModified": due - timedelta(days=1)},
        {"LastModified": due + timedelta(hours=1)},
    ]
    for missing in ([], late):
        with pytest.raises(SystemExit, match="missing scheduled backup"):
            check_window(missing, due.date())
    check_window([{"LastModified": due}], due.date())
