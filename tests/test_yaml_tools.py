# Tests for yaml_tools — mocks filesystem and DBSchema at the boundary.

import json
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from ruamel.yaml import YAML

from db_mcp_for_dbt.yaml_tools import (
    fix_yaml,
    amend_yaml,
    _detect_kind,
    _find_model_entry,
)


def _load(path: str) -> dict:
    y = YAML()
    with open(path) as f:
        return y.load(f)


# ---------------------------------------------------------------------------
# fix_yaml — models file
# ---------------------------------------------------------------------------

MODELS_YAML = textwrap.dedent("""\
    version: 2
    models:
      - name: stg_z__table
        description: "last"
      - name: stg_a__table
        description: "first"
      - name: stg_m__table
        description: "middle"
""")


class TestFixYamlModels:
    def test_sorts_by_name(self, tmp_path):
        f = tmp_path / "models.yml"
        f.write_text(MODELS_YAML)
        fix_yaml(str(f))
        data = _load(str(f))
        names = [m["name"] for m in data["models"]]
        assert names == sorted(names, key=str.lower)

    def test_removes_version_key(self, tmp_path):
        f = tmp_path / "models.yml"
        f.write_text(MODELS_YAML)
        fix_yaml(str(f))
        data = _load(str(f))
        assert "version" not in data

    def test_single_trailing_newline(self, tmp_path):
        f = tmp_path / "models.yml"
        f.write_text(MODELS_YAML)
        fix_yaml(str(f))
        content = f.read_bytes()
        assert content.endswith(b"\n")
        assert not content.endswith(b"\n\n")


# ---------------------------------------------------------------------------
# fix_yaml — sources file
# ---------------------------------------------------------------------------

SOURCES_YAML = textwrap.dedent("""\
    version: 2
    sources:
      - name: zebra_source
        tables:
          - name: zzz_table
          - name: aaa_table
      - name: alpha_source
        tables:
          - name: beta_table
""")


class TestFixYamlSources:
    def test_sorts_sources_by_name(self, tmp_path):
        f = tmp_path / "sources.yml"
        f.write_text(SOURCES_YAML)
        fix_yaml(str(f))
        data = _load(str(f))
        names = [s["name"] for s in data["sources"]]
        assert names == sorted(names, key=str.lower)

    def test_sorts_tables_within_source(self, tmp_path):
        f = tmp_path / "sources.yml"
        f.write_text(SOURCES_YAML)
        fix_yaml(str(f))
        data = _load(str(f))
        zebra = next(s for s in data["sources"] if s["name"] == "zebra_source")
        table_names = [t["name"] for t in zebra["tables"]]
        assert table_names == sorted(table_names, key=str.lower)

    def test_removes_version_key(self, tmp_path):
        f = tmp_path / "sources.yml"
        f.write_text(SOURCES_YAML)
        fix_yaml(str(f))
        data = _load(str(f))
        assert "version" not in data


# ---------------------------------------------------------------------------
# fix_yaml — unknown file
# ---------------------------------------------------------------------------

class TestFixYamlUnknownFile:
    def test_skips_unknown_file(self, tmp_path):
        f = tmp_path / "other.yml"
        f.write_text("foo: bar\n")
        fix_yaml(str(f))  # should not raise
        data = _load(str(f))
        assert data == {"foo": "bar"}


# ---------------------------------------------------------------------------
# amend_yaml
# ---------------------------------------------------------------------------

MANIFEST = {
    "nodes": {
        "model.my_project.stg_sales__orders": {
            "resource_type": "model",
            "name": "stg_sales__orders",
            "patch_path": "my_project://models/01_staging/sales/_sales__models.yml",
            "schema": "dev.stg",
            "alias": "stg_sales__orders",
        }
    }
}

EXISTING_MODELS_YAML = textwrap.dedent("""\
    models:
      - name: stg_sales__orders
        description: ""
        columns:
          - name: order_id
            description: ""
""")


