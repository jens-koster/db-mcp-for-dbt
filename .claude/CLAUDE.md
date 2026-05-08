# db-mcp-for-dbt

MCP server (future CLI) exposing Dremio schema info and dbt staging model generation to GitHub Copilot. End users are analytics engineers.

Dremio schemas are treated like any other database but schema names can contain dots. The dbt naming convention is used: top-level schema = **database**, tables/views = **relations**. If a relation is directly under the top-level schema, schema = `None`; dbt configs use `"no_schema"` as a substitute when a value is required.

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

Lists immediate children at the given path level.

- `path`: dot-separated (e.g. `database.schema`); `None` = top-level databases
- `resource_type`: `None` = all; `schema` = sub-schemas only; `table` = tables; `view` = views; `relation` = tables+views

Implementation: issues two queries — `INFORMATION_SCHEMA.SCHEMATA` for sub-schemas (so empty schemas are visible), `INFORMATION_SCHEMA.TABLES WHERE table_schema = path` for relations. Python extracts only immediate children from schemata results.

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

Jinja context: `source_name`, `relation_name`, `source_columns` (names in source), `target_columns` (snake_case names for dbt model; `None` = skeleton mode, use source names). Template structure:
- `source` CTE: explicit `SELECT source_columns FROM {{ source(...) }}`
- `renamed` CTE: `source_col as target_col` for every column (always, even when names match)
- `final` CTE: explicit `SELECT target_columns FROM renamed`
- query: `select * from final`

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
- `get_manifest()`: returns compiled dbt manifest (two-level cache: mtime staleness check skips `dbt compile` when `target/manifest.json` is newer than all model/macro/config files; in-memory cache avoids re-reading within a server session)

### `DBSchema`

Schema introspection. Uses a `DbtWrapper` instance for all DB calls.

- `get_objects(path, resource_type)`: implements the `get_objects` tool
- `get_columns(relation)`: returns column names and data types

### `StageModelRenderer`

Renders staging model SQL from a Jinja template. `__init__(source_name, relation_name, columns)`. Computes snake_case `target_columns` from source column names. Passes `source_columns` and `target_columns` to the template; `zip` is added to the Jinja environment so the template can pair them. If `target_columns` is `None` the template falls back to `source_columns` (skeleton mode).

## Memory

Stored in `.claude/memory/` (`/Users/j66005/src/db-mcp-for-dbt/.claude/memory/`), index at `.claude/memory/MEMORY.md`. Use this location instead of the default `~/.claude/projects/…/memory/`.
