# DBSchema — schema introspection via INFORMATION_SCHEMA.
# Sub-schemas come from SCHEMATA; tables and views from TABLES.
# Two separate queries are issued and combined so empty schemas are still visible.

from typing import Any

from eon_logging import logger

from db_mcp_for_dbt.dbt_wrapper import DbtWrapper


_TYPE_MAP = {"TABLE": "table", "VIEW": "view"}


class DBSchema:
    """Schema introspection for Dremio via dbt adapter.

    Args:
        dbt: An initialised DbtWrapper instance.
    """

    def __init__(self, dbt: DbtWrapper) -> None:
        self._dbt = dbt

    def get_objects(
        self,
        path: str | None = None,
        resource_type: str | None = None,
    ) -> list[dict[str, str]]:
        """List immediate children (schemas and/or relations) at the given path.

        Args:
            path: Dot-separated schema path (e.g. ``"myspace.myfolder"``).
                ``None`` returns top-level schemas (databases).
            resource_type: Filter results. One of ``"schema"``, ``"table"``,
                ``"view"``, ``"relation"`` (tables+views), or ``None`` for all.

        Returns:
            Sorted list of dicts with keys ``name``, ``path``, ``resource_type``.
        """
        results: list[dict[str, str]] = []

        # Sub-schemas from SCHEMATA (correct even when a schema has no tables)
        if resource_type in (None, "schema"):
            schemata = self._dbt.execute_sql(
                'select schema_name from information_schema.schemata'
            )
            results.extend(self._immediate_schemas(schemata, path))

        # Relations from TABLES, filtered to the exact schema path
        if path is not None and resource_type in (None, "table", "view", "relation"):
            path_safe = path.replace("'", "''")
            rows = self._dbt.execute_sql(
                f'select table_name, table_type from information_schema."TABLES"'
                f" where table_schema = '{path_safe}'"
            )
            for row in rows:
                name = _row_get(row, "table_name")
                obj_type = _TYPE_MAP.get(_row_get(row, "table_type").upper(), "table")
                if resource_type in (None, obj_type, "relation"):
                    results.append({"name": name, "path": f"{path}.{name}", "resource_type": obj_type})

        results.sort(key=lambda x: (x["resource_type"], x["name"]))
        logger.debug("get_objects(path=%r, resource_type=%r) → %d results", path, resource_type, len(results))
        return results

    def get_columns(self, relation: str) -> list[dict[str, str]]:
        """Return column names and data types for a relation.

        Args:
            relation: Dot-separated path to the table or view
                (e.g. ``"space.schema.table_name"``).

        Returns:
            List of dicts with keys ``name`` and ``data_type``, ordered by
            ordinal position.
        """
        schema, _, table = relation.rpartition(".")
        schema_safe = schema.replace("'", "''")
        table_safe = table.replace("'", "''")

        sql = f"""
            select column_name, data_type
            from information_schema.columns
            where table_schema = '{schema_safe}'
              and table_name = '{table_safe}'
            order by ordinal_position
        """
        rows = self._dbt.execute_sql(sql)
        columns = [
            {
                "name": _row_get(row, "column_name"),
                "data_type": _row_get(row, "data_type"),
            }
            for row in rows
        ]
        logger.debug("get_columns(%r) → %d columns", relation, len(columns))
        return columns

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _immediate_schemas(
        rows: list[dict[str, Any]], path: str | None
    ) -> list[dict[str, str]]:
        """Extract the immediate child schema names at the given path level."""
        seen: set[str] = set()
        results: list[dict[str, str]] = []

        for row in rows:
            schema_name = _row_get(row, "schema_name")

            if path is None:
                immediate = schema_name.split(".")[0]
            elif schema_name.startswith(path + "."):
                remainder = schema_name[len(path) + 1:]
                immediate = remainder.split(".")[0]
            else:
                continue

            child_path = immediate if path is None else f"{path}.{immediate}"
            if child_path not in seen:
                seen.add(child_path)
                results.append({"name": immediate, "path": child_path, "resource_type": "schema"})

        return results


def _row_get(row: dict[str, Any], key: str) -> str:
    """Case-insensitive dict lookup for INFORMATION_SCHEMA rows."""
    return str(row.get(key) or row.get(key.upper()) or "")
