# DbtWrapper — wraps dbt-core for DB connectivity.
# Handles profile resolution, adapter registration, SQL execution, and manifest compilation.
# Targets dbt-core >=1.8; internal dbt APIs are not guaranteed stable across versions.

import glob
import json
import multiprocessing
import os
from argparse import Namespace
from typing import Any

from dbt.adapters.factory import get_adapter, register_adapter
from dbt.cli.main import dbtRunner
from dbt.config.runtime import RuntimeConfig
from eon_logging import logger


class DbtWrapper:
    """Wraps dbt-core to provide DB connectivity without manual profile resolution.

    Uses dbt's internal adapter API to execute SQL and compile manifests,
    leveraging the project's existing profiles.yml configuration.

    Args:
        project_dir: Path to the dbt project root. Defaults to current directory.
        profiles_dir: Path to the directory containing profiles.yml.
            Defaults to ~/.dbt.
    """

    def __init__(self, project_dir: str = ".", profiles_dir: str | None = None) -> None:
        self._project_dir = os.path.abspath(project_dir)
        self._profiles_dir = profiles_dir or os.path.expanduser("~/.dbt")
        self._config: RuntimeConfig | None = None
        self._adapter = None
        self._manifest: dict | None = None

    def _get_config(self) -> RuntimeConfig:
        """Lazily initialize and return a RuntimeConfig from the dbt project."""
        if self._config is None:
            args = Namespace(
                project_dir=self._project_dir,
                profiles_dir=self._profiles_dir,
                profile=None,
                target=None,
                vars={},
                threads=1,
                single_threaded=True,
                quiet=True,
                no_print=True,
                send_anonymous_usage_stats=False,
            )
            self._config = RuntimeConfig.from_args(args)
            logger.debug("dbt RuntimeConfig loaded from %s", self._project_dir)
        return self._config

    def _get_adapter(self):
        """Lazily initialize and return the dbt adapter."""
        if self._adapter is None:
            config = self._get_config()
            mp_context = multiprocessing.get_context("spawn")
            register_adapter(config, mp_context)
            self._adapter = get_adapter(config)
            logger.debug("dbt adapter registered: %s", type(self._adapter).__name__)
        return self._adapter

    def get_connection(self):
        """Return an active DB connection via the dbt adapter.

        Returns:
            A dbt adapter connection object.
        """
        adapter = self._get_adapter()
        return adapter.acquire_connection("db-mcp-for-dbt")

    def execute_sql(self, sql: str) -> list[dict[str, Any]]:
        """Execute a SQL query and return results as a list of dicts.

        Args:
            sql: The SQL query to execute.

        Returns:
            A list of row dicts mapping column name to value.
        """
        adapter = self._get_adapter()
        logger.debug("Executing SQL: %.120s", sql.strip())
        with adapter.connection_named("db-mcp-for-dbt"):
            _, table = adapter.execute(sql, fetch=True)
        rows = [dict(zip(table.column_names, row)) for row in table]
        logger.debug("Query returned %d rows", len(rows))
        return rows

    def get_manifest(self) -> dict:
        """Return the parsed dbt manifest, compiling only when source files have changed.

        On first call, checks whether ``target/manifest.json`` is newer than all
        model/macro/config files. If so, loads it directly; otherwise runs
        ``dbt compile`` first. Subsequent in-process calls return the cached result.

        Returns:
            The parsed manifest as a dict.
        """
        if self._manifest is None:
            manifest_path = os.path.join(self._project_dir, "target", "manifest.json")
            if self._manifest_is_fresh(manifest_path):
                logger.info("Manifest up to date, loading from %s", manifest_path)
            else:
                logger.info("Compiling dbt project at %s", self._project_dir)
                runner = dbtRunner()
                runner.invoke([
                    "compile",
                    "--quiet",
                    "--project-dir", self._project_dir,
                    "--profiles-dir", self._profiles_dir,
                ])
            with open(manifest_path) as f:
                self._manifest = json.load(f)
            logger.info("Manifest loaded (%d nodes)", len(self._manifest.get("nodes", {})))
        return self._manifest

    def _manifest_is_fresh(self, manifest_path: str) -> bool:
        """Return True if manifest.json is newer than all project source files."""
        if not os.path.exists(manifest_path):
            return False
        manifest_mtime = os.path.getmtime(manifest_path)
        patterns = [
            "models/**/*.sql",
            "models/**/*.yml",
            "models/**/*.yaml",
            "macros/**/*.sql",
            "dbt_project.yml",
            "packages.yml",
        ]
        for pattern in patterns:
            for path in glob.glob(os.path.join(self._project_dir, pattern), recursive=True):
                if os.path.getmtime(path) > manifest_mtime:
                    logger.debug("Manifest stale: %s is newer", path)
                    return False
        return True
