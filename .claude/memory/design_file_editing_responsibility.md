---
name: File editing responsibility split
description: MCP server returns data; Copilot writes files — except fix_yaml and amend_yaml
type: project
---

MCP server does NOT write files for `get_stage_model` and similar retrieval tools. It returns structured data (SQL text, YAML fragments, file paths) and lets Copilot handle file creation/editing.

Exceptions: `fix_yaml` and `amend_yaml` write files directly because they are mechanical transformations with precise rules where Copilot improvising would be wrong.

Split narrower tool methods where needed rather than combining retrieval and file I/O in one call.

**Why:** The server's value is database knowledge Copilot can't get itself. Copilot is already good at file editing and knows project context. Merging both concerns creates a second agent competing with Copilot rather than extending it. Keeps the server stateless and easier to test.

**How to apply:** When adding new tools, default to returning data. Only write files when the operation is a precise mechanical transformation (formatting, sorting, schema sync).
