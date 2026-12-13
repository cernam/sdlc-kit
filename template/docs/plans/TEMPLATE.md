# <ID>: <one-line title>

Written <date> against dev at <commit>. Copy this file to
`docs/plans/ticket-<ID>-plan.md` and fill it in; the ticket template and the ID
rule are in CLAUDE.kit.md, Before any code.

    <the ticket block, every field from CLAUDE.kit.md>

## Intent

One paragraph: what this changes for the user, and why now.

## Spec

What is built, the files it touches and nothing else, any schema change as a
migration draft, and the test decision under RUBRICS.md Part 1 with the line
quoted. Point at ARCHITECTURE.md and docs/decisions/ instead of re-arguing them.

## Plan

- [ ] 1. <Owner> approves this plan (and the coaching, if the coach runs).
- [ ] 2. <the first step>
- [ ] 3. Review: <how the work is checked against its sources>
- [ ] 4. `.sdlc-kit/plugin/bin/sdlc ship <ID>`
- [ ] 5. `.sdlc-kit/plugin/bin/sdlc promote`

### Risks

1. **<what could go wrong>** <how the plan stops it>

## CHECKPOINTS

Written before the ship, which refuses a plan without it (CLAUDE.kit.md, CHECKPOINTS):
at least three distinct `<path>:<line>` references, each with the quoted sentence it
rests on, on its own line below it, found within two lines of the line cited.

    CHECKPOINTS
      <path>:<line>   <test decision>
                      "<the sentence, quoted from the file>"

## Commit subject

<ID> <one paragraph, beginning with the ID>

## Shipped rows

- <ID> | <one line, no other pipes>

## Follow-ups

none
