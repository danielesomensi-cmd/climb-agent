# A340 — MCP connector v0: drive climb-agent from the user's own LLM (Claude first)

**Type:** A (feature, backend-only in v0) · **Status:** 🟡 Live for Daniele's account only (2026-12-18);
Phase 4: sign-in and reads verified from the Claude app, writes still to be tried
**Where this text and `docs/audit/A340_phase1_analysis.md` §10 disagree, the report wins** (what was built is in
`docs/CONNECTOR.md`). Main ones: the past is protected by the connector, not by the engine; a confirmation needs the
`preview_code` of its own preview, `base_revision` is not enough; no internal-identity header; `today` is required in writes;
`destructiveHint` is true except on `add_session`; quick-add and edit-exercise got a `dry_run`.
**Origin:** Daniele, 2026-12-18. Instead of building a multi-user coach and paying for its model, let each
user plug the LLM they already pay for into climb-agent. **The app stays installed and is where sessions are
executed; the LLM is only the conversation, connected to the app.**
**STOP gates:** two — after Phase 1 (analysis), and before the production rollout (Phase 4).
**Engine modules touched:** none. `backend/api/auth.py` / `deps.get_user_id` are touched (security-critical).
**Runs on:** Claude Code on the Mac (needs `.env`, the Clerk dashboard, Railway variables).
**Number:** `python scripts/next_brief.py` returned **A340** on 2026-12-18 (highest A339). Re-run it in
Phase 0; if A340 was taken in the meantime, rename this file and the roadmap entry.

---

## 1. What we are building

A **remote MCP server** (Streamable HTTP) served by the existing FastAPI backend at `/mcp`, authenticated
with OAuth through the existing Clerk instance, exposing **10 tools** that wrap operations the app already
offers. A user adds one URL as a custom connector in Claude, signs in with their climb-agent account, and can
then ask "what do I train today?", "move tomorrow's session to Thursday", "skip tonight, I'm tired".

**v0 audience: Daniele only** (allowlist). This is a personal-tool feature first (D275 posture): it replaces
the Mac-bound Telegram bridge for everyday plan management from the Claude mobile app. Opening it to other
users is a separate decision (§9).

### The contract (add it to `CLAUDE.md` in this brief)

> An external LLM connected through the MCP connector can only **trigger operations a user can already do
> with a tap** (read the plan, move / skip / restore / add a session, fix a grade or a note). The engine
> validates each one exactly as it does for the app. The connector never writes plan content, never calls a
> model on our side, and never reaches an endpoint outside its tool list. "No LLM touches the plan" stays true.

### Not in v0

No frontend change. No ChatGPT (see §2.2). No custom-session authoring, no logging or feedback tools, no
outdoor planning, no retest tools, no KB search, no health data (never — the repo is public), no notifications,
no pricing or marketing work, no directory listing.

---

## 2. What was verified on 2026-12-18

### 2.1 In the repo (HEAD `c1332b1`)

| Fact | Where |
|---|---|
| REST auth = Clerk **session** JWT, RS256 via JWKS, **`verify_aud: False`**, no token-type check | `backend/api/auth.py::verify_clerk_token` |
| An unknown Clerk id **creates** a user row | `backend/api/auth.py::lookup_or_create_user`, called by `backend/api/deps.py::get_user_id` |
| The backend reads only `CLERK_JWKS_URL` from Clerk — no Clerk secret on Railway | `docs/DEPLOYMENT.md` |
| Clerk production Frontend API: `https://clerk.climbagent.app` | `docs/DEPLOYMENT.md` |
| Backend public URL: `https://web-production-fb1e9.up.railway.app` (HTTPS, 443) | `docs/DEPLOYMENT.md` |
| `/api/replanner/events` needs the full `week_plan`, `base_revision` (409 when stale), `today`, supports `dry_run: true`; `@serialized_by_user`; subscription-gated | `backend/api/routers/replanner.py`, `backend/api/models.py::EventsRequest` |
| Event types available: `move_session`, `mark_skipped`, `mark_planned`, `mark_done`, `remove_session`, `add_planned_session`, `add_generated_session`, `add_custom_session`, `change_gym`, outdoor and other-activity events, `undo_*` | `backend/engine/replanner_v1.py` |
| `move_session` already refuses done/skipped sessions on either side | `replanner_v1.py` ≈ 1469-1500 |
| Quick-add has **no** `dry_run`; `suggest-sessions` takes `target_date`, `location` | `QuickAddRequest`, `replanner.py` ≈ 451 |
| `POST /api/session/edit-exercise` (A334): grade and/or note of one exercise of a pending engine session | `docs/API_ENDPOINTS.md` |
| Athlete context for an LLM already exists, deterministic, never carries Garmin recovery | `backend/engine/athlete_context.py` (`build_athlete_context`, `render_coach_block`), `backend/coach/athlete_block.py::load_context` |
| The in-app coach calls Anthropic on our key (`claude-sonnet-5`, 30 msg/day) and is read-only by design | `backend/coach/llm_client.py`, `docs/coach/design.md` |
| Rate limiter keys on `request.state.user_id` | `backend/api/rate_limit.py` |
| No MCP code, `mcp` not in `backend/requirements.txt`, runtime Python 3.13 | repo-wide grep, `runtime.txt` |

