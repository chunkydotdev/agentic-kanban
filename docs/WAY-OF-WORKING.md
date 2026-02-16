# Way of Working (Agentic Kanban)

## Core rules

1. Small vertical slices over big-bang plans.
2. No hidden work: if it matters, log it.
3. Every card needs executable tasks + evidence.
4. Block fast instead of faking progress.
5. Keep one source of truth (SQLite board).

## Two-lane execution

- **Lane A: feature shipping**
- **Lane B: PR/CI babysitting**

If Lane B gets noisy, timebox and return to shipping.

## Board contract

- `inbox`: captured, not triaged
- `qualify`: scored/aligned to goals
- `ready`: approved and unblocked
- `doing`: actively executed with evidence
- `review`: waiting for merge/validation
- `shipped`: done
- `blocked`: explicit blocker + owner

## DoD

A task is done only when:
- behavior works,
- evidence exists (logs/checks/commit),
- docs/state updated.
