---
name: Design decisions — 2026-05-08 session
description: Schema naming convention, get_objects dual-query, manifest caching, stage model template structure
type: project
---

## Schema naming convention — use dbt model (database / schema / relation)

Dremio schemas are treated like any other database; the dot-separated path maps directly to dbt's `database.schema.relation` triplet. Top-level schema = **database**, tables/views = **relations**. If a relation sits directly under the top-level schema with no intermediate folder, `schema = None`. When a non-null value is required in dbt config, substitute `"no_schema"`.

**Why:** The old Dremio-specific metaphor ("schemas all the way down") was over-engineered. The dbt triplet is what the target audience (analytics engineers) already thinks in.

**How to apply:** Use "database", "schema", "relation" consistently in code, docs, and tool parameters. Wherever dbt requires a schema string and there is none, use `"no_schema"`.

---

## get_objects — two INFORMATION_SCHEMA queries, not one

`get_objects` issues two separate queries:
1. `SELECT schema_name FROM information_schema.schemata` — for sub-schemas (Python extracts immediate children)
2. `SELECT table_name, table_type FROM information_schema."TABLES" WHERE table_schema = '<path>'` — for relations at the exact path

**Why:** Deriving sub-schemas by scanning `table_schema` values in TABLES misses schemas that exist but contain no tables. Using SCHEMATA is correct and simpler.

**How to apply:** Never try to infer sub-schemas from the TABLES query. When `resource_type="schema"`, skip the TABLES query entirely (and vice versa).

---

## Manifest caching — mtime staleness check + in-memory

`DbtWrapper.get_manifest()` uses two cache layers:
1. **Disk**: compare `target/manifest.json` mtime against all `models/**/*.sql`, `models/**/*.yml`, `macros/**/*.sql`, `dbt_project.yml`, `packages.yml`. If manifest is newer, load it directly — skip `dbt compile`.
2. **Memory**: parsed manifest stored on the `DbtWrapper` instance; in-memory cache survives for the whole server session.

The MCP server runs as a persistent stdio subprocess for the lifetime of the VS Code session (hours), so the in-memory cache is effectively session-scoped.

**Why:** `dbt compile` is expensive (seconds). Most Copilot tool calls happen without any model files having changed. The mtime check is microseconds.

**How to apply:** Never force a compile unconditionally. If adding a manifest-invalidation feature (e.g. a `refresh` tool), clear `self._manifest = None` — the mtime check will handle whether a recompile is actually needed.

---

## Stage model template — four explicit CTEs, two separate column lists

Template structure (`stage_model.sql.j2`):
- `source` CTE: `SELECT <source_columns> FROM {{ source(...) }}` — explicit column names, not `SELECT *`
- `renamed` CTE: `source_col as target_col` for **every** column, always — even when names are identical
- `final` CTE: `SELECT <target_columns> FROM renamed` — explicit target column names
- Query: `select * from final`

Renderer passes two lists to the template: `source_columns` and `target_columns`. `zip` is registered as a Jinja global. When `target_columns` is `None`, the template falls back to `source_columns` on both sides (skeleton mode — lets user edit renaming manually).

**Why:** Separate lists make the source→target mapping explicit and auditable in the SQL. Always including `as` in renamed (even for identity mappings) keeps the CTE consistent and easy to edit. Explicit final column list makes it clear what the model exposes.

**How to apply:** Do not pre-compute `"src as tgt"` strings in Python before passing to the template — that belongs in the template. Pass raw lists and let Jinja pair them.
