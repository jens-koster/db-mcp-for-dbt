# Tests for DBSchema — mocks DbtWrapper.execute_sql at the boundary.
# execute_sql is routed by SQL content: schemata query vs. tables query.

import re
import pytest
from unittest.mock import MagicMock

from db_mcp_for_dbt.db_schema import DBSchema, _row_get


@pytest.fixture
def mock_dbt():
    return MagicMock()


@pytest.fixture
def db(mock_dbt):
    return DBSchema(mock_dbt)


# ---------------------------------------------------------------------------
# Test data
# ---------------------------------------------------------------------------

SAMPLE_SCHEMATA = [
    {"schema_name": "space1"},
    {"schema_name": "space1.sales"},
    {"schema_name": "space2"},
    {"schema_name": "space2.finance"},
    {"schema_name": "space2.finance.q1"},
]

# Relations per schema path
SAMPLE_TABLES: dict[str, list[dict]] = {
    "space1": [
        {"table_name": "orders", "table_type": "TABLE"},
        {"table_name": "customers", "table_type": "TABLE"},
    ],
    "space1.sales": [
        {"table_name": "items", "table_type": "VIEW"},
    ],
    "space2": [
        {"table_name": "products", "table_type": "TABLE"},
    ],
    "space2.finance.q1": [
        {"table_name": "budget", "table_type": "TABLE"},
    ],
}


def make_side_effect(schemata=SAMPLE_SCHEMATA, tables=SAMPLE_TABLES):
    """Return an execute_sql side_effect that routes by SQL content."""
    def side_effect(sql: str):
        if "schemata" in sql.lower():
            return schemata
        m = re.search(r"table_schema = '([^']+)'", sql)
        if m:
            return tables.get(m.group(1), [])
        return []
    return side_effect


# ---------------------------------------------------------------------------
# _row_get helper
# ---------------------------------------------------------------------------

class TestRowGet:
    def test_lowercase_key(self):
        assert _row_get({"table_schema": "myschema"}, "table_schema") == "myschema"

    def test_uppercase_fallback(self):
        assert _row_get({"TABLE_SCHEMA": "myschema"}, "table_schema") == "myschema"

    def test_missing_returns_empty(self):
        assert _row_get({}, "table_schema") == ""


# ---------------------------------------------------------------------------
# get_objects — top level (databases)
# ---------------------------------------------------------------------------

class TestGetObjectsTopLevel:
    def test_returns_unique_top_level_schemas(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects()
        names = {r["name"] for r in result}
        assert names == {"space1", "space2"}
        assert all(r["resource_type"] == "schema" for r in result)

    def test_path_equals_name_at_top_level(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects()
        for r in result:
            assert r["path"] == r["name"]

    def test_no_relations_at_top_level(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects()
        assert all(r["resource_type"] == "schema" for r in result)


# ---------------------------------------------------------------------------
# get_objects — at a path
# ---------------------------------------------------------------------------

class TestGetObjectsAtPath:
    def test_returns_tables_in_schema(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1")
        relations = [r for r in result if r["resource_type"] != "schema"]
        names = {r["name"] for r in relations}
        assert names == {"orders", "customers"}

    def test_returns_immediate_subschemas(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1")
        schemas = [r for r in result if r["resource_type"] == "schema"]
        assert len(schemas) == 1
        assert schemas[0]["name"] == "sales"
        assert schemas[0]["path"] == "space1.sales"

    def test_deep_path_only_immediate_children(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space2")
        schemas = [r for r in result if r["resource_type"] == "schema"]
        assert len(schemas) == 1
        assert schemas[0]["name"] == "finance"

    def test_view_resource_type(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1.sales")
        views = [r for r in result if r["resource_type"] == "view"]
        assert any(r["name"] == "items" for r in views)

    def test_empty_schema_still_visible(self, db, mock_dbt):
        # space2.finance has sub-schemas but no direct tables — must still appear
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space2")
        names = {r["name"] for r in result}
        assert "finance" in names


# ---------------------------------------------------------------------------
# get_objects — resource_type filtering
# ---------------------------------------------------------------------------

class TestGetObjectsFiltering:
    def test_filter_schema_only_skips_tables_query(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1", resource_type="schema")
        assert all(r["resource_type"] == "schema" for r in result)
        # Only one execute_sql call (SCHEMATA); TABLES query is skipped
        calls = [c[0][0] for c in mock_dbt.execute_sql.call_args_list]
        assert all("schemata" in sql.lower() for sql in calls)

    def test_filter_table_only(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1", resource_type="table")
        assert all(r["resource_type"] == "table" for r in result)

    def test_filter_relation(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1", resource_type="relation")
        assert all(r["resource_type"] in ("table", "view") for r in result)

    def test_filter_view_only(self, db, mock_dbt):
        mock_dbt.execute_sql.side_effect = make_side_effect()
        result = db.get_objects(path="space1.sales", resource_type="view")
        assert result == [{"name": "items", "path": "space1.sales.items", "resource_type": "view"}]


# ---------------------------------------------------------------------------
# get_columns
# ---------------------------------------------------------------------------

class TestGetColumns:
    def test_returns_columns(self, db, mock_dbt):
        mock_dbt.execute_sql.return_value = [
            {"column_name": "id", "data_type": "INTEGER"},
            {"column_name": "name", "data_type": "VARCHAR"},
        ]
        result = db.get_columns("space1.sales.orders")
        assert result == [
            {"name": "id", "data_type": "INTEGER"},
            {"name": "name", "data_type": "VARCHAR"},
        ]

    def test_sql_filters_by_schema_and_table(self, db, mock_dbt):
        mock_dbt.execute_sql.return_value = []
        db.get_columns("myspace.myschema.my_table")
        sql = mock_dbt.execute_sql.call_args[0][0]
        assert "myspace.myschema" in sql
        assert "my_table" in sql

    def test_empty_schema_single_dot(self, db, mock_dbt):
        mock_dbt.execute_sql.return_value = []
        db.get_columns("schema.table")
        sql = mock_dbt.execute_sql.call_args[0][0]
        assert "schema" in sql
        assert "table" in sql
