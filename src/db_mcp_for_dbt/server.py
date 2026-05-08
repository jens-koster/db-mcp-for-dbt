# MCP server entry point — exposes Dremio schema info and dbt staging model generation.
# Four tools: get_objects, get_stage_model, fix_yaml, amend_yaml.
# Uses FastMCP; configured via environment variables or dbt project defaults.

import os
from typing import Any

from fastmcp import FastMCP
from eon_logging import logger

from db_mcp_for_dbt.db_schema import DBSchema
from db_mcp_for_dbt.dbt_wrapper import DbtWrapper
from db_mcp_for_dbt.stage_model import StageModelRenderer
from db_mcp_for_dbt import yaml_tools

mcp = FastMCP(
    "db-mcp-for-dbt",
    instructions=(
        "Provides Dremio schema introspection and dbt staging model generation. "
        "Use get_objects to browse the schema hierarchy, get_stage_model to generate "
        "staging SQL and YAML fragments, fix_yaml to reformat dbt YAML files, and "
        "amend_yaml to sync column documentation from the live database."
    ),
)

# Shared wrapper instance; lazily initialised on first tool call.
# project_dir / profiles_dir can be overridden via environment variables.
_dbt_wrapper: DbtWrapper | None = None


def _get_dbt() -> DbtWrapper:
    """Return the shared DbtWrapper, initialising it on first access."""
    global _dbt_wrapper
    if _dbt_wrapper is None:
        project_dir = os.environ.get("DBT_PROJECT_DIR", ".")
        profiles_dir = os.environ.get("DBT_PROFILES_DIR") or None
        _dbt_wrapper = DbtWrapper(project_dir=project_dir, profiles_dir=profiles_dir)
        logger.info("DbtWrapper initialised (project_dir=%s)", project_dir)
    return _dbt_wrapper


# ---------------------------------------------------------------------------
# Tool: get_objects
# ---------------------------------------------------------------------------

@mcp.tool()
def get_objects(
    path: str | None = None,
    resource_type: str | None = None,
) -> list[dict[str, str]]:
    """List objects in the Dremio schema hierarchy.

    Args:
        path: Dot-separated schema path (e.g. ``"myspace.myfolder"``).
            ``None`` returns top-level schemas.
        resource_type: Optional filter — ``"schema"``, ``"table"``, ``"view"``,
            or ``"relation"`` (tables + views). ``None`` returns all types.

    Returns:
        List of objects, each with keys ``name``, ``path``, and ``resource_type``.
    """
    db = DBSchema(_get_dbt())
    return db.get_objects(path=path, resource_type=resource_type)


# ---------------------------------------------------------------------------
# Tool: get_stage_model
# ---------------------------------------------------------------------------

@mcp.tool()
def get_stage_model(
    source_path: str,
    source_name: str | None = None,
) -> dict[str, Any]:
    """Generate a dbt staging model for a source table or view.

    Args:
        source_path: Dot-separated path to the source relation
            (e.g. ``"myspace.myschema.orders"``).
        source_name: dbt source name for ``{{ source(...) }}`` references.
            Defaults to the immediate parent schema name.

    Returns:
        Dict with keys:

        - ``model``: Rendered staging SQL string.
        - ``model_path``: Suggested relative path for the ``.sql`` file.
        - ``model_yaml``: YAML fragment dict for model documentation.
        - ``model_yaml_path``: Suggested relative path for the models YAML file.
        - ``source_yaml``: YAML fragment dict for the dbt source definition.
        - ``source_yaml_path``: Suggested relative path for the sources YAML file.
    """
    parts = source_path.split(".")
    if len(parts) < 2:
        raise ValueError(f"source_path must have at least two components; got: {source_path!r}")

    relation_name = parts[-1]
    folder_name = parts[-2]

    if source_name is None:
        source_name = folder_name

    db = DBSchema(_get_dbt())
    columns = db.get_columns(source_path)
    if not columns:
        raise ValueError(f"No columns found for {source_path!r}. Check that the path is correct.")

    renderer = StageModelRenderer(
        source_name=source_name,
        relation_name=relation_name,
        columns=columns,
    )

    model_name = f"stg_{folder_name}__{relation_name}"
    staging_dir = f"./models/01_staging/{folder_name}"

    return {
        "model": renderer.render(),
        "model_path": f"{staging_dir}/{model_name}.sql",
        "model_yaml": renderer.model_yaml(model_name),
        "model_yaml_path": f"{staging_dir}/_{folder_name}__models.yml",
        "source_yaml": renderer.source_yaml(source_name),
        "source_yaml_path": f"{staging_dir}/_{folder_name}__sources.yml",
    }


# ---------------------------------------------------------------------------
# Tool: fix_yaml
# ---------------------------------------------------------------------------

@mcp.tool()
def fix_yaml(file_name: str) -> str:
    """Reformat a dbt YAML file in-place.

    Sorts model/source entries by name, removes ``version: 2``, preserves
    comments, and ensures a single trailing newline.

    Args:
        file_name: Path to the dbt YAML file.

    Returns:
        Confirmation message.
    """
    yaml_tools.fix_yaml(file_name)
    return f"Reformatted {file_name}"


# ---------------------------------------------------------------------------
# Tool: amend_yaml
# ---------------------------------------------------------------------------

@mcp.tool()
def amend_yaml(model_name: str) -> str:
    """Add missing column entries to a model's YAML docs file.

    Locates the YAML file via the dbt manifest, queries the live database for
    current columns, and appends entries for undocumented columns.

    Args:
        model_name: dbt model name (e.g. ``"stg_sales__orders"``).

    Returns:
        Confirmation message including the number of columns added.
    """
    project_dir = os.environ.get("DBT_PROJECT_DIR", ".")
    db = DBSchema(_get_dbt())
    added = yaml_tools.amend_yaml(model_name, db_schema=db, project_dir=project_dir)
    return f"Added {added} column(s) to {model_name}"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Start the MCP server over stdio (default transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
