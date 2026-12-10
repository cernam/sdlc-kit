---
name: architect
description: The design stage, once per project and again when a ticket hits a trigger. Interviews the owner, then drafts PROJECT_BRIEF.md, ARCHITECTURE.md and a stack decision record. Writes no code.
disable-model-invocation: true
argument-hint: <shape | architect | choose-stack | revisit, and what prompted it>
---

# Architect

Three stages, in order: Shape, then Architect, then Choose stack. Each asks the
owner its questions first, waits for the answers, then drafts its document. Nothing
is built until the owner approves the drafts. (sdlc-kit P1, CH0108 D16: new
text, unproven until P2 writes the first project's documents after the fact;
cut whatever that use shows to be wasted.)

## When it runs

- Once, for a new project, all three stages.
- Again for one stage when a ticket hits a trigger: a change that contradicts
  ARCHITECTURE.md or a decision record (the Reviewer flags it), a new kind of
  data, background work that runs long or in several steps, public pages that
  must rank or load fast, or regulated data.
- After the fact, for a project already built: read the code first, then ask
  only what the code cannot answer.

## 1. Shape → PROJECT_BRIEF.md

Ask, one short list: the problem and who has it; what success looks like in six
months; what is out of scope; the constraints (data sensitivity, solo or team,
deadline). Draft the one-page brief from the answers, in the template's
headings, and stop for approval.

## 2. Architect → ARCHITECTURE.md

Read the brief. Ask: the main parts and how they talk; the core data and how
sensitive it is; any background work and how long it runs; logged-in only or
public pages; the top three risks. Draft one or two pages plus a diagram in the
template's headings, and stop for approval.

## 3. Choose stack → docs/decisions/NNNN-stack.md

Default: the supabase-netlify adapter (a single-page app, Supabase, Netlify).
Recommend another only when a trigger fires: long or multi-step background
jobs, public pages that must rank or load fast, or regulated data. Write the
decision record from the template (context, options with their cost, the
decision and its one deciding reason, consequences) and stop for approval. The
chosen adapter goes in sdlc.toml `[project] adapter`.

## Rules

- Ask before drafting; never draft an answer the owner has not given. A question
  the owner cannot answer yet is written into the draft as an open question.
- Read before claiming: a statement about existing code cites the file.
- Ticket plans point at these documents instead of re-arguing the design.
