---
name: Record design and architectural decisions
description: Always save design/architectural decisions as memories, including the rationale behind them
type: feedback
---

Always record design and architectural decisions as project or feedback memories, capturing not just what was decided but why.

**Why:** The user wants a persistent record of intent so that future conversations can understand the reasoning behind choices — not just the current state of the code.

**How to apply:** Whenever a non-trivial design or architectural choice is made (data model shape, class hierarchy, technology selection, pattern choice, tradeoff accepted), write a memory entry in `.claude/memory/` documenting the decision and its rationale before moving on.
