# yaml_tools — implementations for the fix_yaml and amend_yaml MCP tools.
# Uses ruamel.yaml to preserve comments during in-place YAML transformations.
# fix_yaml: sorts, removes version key, normalises whitespace.
# amend_yaml: adds missing column entries discovered via live DB introspection.

import io
import os
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedSeq
from eon_logging import logger

from db_mcp_for_dbt.db_schema import DBSchema


def _make_yaml() -> YAML:
    """Return a configured ruamel.yaml instance that preserves comments."""
    y = YAML()
    y.preserve_quotes = True
    y.default_flow_style = False
    y.best_sequence_indent = 2
    y.best_map_flow_style = False
    return y


def _detect_kind(data: dict) -> str | None:
    """Auto-detect whether a dbt YAML file contains models or sources.

    Returns:
        ``"models"``, ``"sources"``, or ``None`` if neither key is present.
    """
    if "models" in data:
        return "models"
    if "sources" in data:
        return "sources"
    return None


def _sort_seq_by_name(seq: CommentedSeq) -> None:
    """Sort a ruamel CommentedSeq of dicts in-place by the ``name`` key.

    Sorting a CommentedSeq by reassignment loses comment data, so we rebuild
    the list contents while keeping the CommentedSeq object identity.
    """
    items = list(seq)
    items.sort(key=lambda item: (item.get("name") or "").lower())
    for i, item in enumerate(items):
        seq[i] = item


def _ensure_single_trailing_newline(path: str) -> None:
    """Guarantee the file ends with exactly one newline."""
    with open(path, "rb") as f:
        content = f.read()
    content = content.rstrip(b"\n") + b"\n"
    with open(path, "wb") as f:
        f.write(content)


def fix_yaml(file_path: str) -> None:
    """Reformat a dbt YAML file in-place.

    - Sorts model/source entries by name
    - Sorts tables within each source by name
    - Removes the ``version: 2`` key
    - Preserves inline and block comments
    - Ensures a single trailing newline

    Args:
        file_path: Path to the dbt YAML file to reformat.
    """
    yaml = _make_yaml()

    with open(file_path) as f:
        data = yaml.load(f)

    kind = _detect_kind(data)
    if kind is None:
        logger.warning("fix_yaml: no 'models' or 'sources' key found in %s — skipping", file_path)
        return

    # Remove version: 2 (dbt no longer requires it)
    data.pop("version", None)

    if kind == "models":
        _sort_seq_by_name(data["models"])
        logger.debug("fix_yaml: sorted %d models in %s", len(data["models"]), file_path)

    elif kind == "sources":
        _sort_seq_by_name(data["sources"])
        for source in data["sources"]:
            if source.get("tables"):
                _sort_seq_by_name(source["tables"])
        logger.debug("fix_yaml: sorted %d sources in %s", len(data["sources"]), file_path)

    with open(file_path, "w") as f:
        yaml.dump(data, f)

    _ensure_single_trailing_newline(file_path)
    logger.info("fix_yaml: reformatted %s", file_path)


def amend_yaml(model_name: str, db_schema: DBSchema, project_dir: str = ".") -> int:
    """Add missing column entries to a model's YAML docs file.

    Locates the model's YAML file via the dbt manifest, queries the live
    database for current columns, and appends entries for any columns not
    already documented.

    Args:
        model_name: The dbt model name (without schema prefix), e.g.
            ``"stg_sales__orders"``.
        db_schema: An initialised DBSchema instance for live column queries.
        project_dir: Path to the dbt project root. Defaults to current directory.

    Returns:
        The number of column entries added.
    """
    manifest = db_schema._dbt.get_manifest()
    yaml_path, relation_path = _find_model_in_manifest(model_name, manifest, project_dir)

    yaml = _make_yaml()
    with open(yaml_path) as f:
        data = yaml.load(f)

    # Find the model entry in the YAML
    model_entry = _find_model_entry(data, model_name)
    if model_entry is None:
        raise ValueError(f"Model '{model_name}' not found in {yaml_path}")

    # Get live columns from the database
    live_columns = db_schema.get_columns(relation_path)
    live_names = {c["name"].lower() for c in live_columns}

    # Determine which columns are already documented
    existing = model_entry.setdefault("columns", [])
    existing_names = {c.get("name", "").lower() for c in existing}

    added = 0
    for col in live_columns:
        if col["name"].lower() not in existing_names:
            existing.append({"name": col["name"].lower(), "description": ""})
            added += 1

    if added:
        with open(yaml_path, "w") as f:
            yaml.dump(data, f)
        _ensure_single_trailing_newline(yaml_path)
        logger.info("amend_yaml: added %d column(s) to %s in %s", added, model_name, yaml_path)
    else:
        logger.info("amend_yaml: no missing columns for %s", model_name)

    return added


def _find_model_in_manifest(
    model_name: str, manifest: dict, project_dir: str
) -> tuple[str, str]:
    """Locate the YAML docs file and DB relation path for a model from the manifest.

    Args:
        model_name: dbt model name.
        manifest: Parsed dbt manifest dict.
        project_dir: dbt project root directory.

    Returns:
        Tuple of (yaml_file_path, relation_dot_path).

    Raises:
        ValueError: If the model is not found in the manifest.
    """
    nodes = manifest.get("nodes", {})
    for node_id, node in nodes.items():
        if node.get("resource_type") == "model" and node.get("name") == model_name:
            # patch_path is like "project://models/01_staging/schema/_schema__models.yml"
            patch_path: str = node.get("patch_path", "")
            if not patch_path:
                raise ValueError(f"No patch_path in manifest for model '{model_name}'")
            # Strip the "project://" prefix that dbt uses
            rel_path = patch_path.split("://", 1)[-1]
            yaml_path = os.path.join(project_dir, rel_path)

            # Build relation path from schema + alias/name
            schema = node.get("schema", "")
            alias = node.get("alias") or node.get("name", model_name)
            relation_path = f"{schema}.{alias}" if schema else alias

            return yaml_path, relation_path

    raise ValueError(f"Model '{model_name}' not found in manifest")


def _find_model_entry(data: dict, model_name: str) -> dict | None:
    """Find the model entry dict inside a parsed YAML models file.

    Args:
        data: Parsed ruamel.yaml document.
        model_name: dbt model name to search for.

    Returns:
        The model entry dict, or ``None`` if not found.
    """
    for entry in data.get("models", []):
        if entry.get("name") == model_name:
            return entry
    return None