class TestAmendYaml:
    def _setup(self, tmp_path):
        """Write manifest and models YAML; return paths."""
        models_dir = tmp_path / "models" / "01_staging" / "sales"
        models_dir.mkdir(parents=True)
        yaml_path = models_dir / "_sales__models.yml"
        yaml_path.write_text(EXISTING_MODELS_YAML)

        target_dir = tmp_path / "target"
        target_dir.mkdir()
        (target_dir / "manifest.json").write_text(json.dumps(MANIFEST))

        return yaml_path

    def test_adds_missing_columns(self, tmp_path):
        yaml_path = self._setup(tmp_path)

        mock_dbt = MagicMock()
        mock_dbt.get_manifest.return_value = MANIFEST
        db = MagicMock()
        db._dbt = mock_dbt
        db.get_columns.return_value = [
            {"name": "order_id", "data_type": "INTEGER"},
            {"name": "customer_id", "data_type": "INTEGER"},  # new column
            {"name": "order_date", "data_type": "DATE"},       # new column
        ]

        added = amend_yaml(
            "stg_sales__orders",
            db_schema=db,
            project_dir=str(tmp_path),
        )

        assert added == 2
        data = _load(str(yaml_path))
        col_names = {c["name"] for c in data["models"][0]["columns"]}
        assert "order_id" in col_names
        assert "customer_id" in col_names
        assert "order_date" in col_names

    def test_no_change_when_columns_match(self, tmp_path):
        yaml_path = self._setup(tmp_path)

        mock_dbt = MagicMock()
        mock_dbt.get_manifest.return_value = MANIFEST
        db = MagicMock()
        db._dbt = mock_dbt
        db.get_columns.return_value = [
            {"name": "order_id", "data_type": "INTEGER"},
        ]

        added = amend_yaml(
            "stg_sales__orders",
            db_schema=db,
            project_dir=str(tmp_path),
        )

        assert added == 0

    def test_raises_for_unknown_model(self, tmp_path):
        mock_dbt = MagicMock()
        mock_dbt.get_manifest.return_value = {"nodes": {}}
        db = MagicMock()
        db._dbt = mock_dbt

        with pytest.raises(ValueError, match="not found in manifest"):
            amend_yaml("nonexistent_model", db_schema=db, project_dir=str(tmp_path))

    def test_raises_when_model_entry_missing_from_yaml(self, tmp_path):
        """Model is in manifest but the YAML file has no matching entry."""
        models_dir = tmp_path / "models" / "01_staging" / "sales"
        models_dir.mkdir(parents=True)
        yaml_path = models_dir / "_sales__models.yml"
        yaml_path.write_text("models:\n  - name: other_model\n")

        mock_dbt = MagicMock()
        mock_dbt.get_manifest.return_value = MANIFEST
        db = MagicMock()
        db._dbt = mock_dbt

        with pytest.raises(ValueError, match="not found in"):
            amend_yaml("stg_sales__orders", db_schema=db, project_dir=str(tmp_path))

    def test_raises_when_manifest_node_has_no_patch_path(self, tmp_path):
        """Model is in manifest but has an empty patch_path."""
        manifest_no_patch = {
            "nodes": {
                "model.proj.stg_sales__orders": {
                    "resource_type": "model",
                    "name": "stg_sales__orders",
                    "patch_path": "",
                    "schema": "dev",
                }
            }
        }
        mock_dbt = MagicMock()
        mock_dbt.get_manifest.return_value = manifest_no_patch
        db = MagicMock()
        db._dbt = mock_dbt

        with pytest.raises(ValueError, match="No patch_path"):
            amend_yaml("stg_sales__orders", db_schema=db, project_dir=str(tmp_path))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

class TestDetectKind:
    def test_models(self):
        assert _detect_kind({"models": []}) == "models"

    def test_sources(self):
        assert _detect_kind({"sources": []}) == "sources"

    def test_unknown(self):
        assert _detect_kind({"foo": "bar"}) is None


class TestFindModelEntry:
    def test_finds_model(self):
        data = {"models": [{"name": "a"}, {"name": "b"}]}
        assert _find_model_entry(data, "b") == {"name": "b"}

    def test_returns_none_when_missing(self):
        data = {"models": [{"name": "a"}]}
        assert _find_model_entry(data, "z") is None
