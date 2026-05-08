# Tests for DbtWrapper — mocks all dbt internals at the boundary.

import json
import os
from unittest.mock import MagicMock, patch, mock_open

import pytest

from db_mcp_for_dbt.dbt_wrapper import DbtWrapper


@pytest.fixture
def wrapper(tmp_path):
    """DbtWrapper pointed at a temp project directory."""
    return DbtWrapper(project_dir=str(tmp_path), profiles_dir=str(tmp_path))


class TestExecuteSql:
    """execute_sql returns rows as list[dict]."""

    def test_returns_list_of_dicts(self, wrapper):
        mock_table = MagicMock()
        mock_table.column_names = ("id", "name")
        mock_table.__iter__ = MagicMock(return_value=iter([(1, "Alice"), (2, "Bob")]))

        mock_adapter = MagicMock()
        mock_adapter.execute.return_value = (MagicMock(), mock_table)
        mock_adapter.connection_named.return_value.__enter__ = MagicMock(return_value=None)
        mock_adapter.connection_named.return_value.__exit__ = MagicMock(return_value=False)

        with patch.object(wrapper, "_get_adapter", return_value=mock_adapter):
            rows = wrapper.execute_sql("select id, name from t")

        assert rows == [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]

    def test_empty_result(self, wrapper):
        mock_table = MagicMock()
        mock_table.column_names = ("x",)
        mock_table.__iter__ = MagicMock(return_value=iter([]))

        mock_adapter = MagicMock()
        mock_adapter.execute.return_value = (MagicMock(), mock_table)
        mock_adapter.connection_named.return_value.__enter__ = MagicMock(return_value=None)
        mock_adapter.connection_named.return_value.__exit__ = MagicMock(return_value=False)

        with patch.object(wrapper, "_get_adapter", return_value=mock_adapter):
            rows = wrapper.execute_sql("select x from empty")

        assert rows == []


class TestGetManifest:
    """get_manifest skips compile when manifest is fresh; caches in memory."""

    def _write_manifest(self, tmp_path, data=None):
        manifest_path = tmp_path / "target" / "manifest.json"
        manifest_path.parent.mkdir(exist_ok=True)
        manifest_path.write_text(json.dumps(data or {"nodes": {}, "sources": {}}))
        return manifest_path

    def test_compiles_when_no_manifest(self, wrapper, tmp_path):
        # No manifest.json exists → must compile
        mock_runner = MagicMock()
        manifest_path = tmp_path / "target" / "manifest.json"
        manifest_path.parent.mkdir()

        def write_manifest(*_args, **_kwargs):
            manifest_path.write_text(json.dumps({"nodes": {}}))

        mock_runner.invoke.side_effect = write_manifest
        with patch("db_mcp_for_dbt.dbt_wrapper.dbtRunner", return_value=mock_runner):
            wrapper.get_manifest()

        mock_runner.invoke.assert_called_once()

    def test_skips_compile_when_manifest_is_fresh(self, wrapper, tmp_path):
        # manifest.json exists and no source files are newer → skip compile
        self._write_manifest(tmp_path)
        mock_runner = MagicMock()
        with patch("db_mcp_for_dbt.dbt_wrapper.dbtRunner", return_value=mock_runner):
            result = wrapper.get_manifest()

        mock_runner.invoke.assert_not_called()
        assert result == {"nodes": {}, "sources": {}}

    def test_compiles_when_source_file_is_newer(self, wrapper, tmp_path):
        # A model file is newer than manifest.json → must compile
        manifest_path = self._write_manifest(tmp_path)

        models_dir = tmp_path / "models"
        models_dir.mkdir()
        model_file = models_dir / "my_model.sql"
        model_file.write_text("select 1")

        # Make model file newer than manifest
        future = manifest_path.stat().st_mtime + 10
        os.utime(model_file, (future, future))

        mock_runner = MagicMock()
        with patch("db_mcp_for_dbt.dbt_wrapper.dbtRunner", return_value=mock_runner):
            wrapper.get_manifest()

        mock_runner.invoke.assert_called_once()

    def test_caches_in_memory(self, wrapper, tmp_path):
        self._write_manifest(tmp_path)
        mock_runner = MagicMock()
        with patch("db_mcp_for_dbt.dbt_wrapper.dbtRunner", return_value=mock_runner):
            wrapper.get_manifest()
            wrapper.get_manifest()

        # Second call must not touch the filesystem or runner
        mock_runner.invoke.assert_not_called()
