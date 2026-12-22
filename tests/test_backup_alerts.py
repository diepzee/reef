"""Backup success is signalled only after verification, never on a failed job."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import backup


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
    monkeypatch.delenv("REEF_FILES_S3_BUCKET", raising=False)

    events = Mock()
    events.run.return_value.stdout = b"x" * 3000
    events.head_object.return_value = {"ContentLength": 3000}

    monkeypatch.setattr(backup, "subprocess", events)
    monkeypatch.setattr(backup.boto3, "client", lambda *a, **kw: events)
    monkeypatch.setattr(backup, "logfire", events)
    monkeypatch.setattr(backup.telemetry, "configure", events.configure)
    return events


def test_only_report_after_verification(job):
    backup.main()
    assert [c[0] for c in job.mock_calls] == [
        "run",
        "put_object",
        "head_object",
        "configure",
        "info",
        "force_flush",
    ]
    job.info.assert_called_once_with("reef.backup.verified")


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
    job.error.assert_called_once_with("reef.backup.failed", _exc_info=False)
    assert not job.info.called and job.force_flush.called


def test_file_copies_count_towards_the_verified_event(job, monkeypatch):
    for name in (
        "REEF_FILES_S3_BUCKET",
        "REEF_FILES_S3_ACCESS_KEY",
        "REEF_FILES_S3_SECRET_KEY",
    ):
        monkeypatch.setenv(name, "private")

    async def rows(dsn):
        return []

    monkeypatch.setattr(backup, "_ready_files", rows)
    counts = {"failed": 0}
    monkeypatch.setattr(backup.recovery, "sync", lambda *a: counts)
    backup.main()
    job.info.assert_called_once_with("reef.backup.verified")

    job.reset_mock()
    counts["failed"] = 1
    with pytest.raises(SystemExit, match="1 failed"):
        backup.main()
    job.error.assert_called_once_with("reef.backup.failed", _exc_info=False)
    assert not job.info.called


def test_file_copies_are_skipped_until_configured(job, monkeypatch, capsys):
    monkeypatch.delenv("REEF_FILES_S3_BUCKET", raising=False)
    backup.main()
    job.info.assert_called_once_with("reef.backup.verified")
    assert "file copies skipped" in capsys.readouterr().err


def test_reporting_failure_does_not_mask_backup(job, capsys):
    job.configure.side_effect = RuntimeError("private")
    backup.main()
    assert job.head_object.called
    assert "private" not in capsys.readouterr().err


def test_missing_monitor_still_runs_backup(job, capsys):
    job.configure.return_value = False
    backup.main()
    assert job.head_object.called and not job.info.called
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
