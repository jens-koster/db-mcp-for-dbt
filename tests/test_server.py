# Tests for MCP server tool functions — patches the shared DbtWrapper.

import pytest
from unittest.mock import MagicMock, patch

import db_mcp_for_dbt.server as server_module
from db_mcp_for_dbt.server import get_objects, get_stage_model, fix_yaml, amend_yaml


@pytest.fixture(autouse=True)
def reset_dbt_wrapper():
    """Reset the module-level DbtWrapper singleton between tests."""
    original = server_module._dbt_wrapper
    server_module._dbt_wrapper = None
    yield
    server_module._dbt_wrapper = original


@pytest.fixture
def mock_dbt(monkeypatch):
    """Patch DbtWrapper constructor to return a mock."""
    mock = MagicMock()
    monkeypatch.setattr("db_mcp_for_dbt.server.DbtWrapper", lambda **kw: mock)
    return mock


# ---------------------------------------------------------------------------
# get_objects
# ---------------------------------------------------------------------------

class TestGetObjects:
    def test_delegates_to_db_schema(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [
            {"table_schema": "space1", "table_name": "orders", "table_type": "TABLE"},
        ]
        result = get_objects(path="space1", resource_type="table")
        assert len(result) == 1
        assert result[0]["name"] == "orders"

    def test_none_path_returns_schemas(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [
            {"table_schema": "space1", "table_name": "t", "table_type": "TABLE"},
        ]
        result = get_objects()
        assert result[0]["resource_type"] == "schema"


# ---------------------------------------------------------------------------
# get_stage_model
# ---------------------------------------------------------------------------

class TestGetStageModel:
    def test_returns_all_keys(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [
            {"column_name": "id", "data_type": "INTEGER"},
            {"column_name": "name", "data_type": "VARCHAR"},
        ]
        result = get_stage_model("myspace.mysource.orders")
        assert set(result.keys()) == {
            "model", "model_path", "model_yaml", "model_yaml_path",
            "source_yaml", "source_yaml_path",
        }

    def test_model_path_structure(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [{"column_name": "id", "data_type": "INT"}]
        result = get_stage_model("space.schema.tbl")
        assert result["model_path"] == "./models/01_staging/schema/stg_schema__tbl.sql"

    def test_default_source_name_is_folder(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [{"column_name": "id", "data_type": "INT"}]
        result = get_stage_model("space.schema.tbl")
        assert result["source_yaml"]["name"] == "schema"

    def test_explicit_source_name(self, mock_dbt):
        mock_dbt.execute_sql.return_value = [{"column_name": "id", "data_type": "INT"}]
        result = get_stage_model("space.schema.tbl", source_name="custom_source")
        assert result["source_yaml"]["name"] == "custom_source"

    def test_raises_for_single_part_path(self, mock_dbt):
        with pytest.raises(ValueError, match="at least two components"):
            get_stage_model("just_a_table")

    def test_raises_when_no_columns_found(self, mock_dbt):
        mock_dbt.execute_sql.return_value = []
        with pytest.raises(ValueError, match="No columns found"):
            get_stage_model("space.schema.ghost")


# ---------------------------------------------------------------------------
# fix_yaml (server wrapper)
# ---------------------------------------------------------------------------

class TestFixYaml:
    def test_calls_yaml_tools_fix(self, tmp_path, mock_dbt):
        import textwrap
        f = tmp_path / "models.yml"
        f.write_text(textwrap.dedent("""\
            models:
              - name: b
              - name: a
        """))
        result = fix_yaml(str(f))
        assert "Reformatted" in result

    def test_returns_confirmation(self, tmp_path, mock_dbt):
        f = tmp_path / "sources.yml"
        f.write_text("sources:\n  - name: x\n")
        result = fix_yaml(str(f))
        assert str(f) in result


# ---------------------------------------------------------------------------
# amend_yaml (server wrapper)
# ---------------------------------------------------------------------------

class TestAmendYaml:
    def test_returns_confirmation(self, tmp_path, mock_dbt, monkeypatch):
        monkeypatch.setenv("DBT_PROJECT_DIR", str(tmp_path))
        with patch("db_mcp_for_dbt.server.yaml_tools.amend_yaml", return_value=2) as mock_amend:
            result = amend_yaml("stg_sales__orders")
        assert "2" in result
        assert "stg_sales__orders" in result
        mock_amend.assert_called_once()
