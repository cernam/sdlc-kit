---
name: ticket
description: Turn an idea into a ticket and a plan file for the owner to approve. Writes no code.
disable-model-invocation: true
argument-hint: <the idea, in a sentence or two>
---

# Ticket and plan

The idea: $ARGUMENTS

Write no implementation code in this session step. The output is a ticket and
a plan that the owner approves or edits before anything is built.

## 1. Read before deciding

Read `CLAUDE.md`, then the parts of `docs/BACKLOG.md` that bear on this idea.
Check whether a ticket already covers it, and what it would block or be
blocked by. If the idea touches the interface, read the relevant section of
`docs/DESIGN-SYSTEM.md`.

## 2. The ticket

Fill in the template in `CLAUDE.md`, Working method, Before any code. It
lives there only; do not copy it here (CH0001). Get the ID with
`python3 tools/sync_backlog.py --next-id <TYPE> <AREA>`: it takes the highest
number in `docs/BACKLOG.md` plus one and stamps the time in Central. Fields
marked (defects) or (enhancements) are filled only for that type.

If you cannot write two concrete acceptance examples, say so and stop: the
idea is parked until it can be stated that precisely. If it depends on an
answer only a user can give, name the question and stop.

## 3. The plan

Write `docs/plans/ticket-<id>-plan.md` with the full ticket at the top, then:

1. The files and sections to be touched, and nothing else.
2. Any schema change as a migration draft. Data first: the SQL is written and
   reviewed before any interface work, and it is never run by an agent.
3. The ordered implementation steps.
4. Risks, including the code guardrails in the project's CLAUDE.md (the crash
   classes it names, such as declaration order).
5. The test decision under `tests/RUBRICS.md` Part 1, with the line you read
   quoted, and whether Parts 2 and 3 apply.
6. Whether any step edits a gate file or a governing document, which means an
   apply script that the owner runs.

## 4. Stop

Show the owner the ticket and the path of the plan, and wait for approval. Do not
add the ticket to `docs/BACKLOG.md` until the owner approves it, and do not record
anything in Open Brain.
