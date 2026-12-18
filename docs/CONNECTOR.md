# MCP connector — climb-agent from the user's own LLM (A340)

The user adds one URL to Claude, signs in with their climb-agent account, and can ask "what do I train today?",
"move tomorrow to Thursday", "skip tonight". The app stays the place where sessions are done. **v0 is for Daniele only**
(allowlist) and **off by default**.

Brief: `docs/briefs/A340_mcp_connector.md` · Evidence behind every choice: `docs/audit/A340_phase1_analysis.md`.

## Contract

An external LLM can only **trigger operations on the user's own plan that the app's API already offers**: read it; move,
skip, restore or add a session; fix a grade or a note. The connector never writes plan content, never calls a model on our
side, never reaches anything outside its list. "No LLM touches the plan" stays true.

## How a call travels

```
Claude ── OAuth access token ──► /mcp ─► gate ─► MCP SDK ─► tool ─► Runtime ─► InternalApi ─► the app's own routes
                                 server.py       (bearer, scope)   who, limit,   in-process     (subscription, validation,
                                                                   one at a time  ASGI call      write lock, engine)
```

| File (`backend/connector/`) | What it holds |
|---|---|
| `server.py` | the routes, start/stop inside the app's lifespan, `Runtime` (allowed methods, rate limit, who, one call at a time per user, one log line) |
| `config.py` | environment variables; `MCP_ENABLED` and the allowlist are read at every request |
| `auth.py` | access-token verifier; `find_user` (lookup only, never creates an account) |
| `internal.py` | `OPS`, the closed list of operations, and the in-process call |
| `context.py` | the only two reads without a route: places/pause/names, and the athlete block of the in-app coach |
| `plan.py` | checks shared by the tools: dates, week of a date, target session, free slot, preview code |
| `tools_read.py`, `tools_write.py` | the ten tools |
| `projections.py` | compact answers, at most 6 000 characters |
| `limits.py`, `instructions.py`, `errors.py` | calls per user; what the model reads first; the refusal type |

The identity of the in-process call is a Python object under an ASGI scope key (`backend/api/internal_identity.py`), read
first by `deps.get_user_id`. The server builds the scope, so no HTTP request can carry it: there is no secret header.

## Tools

| Read | What it returns |
|---|---|
| `get_athlete_context` | position in the cycle, maxima, training loads, key sessions, recovery limits, bodyweight, grades, active limitations, last 7 days |
| `get_week` | one week (−4…+2): sessions with `slot` and `session_ref`, outdoor days, key sessions, warnings |
| `get_session` | exercises in order (`position`), dose, load or grade, rest, note; what was done |
| `get_history` | up to 28 days: done, skipped, missed, load, how it felt, outdoor days |
| `suggest_sessions` | what can be added on a day of this week, the places whose equipment fits, free slots, recovery limits of the day |

| Write | Limits |
|---|---|
| `move_session` | same week, free slot |
| `skip_session` | says if the engine puts a key session back on another day |
| `restore_session` | also takes away the copies the skip had added; says where one is when it was moved or edited |
| `add_session` | this week; only what `suggest_sessions` offers for that place. Removing it is done in the app |
| `edit_exercise` | grade or note of one exercise; not on custom sessions |

**Two calls per change.** `dry_run=true` (default) runs the app's own dry run and returns what would change with a
`preview_code`. `dry_run=false` repeats read → checks → dry run and writes only if the code is the same: same request, same
plan version, same effects. When the engine would add a copy of a skipped key session, the preview shows the week with that copy
(`after_auto`), and "a key session is lost" is read from the engine's count before and after. `base_revision` lets the app refuse (409) if the plan moves in between. Nothing is retried.

A move and an add also say the **recovery limits** of the day the session lands on (the engine's guards, `context.day_limits`):
the app's own answer does not.

**The past is protected here, not in the engine.** `/events`, quick-add and edit-exercise accept a past day, and a skip or a
restore on a done session (the app never sends them). `plan.py` refuses them first. A new write tool must go through
`tools_write._run`.

## Access

- **REST accepts session tokens only, `/mcp` accepts OAuth access tokens only** (audience = `MCP_PUBLIC_URL`, scope
  `profile`). No token is valid on both sides (S1).
- Unknown login → tool error, no account created. Not in the allowlist → tool error.
- Clerk's keys unreachable → 503, never 401 (a 401 makes the client drop its tokens).
- Bodies over 16 KB → 413: deeply nested JSON blocks the event loop while the SDK rejects it (22 s at 256 KB, measured).
- Only the methods a tools server needs (`server.py::_METHODS`); calls the SDK refuses are counted and logged like the others.
- An access token lives up to 24 h and cannot be revoked. The immediate switch is ours: `MCP_ENABLED` or the allowlist.

Variables and Clerk settings: `docs/DEPLOYMENT.md` → *MCP connector*.

## Adding it to Claude

Prefilled link (opens the "Add custom connector" dialog; the user reviews and confirms):

`https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=climb-agent&connectorUrl=https%3A%2F%2Fweb-production-fb1e9.up.railway.app%2Fmcp`

By hand: Claude → Settings → Connectors → Add custom connector → `https://web-production-fb1e9.up.railway.app/mcp`. Once added
it works in the mobile apps too.

## Logs

One WARNING line per call: `mcp tool=move_session user=1a2b3c4d… dry_run=True outcome=ok ms=312`. `outcome` is `ok`, `error`
or the refusal code (`past_day`, `slot_taken`, `preview_mismatch`, `rate_limited`, `invalid_call`, …). Never arguments, never tokens.

## Switching it off

Remove `MCP_ENABLED` on Railway (restart ≈ 1 min): `/mcp` answers 404. To revoke for good, delete the Claude client in
Clerk → OAuth applications (switching the toggles off does not stop a pre-registered client). Every change made through the
connector is an ordinary plan event, undone in the app as usual.

## Working on it

- `mcp` is pinned. Read the docs of that tag, not the live site.
- Tests: `backend/tests/test_a340_*.py`; `connector_harness.py` has a local signing key and a small MCP client.
- `MCP_ENABLED=1` with a wrong `MCP_PUBLIC_URL` leaves the connector off and logs why; it never stops the API.
- Changing `MCP_PUBLIC_URL` invalidates every token and every saved connector: do it before the first external user.
