"""The BigQuery loader and runner, against a fake BigQuery client."""
import datetime as dt

import pytest

pytest.importorskip("google.cloud.bigquery")

from bullion import bq as bqmod  # noqa: E402
from bullion import run  # noqa: E402
from bullion.source import TableData  # noqa: E402


class FakeJob:
    def result(self):
        return self


class FakeBQ:
    def __init__(self):
        self.loads, self.queries, self.tables, self.datasets = [], [], [], []

    def create_dataset(self, ds, exists_ok=False):
        self.datasets.append(ds.dataset_id)

    def create_table(self, t, exists_ok=False):
        self.tables.append(t.table_id)

    def load_table_from_json(self, rows, dest, job_config=None):
        self.loads.append((dest, len(rows), job_config.write_disposition))
        return FakeJob()

    def query(self, sql, job_config=None):
        self.queries.append(sql)
        return FakeJob()


def test_partition_overwrite_and_clearing_empty_days():
    fake = FakeBQ()
    t = TableData("daily", [("date", "DATE"), ("v", "INT64")],
                  [{"date": "2026-12-12", "v": 1}, {"date": "2026-12-13", "v": 2}], "date",
                  ["2026-12-11", "2026-12-12", "2026-12-13"])
    bqmod.load(fake, "p", "ds", t)
    assert ("p.ds.daily$20261212", 1, "WRITE_TRUNCATE") in fake.loads
    assert ("p.ds.daily$20261213", 1, "WRITE_TRUNCATE") in fake.loads
    assert len(fake.queries) == 1 and "DELETE" in fake.queries[0]  # 12-11 had no rows: cleared, not duplicated


def test_backfill_uses_one_delete_and_one_append():
    fake = FakeBQ()
    days = [(dt.date(2025, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(365)]
    t = TableData("daily", [("date", "DATE"), ("v", "INT64")], [{"date": d, "v": 1} for d in days[::2]], "date", days)
    bqmod.load(fake, "p", "ds", t)
    assert fake.loads == [("p.ds.daily", 183, "WRITE_APPEND")]
    assert len(fake.queries) == 1 and "UNNEST" in fake.queries[0]


def test_unpartitioned_table_replaced_whole():
    fake = FakeBQ()
    bqmod.load(fake, "p", "ds", TableData("ref", [("a", "STRING")], [{"a": "x"}]))
    assert fake.loads == [("p.ds.ref", 1, "WRITE_TRUNCATE")]


def test_runner_isolates_failures(monkeypatch, tmp_path):
    from bullion.source import SOURCES

    class Good:
        def fetch(self, ctx):
            return [TableData("t", [("date", "DATE")], [{"date": ctx.until.isoformat()}], "date")]

    class Bad:
        def fetch(self, ctx):
            raise RuntimeError("boom")

    monkeypatch.setitem(SOURCES, "clarity", Good)
    monkeypatch.setitem(SOURCES, "bing", Bad)
    monkeypatch.setattr(run, "plan", lambda clients, only=None: [(clients[0], "clarity", "clarity"),
                                                                   (clients[0], "bing", "bing")])
    rc = run.main(["--client", "sleepeq", "--dry-run"])
    assert rc == 1  # bing failed, but clarity still ran
