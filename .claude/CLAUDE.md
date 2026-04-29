# db-mcp-for-dbt

MCP server (future CLI) exposing Dremio schema info and dbt staging model generation to GitHub Copilot. End users are analytics engineers.

Dremio has no traditional databases — only schemas (nested to any depth), tables, and views.

> If scope grows to unrelated concerns, consider splitting into multiple MCP servers.

## Tech Stack

- MCP: `fastmcp`
- DB connectivity: `dbt-core` via `DbtWrapper`; database adapter (e.g. `dbt-dremio`) is user's responsibility
- CLI (design deferred): `typer`
- Templating: `jinja2`
- YAML editing: `ruamel.yaml`

## Design Principles

- Tools return structured data; Copilot handles file writing.
- Exception: `fix_yaml` and `amend_yaml` write files directly (mechanical transformations with precise rules).
- Prefer narrow focused tools over combining retrieval and file I/O.

## Typical Workflows

1. Browse with `get_objects` → pick table → `get_stage_model`
2. Paste relation path from DB UI → `get_stage_model`
3. Whole schema: Copilot calls `get_objects`, loops `get_stage_model` per table

## MCP Tools

### `get_objects(path=None, resource_type=None)`

Lists objects in the Dremio hierarchy.

- `path`: dot-separated (e.g. `schema.subschema`); `None` = root
- `resource_type`: `None` = all; `schema` = folders only; `table` = tables; `view` = views; `relation` = tables+views

### `get_stage_model(source_path, source_name=None)`

Returns a dict with everything needed to create a dbt staging model.

- `source_path`: dot-separated path to source table/view
- `source_name`: dbt source name; defaults to immediate parent schema name

Return dict keys:
- `model`: rendered stage SQL
- `model_path`: `./models/01_staging/<folder_name>/stg_<folder_name>__<relation_name>.sql`
- `model_yaml`: YAML fragment for model docs (format TBD: string or dict)
- `model_yaml_path`: `./models/01_staging/<folder_name>/_<folder_name>__models.yml`
- `source_yaml`: YAML fragment for dbt source def (format TBD)
- `source_yaml_path`: `./models/01_staging/<folder_name>/_<folder_name>__sources.yml`

`folder_name` = immediate parent schema of the source table.

Jinja context: `source_name`, `relation_name`, `source_columns` (names in source), `target_columns` (renamed for dbt model). Template produces `source_col as target_col` pairs.

### `fix_yaml(file_name)`

Reformats a dbt YAML file in place. Auto-detects models vs sources by file name and root YAML element.

Models: sort entries by name, preserve comments with model, empty line between models, single trailing newline, remove `version: 2`.

Sources: sort sources by name, sort tables within each source, preserve comments, empty line between sources, single trailing newline, remove `version: 2`.

### `amend_yaml(model_name)`

Adds missing column entries to a model's YAML docs.

1. Locate YAML file via dbt manifest
2. Query live DB for columns via `DBSchema.get_columns`
3. Add entries for missing columns

> Behavior for existing column entries (preserve vs. update data type) is TBD.

## Classes

### `DbtWrapper`

Wraps `dbt-core` for DB connectivity using internal dbt APIs (not guaranteed stable) to avoid manual profiles resolution.

- `get_connection()`: returns DB connection
- `execute_sql(sql: str)`: executes SQL, returns results in a suitable row format
- `get_manifest()`: compiles and caches dbt manifest (singleton)

### `DBSchema`

Schema introspection. Uses a `DbtWrapper` instance for all DB calls.

- `get_objects(path, resource_type)`: implements the `get_objects` tool
- `get_columns(relation)`: returns column names and data types

### `StageModelRenderer`

Renders staging model SQL from a Jinja template. `__init__(database, schema, relation)` — caller parses these from `source_path`. Populates Jinja context and renders SQL.

## Memory

Stored in `.claude/memory/` (`/Users/j66005/src/db-mcp-for-dbt/.claude/memory/`), index at `.claude/memory/MEMORY.md`. Use this location instead of the default `~/.claude/projects/…/memory/`.
