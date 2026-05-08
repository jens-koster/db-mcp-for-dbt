# Tests for StageModelRenderer and the _to_snake_case helper.

import pytest

from db_mcp_for_dbt.stage_model import StageModelRenderer, _to_snake_case


# ---------------------------------------------------------------------------
# _to_snake_case
# ---------------------------------------------------------------------------

class TestToSnakeCase:
    @pytest.mark.parametrize("name, expected", [
        ("customer_name", "customer_name"),   # already snake_case
        ("CustomerName", "customer_name"),    # PascalCase
        ("customerName", "customer_name"),    # camelCase
        ("SalesID", "sales_id"),              # camelCase with acronym
        ("XMLParser", "xml_parser"),          # leading acronym
        ("SALE_DATE", "sale_date"),           # all caps with separator
        ("order__id", "order_id"),            # double underscore collapse
        ("  name  ", "name"),                 # leading/trailing spaces handled by strip
    ])
    def test_conversion(self, name, expected):
        assert _to_snake_case(name) == expected


# ---------------------------------------------------------------------------
# StageModelRenderer
# ---------------------------------------------------------------------------

COLUMNS = [
    {"name": "CustomerID", "data_type": "INTEGER"},
    {"name": "OrderDate", "data_type": "DATE"},
    {"name": "total_amount", "data_type": "DECIMAL"},
]


@pytest.fixture
def renderer():
    return StageModelRenderer(
        source_name="my_source",
        relation_name="orders",
        columns=COLUMNS,
    )


class TestRendererProperties:
    def test_source_columns(self, renderer):
        assert renderer.source_columns == ["CustomerID", "OrderDate", "total_amount"]

    def test_target_columns(self, renderer):
        assert renderer.target_columns == ["customer_id", "order_date", "total_amount"]


class TestRender:
    def test_contains_source_macro(self, renderer):
        sql = renderer.render()
        assert "{{ source('my_source', 'orders') }}" in sql

    def test_source_cte_lists_source_columns(self, renderer):
        sql = renderer.render()
        assert "CustomerID" in sql
        assert "OrderDate" in sql

    def test_renamed_cte_maps_all_columns(self, renderer):
        sql = renderer.render()
        assert "CustomerID as customer_id" in sql
        assert "OrderDate as order_date" in sql
        # always src as tgt, even when names match
        assert "total_amount as total_amount" in sql

    def test_final_cte_lists_target_columns(self, renderer):
        sql = renderer.render()
        # final CTE must name each target column explicitly
        assert "customer_id" in sql
        assert "order_date" in sql

    def test_cte_structure(self, renderer):
        sql = renderer.render()
        assert "with source as" in sql
        assert "renamed as" in sql
        assert "final as" in sql
        assert "select * from final" in sql

    def test_skeleton_mode_when_target_is_none(self):
        # When target_columns is None the template falls back to source_columns
        renderer = StageModelRenderer("s", "t", [{"name": "MyCol", "data_type": "INT"}])
        renderer._target_columns = None  # force skeleton mode
        sql = renderer.render()
        assert "MyCol as MyCol" in sql

    def test_single_column_no_trailing_comma(self):
        renderer = StageModelRenderer("s", "t", [{"name": "id", "data_type": "INT"}])
        sql = renderer.render()
        lines = [ln.strip() for ln in sql.splitlines()]
        # No line that is just a column reference should end with a comma
        for cte_col in ("id", "id as id"):
            col_lines = [ln for ln in lines if ln.startswith(cte_col)]
            for ln in col_lines:
                assert not ln.endswith(",")


class TestModelYaml:
    def test_structure(self, renderer):
        y = renderer.model_yaml("stg_my_source__orders")
        assert y["name"] == "stg_my_source__orders"
        assert isinstance(y["columns"], list)
        col_names = [c["name"] for c in y["columns"]]
        assert col_names == ["customer_id", "order_date", "total_amount"]

    def test_descriptions_empty(self, renderer):
        y = renderer.model_yaml("stg_s__t")
        for col in y["columns"]:
            assert col["description"] == ""


class TestSourceYaml:
    def test_structure(self, renderer):
        y = renderer.source_yaml("my_source")
        assert y["name"] == "my_source"
        assert len(y["tables"]) == 1
        assert y["tables"][0]["name"] == "orders"

    def test_source_columns_preserved_as_is(self, renderer):
        # Source YAML uses original (un-transformed) column names
        y = renderer.source_yaml("my_source")
        col_names = [c["name"] for c in y["tables"][0]["columns"]]
        assert col_names == ["CustomerID", "OrderDate", "total_amount"]
