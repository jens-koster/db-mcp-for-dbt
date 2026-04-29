---
name: Pending design decisions
description: Design questions that have been deferred and need resolution
type: project
---

## CLI command design

Design the Typer CLI commands once the MCP server is more mature.

**Why:** Deferred during CLAUDE.md clarification session (2026-04-29). MCP tools come first; CLI is a secondary interface.

**How to apply:** Don't invest in CLI structure yet. When the time comes, map MCP tools to CLI commands and decide on flags/args.

---

## amend_yaml — handling of existing column entries

When `amend_yaml` finds a column that already has a YAML entry, should it leave it untouched or also update the data type if it has changed in the source?

**Why:** Deferred during CLAUDE.md clarification session (2026-04-29). Core behavior (add missing columns via live DB query) is clear; update behavior is not.

**How to apply:** Raise this when implementing `amend_yaml` and record the decision here once made.

---

## get_stage_model — return format of yaml fields

`model_yaml` and `source_yaml` in the return dict of `get_stage_model` — should these be raw YAML strings or parsed Python objects (e.g. dicts)?

**Why:** Deferred during CLAUDE.md clarification session (2026-04-29). Return type is currently a plain dict; yaml field format left open.

**How to apply:** Raise this when implementing or consuming `get_stage_model`, and record the decision here once made.