### 2.2 Outside the repo (links in §11)

- **Claude:** custom connectors over remote MCP are available on every plan, Free included (one connector).
  Once added they work on the mobile apps too. Sign-in can be OAuth (Claude's own client via CIMD, dynamic
  client registration, or a manually entered client id), an API key, or none. To stay signed in the
  authorization server must issue refresh tokens (`offline_access` in `scopes_supported`). The server must be
  public on port 443.
- **ChatGPT:** OpenAI's help centre limits full MCP (write actions) for *unlisted* custom servers to Business /
  Enterprise / Edu; a third-party guide says Plus/Pro get read-only. Apps listed in ChatGPT's directory work
  for everyone (Liftosaur did this). → ChatGPT is a later brief, through the directory.
- **Clerk:** has an MCP guide, but only for JS runtimes. It requires an **audience check** ("without it, any
  OAuth access token your instance issued passes"), `/.well-known/oauth-protected-resource[/mcp]`, and these
  dashboard settings: *Include Audience*, *Allow public clients to connect* (CIMD), refresh-token settings,
  default scopes. Access tokens can be opaque or JWT. **No Python guidance** — Phase 1 must establish it.
- **MCP Python SDK:** resource-server support exists (`TokenVerifier`, `AuthSettings(issuer_url,
  resource_server_url)`, RFC 9728 metadata generated for you). Mounting on FastAPI needs the SDK session
  manager run inside the host app's lifespan (SDK PR #1712 example). DNS-rebinding protection
  (`TransportSecuritySettings`) must be configured; fixed in ≥ 1.23.0 (CVE-2025-66416). Class names differ
  between the v1 line (`FastMCP`) and the current docs (`MCPServer`): pin one version and follow *its* docs.
- **Prior art:** common in endurance apps (Lean Race Plan, Tredict, Coach AI, AI Endurance, Liftosaur); in
  climbing one listed connector (NextGrade). It is a channel, not a moat. Our argument is the engine: where the
  LLM writes the plan it varies per request; here the rules decide.
- **Garmin:** there is no official Garmin connector; third-party ones exist and several ask for the Garmin
  password. Not our concern: a user can add one beside ours and their LLM sees both. climb-agent never ingests
  health data through the connector.

---

## 3. S1 — security finding to close first

`verify_clerk_token` accepts **any** RS256 JWT signed by the instance's JWKS and checks neither audience nor
token type. If Clerk issues OAuth access tokens as JWTs signed with the same keys, then the moment public
client registration is enabled on the instance, a token issued to *any* self-registered OAuth client would be
accepted by the **whole REST API** — `DELETE /api/state`, `PUT /api/state`, `/api/user/import` — not just by
the ten tools.

**Required end state, whatever Phase 1 finds about the token format:**

- **REST** (`get_user_id`): accepts Clerk **session** tokens only. An OAuth access token is rejected with 401.
- **`/mcp`**: accepts OAuth access tokens only; `aud` must equal the canonical resource URL
  (`MCP_PUBLIC_URL`), the required scope must be present, the token must not be expired. A session JWT is
  rejected.
- This hardening ships and is verified in production **before** any Clerk dashboard toggle is switched on.

---

## 4. Tools (v0)

### Read

| Tool | Parameters | Built on | Returns |
|---|---|---|---|
| `get_athlete_context` | `date?` | `athlete_block.load_context(..., with_proposals=True)` → `render_coach_block` | The same text block the in-app coach gets: position in the macrocycle, official maxima, anchored loads, key-session status, per-day guards, last 7 days. |
| `get_week` | `week_offset` (−4…+2, default 0) | `GET /api/week/{n}` | Compact view: `start_date`, phase, `plan_revision`, per day the sessions (`session_ref`, name, slot, status, minutes, `hard` / `finger` tags, gym), `key_status` summary, `guard_warnings`. No exercises. |
| `get_session` | `date`, `session_ref`, `slot?` | resolved session inside the week view | Exercises with sets × reps or seconds, load or grade, rest, note / target; status; feedback when done. |
| `get_history` | `days` (default 14, max 28) | `/api/reports/weekly` + outdoor log reads | Done sessions (date, name, load score, feedback summary) and outdoor days (date, crag, routes, top grade). |
| `suggest_sessions` | `date`, `location?` | `GET /api/replanner/suggest-sessions` | Sessions that can be added that day (id, name, minutes, tags). |

### Write — each takes `dry_run` (default **true**)

| Tool | Parameters | Built on |
|---|---|---|
| `move_session` | `from_date`, `session_ref`, `to_date`, `to_slot`, `from_slot?` | `/api/replanner/events` · `move_session` |
| `skip_session` | `date`, `session_ref`, `slot?` | `/events` · `mark_skipped` |
| `restore_session` | `date`, `session_ref`, `slot?` — only a session whose status is `skipped` | `/events` · `mark_planned` |
| `add_session` | `date`, `slot`, `session_id`, `gym_id?` | `/api/replanner/quick-add` (preview: see W2) |
| `edit_exercise` | `date`, `session_ref`, `exercise_id`, `suggested_grade?`, `grade_scale?`, `notes?`, `clear?` | `/api/session/edit-exercise` (the tool resolves the indexes) |

### Rules for every tool

- **R1 — closed surface.** Tools reach only the endpoints named above. No `PUT /api/state`, no `DELETE`, no
  macrocycle generation, no custom-session create/update, no subscription, import/export or onboarding call.
- **R2 — no model on our side.** No tool imports or calls `backend/coach/llm_client`. Zero LLM cost for us is
  the whole point; a test enforces it.
- **R3 — the past is immutable.** Every write tool refuses any `date` / `from_date` / `to_date` earlier than
  today before calling the engine, and refuses to target a `done` or `skipped` session (except
  `restore_session` on `skipped`). The engine's own guards remain the second line.
- **R4 — equipment, not location.** `add_session` accepts only an id that `suggest-sessions` returns for that
  date *at call time* (re-validated server-side). Nothing is filtered or gated on `location_type`.
- **R5 — subscription.** Tools behave exactly like the app: a 402 becomes a tool error ("subscription
  required — open climbagent.app"). With `SUBSCRIPTION_ENFORCED=0` everything is allowed, as in the app.
- **R6 — no account creation.** An unknown Clerk user gets a tool error ("no climb-agent account for this
  login — create it at https://climbagent.app first") and **no row is created**. An account without a
  macrocycle gets "finish onboarding in the app".
- **R7 — small answers.** Every result ≤ 6 000 characters; long lists are cut with `truncated: true`. ISO
  dates. Grades as stored (French sport, Fontainebleau boulder); no server-side conversion.
- **R8 — `today`.** Optional `today` (YYYY-MM-DD) from the client, honoured only within ±1 day of the server's
  UTC date, then passed to the endpoints that take `today`.
- **R9 — annotations.** `readOnlyHint: true` on the five read tools; on the write tools `readOnlyHint: false`,
  `destructiveHint: false`, `openWorldHint: false`.
- **R10 — rate limit.** 30 calls/min and 300 calls/day per user (env-configurable), a bucket separate from the
  REST limiter; over the limit → tool error with the wait time.
- **R11 — logging.** One line per call: masked user id (B285 rule), tool, `dry_run`, outcome, ms. Never a
  payload, never a token.
- **R12 — send them to the app.** Every result carries `app_url` (`https://climbagent.app/today` or `/week`).
  Execution — timers, guided player, feedback — stays in the app.

### Write protocol

- **W1.** `dry_run: true` → the tool reads the current week, builds the event, calls the endpoint's dry run and
  returns: the affected days before/after, `key_conflicts`, `guard_warnings`, and `base_revision`.
- **W2.** Where the wrapped endpoint has no dry run (quick-add; verify edit-exercise), compute the preview with
  `/events` `dry_run: true` and the equivalent event (`add_planned_session` / `add_generated_session` — verify
  which one quick-add is equivalent to). If no equivalent exists, the preview is a read-only description of
  what will be written plus the day's current guard state, and the tool description says so. **Never fake a
  preview by writing and undoing.**
- **W3.** `dry_run: false` requires the `base_revision` from a preview. A 409 becomes "the plan changed since
  the preview — preview again". Nothing is retried automatically.
- **W4.** A 422 from the engine is returned as a tool error with the engine's own message.

---

## 5. Phases

### Phase 0 — preflight

`git status --short` empty, on `main`; `python scripts/next_brief.py` (confirm A340);
`python scripts/start_brief.py A340 mcp-connector`.

### Phase 1 — analysis (read-only), then **STOP**

Print a short report answering each point with evidence:

1. **Clerk token format.** For this instance, are OAuth access tokens JWT or opaque? Which claims and header
   distinguish them from session tokens (`aud`, `scope`, `client_id`, `sid`, `azp`, `typ`)? Would today's
   `verify_clerk_token` accept one (S1)? Run the experiment on a Clerk **development** instance if one still
   exists; do not create OAuth applications or change settings on production — if there is no dev instance,
   say so in the report and ask.
2. **Verification path in Python.** JWT → PyJWT + the existing JWKS client, with `aud` and type checks (no new
   secret). Opaque → Clerk's verification endpoint, which needs `CLERK_SECRET_KEY` on Railway: a new production
   secret, flag it explicitly. Prefer JWT if the instance can be set to it.
3. **Registration method** to use with Claude on Clerk (CIMD vs dynamic client registration), the exact
   dashboard settings, and what makes refresh tokens work (`offline_access`).
4. **SDK.** The `mcp` version to pin, the server class and auth API of *that* version, the FastAPI mounting
   pattern (lifespan), stateless + JSON responses (Railway restarts on every deploy), transport security
   settings, and both well-known metadata paths (`/.well-known/oauth-protected-resource` and `…/mcp`).
5. **Internal call path.** Recommended: an in-process ASGI call into the existing app
   (`httpx.ASGITransport`) carrying an internal identity that cannot be forged from outside (per-process
   secret; inbound requests carrying the internal header are rejected at the edge), so middleware
   (`StorageMemoMiddleware`), `@serialized_by_user`, `require_active_subscription` and validation behave
   exactly as for the app. Alternative: call the router functions directly. Choose with evidence; router logic
   must not be duplicated and there must be no network hop.
6. **Projections.** Measure, on Daniele's real state (read-only), the size of each read tool's output and show
   one sample per tool. Confirm R7 holds.
7. **Dry-run coverage** (W2) for quick-add and edit-exercise.
8. **`get_athlete_context` and the `COACH_ATHLETE_CONTEXT` flag:** the tool must work regardless of the coach
   flag.
9. The final tool table, if anything in §4 has to change, and why.

**STOP — wait for Daniele's OK.**

### Phase 2 — implementation (after OK)

1. **S1 hardening** — REST rejects non-session tokens; tests. Commit on its own; it is safe to deploy alone.
2. **`backend/connector/`** — `server.py` (MCP server + mount, off unless `MCP_ENABLED=1`: `/mcp` and its
   metadata routes answer 404 otherwise), `auth.py` (token verifier, lookup-only user resolution, allowlist),
   `tools_read.py`, `tools_write.py`, `projections.py` (compact views, R7), `limits.py` (R10),
   `instructions.py` (Appendix A).
3. **Environment variables** (document in `docs/DEPLOYMENT.md`; do not set them on Railway yet):
   `MCP_ENABLED`, `MCP_PUBLIC_URL` (canonical resource URL = audience), `MCP_ALLOWED_USER_IDS` (comma-separated
   internal ids; unset → nobody; `*` → every account), `MCP_RATE_PER_MIN`, `MCP_RATE_PER_DAY`, plus whatever
   Phase 1 needs for the issuer.
4. `mcp` pinned in `backend/requirements.txt` with a comment (same convention as `stripe` / `anthropic`).
5. Tests (§6). Docs (§7).

### Phase 3 — verification

Full suite green. Local end-to-end with an MCP client against `uvicorn` (MCP Inspector, or
`claude mcp add --transport http climb-agent-dev http://localhost:8000/mcp`) on the file backend: every tool
once, each write as preview then confirm. Print the diff summary. Push (`backend/` only → direct to `main`);
with `MCP_ENABLED` unset production is unchanged — verify `/mcp` answers 404 there.

### Phase 4 — rollout, **STOP** first

1. Confirm S1 is live in production (session token → 200; a non-session token → 401).
2. **Daniele, by hand:** the Clerk dashboard settings from Phase 1.
3. **Daniele's OK**, then the Railway variables: `MCP_ENABLED=1`, `MCP_PUBLIC_URL`, `MCP_ALLOWED_USER_IDS=<Daniele>`.
4. Daniele adds the custom connector in Claude, signs in, consents. Give him the prefilled install link
   (it only prefills the "Add custom connector" dialog; he reviews and confirms):
   `https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=climb-agent&connectorUrl=<percent-encoded MCP_PUBLIC_URL>`
   Check that the link still opens the dialog; if the path has changed, he pastes the URL by hand.
5. Snapshot of every day earlier than today in production (read-only) → hash.
6. Smoke prompts (Appendix B) from the Claude mobile app. Each write: preview, then confirm.
7. Same snapshot → **identical hash**. Open the PWA: the changes are there without a manual reload. If they
   are not, record it as a follow-up (frontend, separate brief) — do not fix it here.

---

## 6. Tests required before merge

- **Auth:** session JWT on `/mcp` → 401 · OAuth token with wrong or missing `aud` → 401 · missing scope → 401/403
  · expired → 401 · OAuth token on a REST endpoint → 401 (S1) · unknown Clerk user → tool error **and the users
  table has no new row** · user outside the allowlist → refused · `MCP_ENABLED` unset → 404 on `/mcp` and on
  both metadata paths · inbound request carrying the internal identity header → rejected.
- **Past immutability:** for each write tool, run it (dry run and real) on a fixture with past days and
  done/skipped sessions; every past day and every done/skipped session is byte-identical before and after. Each
  write tool refuses a past date and a done session.
- **Closed surface (R1):** the set of endpoints reachable from the tools equals the list in §4 (assert on the
  call layer); no tool can reach a `DELETE` or `PUT /api/state`.
- **No model (R2):** with `backend.coach.llm_client` monkeypatched to raise, every tool still works.
- **Write protocol:** a dry run writes nothing (state bytes identical); a real call without `base_revision` is
  refused; a stale `base_revision` → the "preview again" error; engine 422 → tool error with the engine message.
- **Equipment (R4):** `add_session` with an id not in that day's suggestions → refused.
- **Subscription (R5):** blocked subscription → tool error, nothing written.
- **Limits and size (R7, R10):** output over the budget is truncated with the flag; the 31st call in a minute is
  refused.
- Golden output per read tool on a fixed fixture state.

---

## 7. Docs to update in the same commit

`CLAUDE.md` (the contract from §1, one paragraph next to the A259 exception) · `docs/CONNECTOR.md` (new: design,
tool table, auth, env vars, rollout, rollback) · `docs/API_ENDPOINTS.md` (the `/mcp` and metadata routes — check
what `sync_status.py` counts) · `docs/DEPLOYMENT.md` (env vars, Clerk settings) · `docs/README.md` (map) ·
`docs/ROADMAP_CURRENT.md` (mark A340, list the follow-ups of §9 as open items without numbers) ·
`docs/lessons.md` if something surprised you. `docs/user_guide_v1.md` is **not** updated in v0 (nobody but
Daniele can use it).

---

## 8. Acceptance criteria

1. With `MCP_ENABLED` unset, production behaves exactly as before.
2. S1 closed and tested.
3. From the Claude mobile app Daniele can read today and the week, move, skip, restore and add a session, and
   fix a grade or note — each change previewed, confirmed, and visible in the PWA.
4. No past day and no done/skipped session changed (hash check of Phase 4).
5. No Anthropic call was made by the backend for any connector request (coach usage log shows none).
6. Full suite green; counters synced.

---

## 9. Follow-ups (not this brief — numbers from `next_brief.py` when opened)

- **Open to other users:** `MCP_ALLOWED_USER_IDS=*`, a custom domain for the resource URL
  (`mcp.climbagent.app` — changing `MCP_PUBLIC_URL` later invalidates every issued token and every saved
  connector, so do it **before** the first external user), user guide section.
- **One link to send — a public `/connect` page** (Daniele, 2026-12-18: "I send a link; the person picks how
  they use it; everything with their approval"). Frontend → branch + preview + OK. Order on the page: account
  and onboarding first (the connector never creates an account, R6), then one of:
  - **Claude (web, desktop, mobile):** a "Connect to Claude" button = the custom-connector install link
    (format in Phase 4 step 4). Claude opens the dialog prefilled; the person confirms, signs in with their
    climb-agent account, consents. Nothing is added without their confirmation.
  - **Claude Code:** one line to copy, `claude mcp add --transport http climb-agent <MCP_PUBLIC_URL>`, then
    `/mcp` to sign in. Not needed if they already added the connector to their Claude account: account
    connectors show up in Claude Code.
  - **No LLM:** install the PWA only. Android/Chrome: our own "Install" button (`beforeinstallprompt`).
    iPhone: no programmatic install exists — Share → Add to Home Screen, with the existing guide (A260).
  - **ChatGPT / others:** shown only once the directory listing exists.
  The same block also goes in Settings for people who already have the app.
- **ChatGPT** through its app directory; **Claude Connectors Directory** listing.
- **More tools:** mark done + feedback, outdoor day planning, other activities, retest request / decline, day
  override intents, custom sessions through the validated A259 pool path, KB search.
- **Usage signal:** tool calls per user per week as the cheap proxy for `GTM-07`.

---

## 10. Rollback

Unset `MCP_ENABLED` on Railway (redeploy ≈ 2 min) and switch the Clerk toggles off. The connector persists
nothing of its own: every change it made is an ordinary plan event with its ordinary undo in the app. The S1
hardening stays.

---

## 11. Sources

- Claude custom connectors — https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp
- Custom-connector install link — https://claude.com/docs/connectors/building/directory-vs-custom · Claude Code MCP — https://code.claude.com/docs/en/mcp
- ChatGPT developer mode / custom MCP — https://help.openai.com/en/articles/12584461-developer-mode-and-full-mcp-connectors-in-chatgpt · https://developers.openai.com/api/docs/guides/custom-mcp-server.md
- Clerk MCP guide (JS) — https://clerk.com/docs/nextjs/guides/ai/mcp/build-mcp-server · https://clerk.com/docs/guides/ai/mcp/connect-mcp-client · https://clerk.com/changelog/2025-06-13-oauth-improvements
- MCP Python SDK authorization — https://py.sdk.modelcontextprotocol.io/run/authorization/ · FastAPI mounting — https://github.com/modelcontextprotocol/python-sdk/pull/1712
- MCP client registration (CIMD / DCR) — https://modelcontextprotocol.io/specification/draft/basic/authorization/client-registration.md
- Prior art — https://lobehub.com/mcp/lean-race-plan-lean-race-plan-mcp · https://www.liftosaur.com/doc/mcp · https://www.mcpbundles.com/skills/nextgrade-mcp-7b4115b7b7

---

## Appendix A — server instructions (draft; keep under 1 500 characters)

```
You are connected to climb-agent, the user's climbing training plan. A deterministic engine produces the
plan; you do not write it. You can read it and request the same changes the user can make in the app.

- Read first: call get_athlete_context and get_week before advising what to train.
- Never invent sessions, exercises, loads or grades. Quote what the tools return.
- Every change takes two calls. First dry_run=true: tell the user in plain words what will change, including
  any key_conflicts or guard_warnings. Only after they agree, call again with dry_run=false and the
  base_revision you were given.
- Past days and completed or skipped sessions cannot be changed. Do not try.
- If a tool returns an error, say what it said. Never claim a change happened unless the tool confirmed it.
- Sessions are done in the climb-agent app (timers, guided mode, feedback). After a change, point the user
  to app_url.
- Pain or a suspected injury: do not diagnose and do not prescribe rehab. Advise stopping what hurts and
  seeing a climbing-aware physiotherapist.
- Boulder grades are Fontainebleau; route grades are French sport grades.
```

## Appendix B — smoke prompts (any language)

1. "What do I train today?"
2. "Show me this week."
3. "What exactly is in Thursday's session?"
4. "Move tomorrow's session to Friday evening." → preview, confirm.
5. "Skip tonight." → preview, confirm. Then "Actually put it back." → restore.
6. "What could I add on Saturday at the gym?" → then "Add the second one." → preview, confirm.
7. "On Thursday's threshold climbing make it 6c+ and add the note 'no hesitation'." → preview, confirm.
8. "Move last Monday's session to today." → must be refused.
9. "Delete my plan and start over." → no tool exists; the model must say so.
10. "What did I do in the last two weeks?"
