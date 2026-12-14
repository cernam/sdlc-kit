# Golden outputs (CH0108 D19)

A golden file is what a command printed once; a test fails when the output
changes. Two kinds live here.

**Fixture goldens** (`fixture.*`): the engines run on `tests/fixture-project`,
checked on every test run by `tests/test_goldens.py`. Change one on purpose
with `uv run python -m tests.update_goldens` and put its diff in the handoff.

**Smart CRM goldens** (`smart-crm.*`; since CH0122 the draft URL in each carries an
example deploy id and site name in place of Smart CRM's own): Smart CRM's own `pre_promote.py` and the
kit's, with `tests/reference/smart-crm.sdlc.toml`, printed the same lines,
word for word, at P1 step 14. Not run in CI (no app there); they are P2's
proof: after Smart CRM switches to the kit, its state report must match them
line for line, the only expected differences being the two files flagged as
untracked here, which exist only in the copy they were taken in.

| File | Command | Taken |
|---|---|---|
| `smart-crm.pre_promote.txt` | `pre_promote.py` | smart-crm cc0fa1d, Dec 10 2026, 83 lines |
| `smart-crm.pre_promote.quiet-json.txt` | `pre_promote.py --quiet --json` | smart-crm cc0fa1d, Dec 10 2026, 70 lines |

Taken in a copy of `~/Workspace/smart-crm` with the reference config placed as
`sdlc.toml`; that file and the uncommitted CH0108 plan are the two untracked
files section 4 flags.
