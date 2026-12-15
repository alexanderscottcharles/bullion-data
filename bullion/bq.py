"""The only module that writes to BigQuery."""
from __future__ import annotations

import datetime as dt
import logging

from .source import TableData

log = logging.getLogger(__name__)

META_COLUMNS = [("client_id", "STRING"), ("loaded_at", "TIMESTAMP")]


def _schema(fields):
    from google.cloud import bigquery
    return [bigquery.SchemaField(n, t) for n, t in fields]


def ensure_dataset(bq, project_id: str, dataset_id: str, location: str, description: str = "") -> None:
    from google.cloud import bigquery
    ds = bigquery.Dataset(f"{project_id}.{dataset_id}")
    ds.location = location
    if description:
        ds.description = description
    bq.create_dataset(ds, exists_ok=True)


def with_meta(table: TableData, client_id: str, loaded_at: str) -> TableData:
    """Add client_id and loaded_at to every row and to the schema."""
    names = {n for n, _ in table.schema}
    schema = list(table.schema) + [c for c in META_COLUMNS if c[0] not in names]
    rows = [dict(r, client_id=client_id, loaded_at=loaded_at) for r in table.rows]
    return TableData(table.name, schema, rows, table.partition_field, table.partitions)


BULK_PARTITIONS = 31


def load(bq, project_id: str, dataset_id: str, table: TableData) -> int:
    """Overwrite the table's listed partitions (or the whole table) with its rows."""
    from google.cloud import bigquery

    table_id = f"{project_id}.{dataset_id}.{table.name}"
    tp = bigquery.TimePartitioning(field=table.partition_field) if table.partition_field else None
    t = bigquery.Table(table_id, schema=_schema(table.schema))
    if tp:
        t.time_partitioning = tp
    bq.create_table(t, exists_ok=True)

    def job_config(disposition="WRITE_TRUNCATE"):
        return bigquery.LoadJobConfig(
            schema=_schema(table.schema),
            write_disposition=disposition,
            time_partitioning=tp,
            # let a source add columns later without breaking older partitions
            schema_update_options=[bigquery.SchemaUpdateOption.ALLOW_FIELD_ADDITION] if tp else None,
        )

    if not table.partition_field:
        bq.load_table_from_json(table.rows, table_id, job_config=job_config()).result()
        return len(table.rows)

    parts = table.partition_list()
    if len(parts) > BULK_PARTITIONS:
        # Backfills: one delete + one append instead of a load job per day (faster, and
        # stays far under BigQuery's per-table daily load-job limit).
        bq.query(f"DELETE FROM `{table_id}` WHERE {table.partition_field} IN UNNEST(@d)",
                 job_config=bigquery.QueryJobConfig(query_parameters=[
                     bigquery.ArrayQueryParameter("d", "DATE", parts)])).result()
        keep = set(parts)
        rows = [r for r in table.rows if r[table.partition_field] in keep]
        if rows:
            bq.load_table_from_json(rows, table_id, job_config=job_config("WRITE_APPEND")).result()
        return len(table.rows)

    by_part: dict[str, list] = {}
    for r in table.rows:
        by_part.setdefault(r[table.partition_field], []).append(r)
    for p in parts:
        rows = by_part.get(p, [])
        if rows:
            bq.load_table_from_json(rows, f"{table_id}${p.replace('-', '')}",
                                    job_config=job_config()).result()
        else:  # nothing for that day any more: clear it rather than load an empty file
            bq.query(f"DELETE FROM `{table_id}` WHERE {table.partition_field} = @d",
                     job_config=bigquery.QueryJobConfig(query_parameters=[
                         bigquery.ScalarQueryParameter("d", "DATE", p)])).result()
    return len(table.rows)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()
