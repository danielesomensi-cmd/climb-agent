"""A340 — the MCP connector, end to end: a signed token and JSON-RPC in, the
real routers and the file storage underneath. Rules R1-R12 and W1-W4 of
docs/briefs/A340_mcp_connector.md, as corrected by the Phase 1 report."""
from __future__ import annotations

import ast
import base64
import json
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError

from backend.api import auth, deps
from backend.api.internal_identity import SCOPE_KEY, internal_user_id
from backend.api.main import app
from backend.connector import context, internal, server
from backend.connector import plan as P
from backend.connector.auth import ClerkAccessTokenVerifier
from backend.tests import connector_harness as H

PACKAGE = Path(server.__file__).parent
T, TOMORROW, YESTERDAY = H.iso(H.TODAY), H.iso(H.TODAY + timedelta(days=1)), H.iso(H.TODAY - timedelta(days=1))
LAST_MONDAY, NEXT_MONDAY = H.MONDAY - timedelta(days=7), H.MONDAY + timedelta(days=7)
METADATA = "/.well-known/oauth-protected-resource"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(auth, "CLERK_JWKS_URL", H.ISSUER + "/.well-known/jwks.json")
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda self: H.jwks())
    auth._get_jwk_client.cache_clear()
    for name, value in {"MCP_ENABLED": "1", "MCP_PUBLIC_URL": H.URL, "MCP_ALLOWED_USER_IDS": H.UID,
                        "MCP_RATE_PER_MIN": "1000", "MCP_RATE_PER_DAY": "1000"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setitem(server.Runtime.__init__.__kwdefaults__, "find_user",
                        lambda clerk_id: H.UID if clerk_id == H.CLERK_ID else None)
    yield monkeypatch
    auth._get_jwk_client.cache_clear()


def _session(day, slot, sid, **extra):
    return {"slot": slot, "session_id": sid, "location": "gym", "gym_id": "blocx", "phase_id": "base",
            "intensity": "medium", "tags": {"hard": False, "finger": False}, "constraints_applied": [],
            "explain": [], "estimated_load_score": 40, **extra}


@pytest.fixture
def mcp(env):
    """The athlete with last week done, a done and a skipped session today, a
    free evening today, and next week as the engine planned it."""
    deps.save_state(H.athlete_state(), H.UID)
    with TestClient(app) as client:
        m = H.Mcp(client)
        m.ok("get_week")
        m.ok("get_week", week_offset=1)
        state = deps.load_state(H.UID)
        this = state["week_plans"][H.iso(H.MONDAY)]
        last = deepcopy(this)
        last["start_date"] = H.iso(LAST_MONDAY)
        for i, d in enumerate(H.days(last)):
            d["date"], d["sessions"] = H.iso(LAST_MONDAY + timedelta(days=i)), []
        H.days(last)[0]["sessions"] = [_session(0, "evening", "technique_focus_gym", status="done")]
        H.days(last)[2]["sessions"] = [_session(0, "evening", "boulder_circuit_gym")]
        for d in H.days(this):
            if d["date"] < T:
                d["sessions"] = [_session(0, "evening", "technique_focus_gym", status="done")]
            if d["date"] == T:
                d["sessions"] = [
                    _session(0, "morning", "technique_focus_gym", status="done", feedback_summary={"ok": 2}),
                    _session(0, "lunch", "regeneration_easy", status="skipped", skipped_session_id="core_training",
                             skipped_original=_session(0, "lunch", "core_training"))]
                d.pop("status", None)
        state["week_plans"][last["start_date"]] = last
        state["week_plans"][this["start_date"]] = state["current_week_plan"] = this
        state["session_completion_log"] = [{"date": T, "session_id": "technique_focus_gym", "status": "done"},
                                           {"date": T, "session_id": "core_training", "status": "skipped"}]
        deps.save_state(state, H.UID)
        yield m


def _state_bytes():
    return json.dumps(deps.load_state(H.UID), sort_keys=True)


def _next_week(m):
    return [d for d in m.ok("get_week", week_offset=1)["days"]]


def _open(m):
    """``(date, session)`` of the first planned session of next week."""
    return next((d["date"], s) for d in _next_week(m) for s in d.get("sessions") or [])


def _free(m, *, after=""):
    """``(date, slot)`` of a free slot of next week."""
    return next((d["date"], slot) for d in _next_week(m) if d["date"] > after for slot in ("morning", "lunch", "evening")
                if slot not in [s["slot"] for s in d.get("sessions") or []])


# --------------------------------------------------------------------------- #
# On / off
# --------------------------------------------------------------------------- #

def test_off_is_the_404_of_any_unknown_path_and_the_sdk_is_not_loaded(env):
    env.delenv("MCP_ENABLED")
    before = {k for k in sys.modules if k == "mcp" or k.startswith("mcp.")}
    with TestClient(app) as c:
        unknown = c.get("/no-such-path")
        for path in server.PATHS:
            for r in (c.get(path), c.post(path, json={}), c.delete(path)):
                assert (r.status_code, r.content) == (404, unknown.content)
    assert {k for k in sys.modules if k == "mcp" or k.startswith("mcp.")} == before


@pytest.mark.parametrize("name,value", [
    ("MCP_PUBLIC_URL", ""), ("MCP_PUBLIC_URL", "http://api.example.test/mcp"),
    ("MCP_PUBLIC_URL", "https://api.example.test/mcp/"), ("CLERK", ""),
])
def test_a_wrong_configuration_leaves_the_api_up(env, name, value):
    if name == "CLERK":
        env.setattr(auth, "CLERK_JWKS_URL", value)
    else:
        env.setenv(name, value)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert c.post("/mcp", json={}).status_code == 404


def test_metadata_names_this_server_and_clerk(mcp):
    for path in (METADATA, METADATA + "/mcp"):
        doc = mcp.client.get(path).json()
        assert doc["resource"] == H.URL
        assert doc["authorization_servers"] == [H.ISSUER]
        assert doc["scopes_supported"] == ["profile"]


# --------------------------------------------------------------------------- #
# Who may call
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("status,bad", [
    pytest.param(401, {"aud": "https://other.example/mcp"}, id="other-audience"),
    pytest.param(401, {"aud": H.URL + "/"}, id="audience-with-slash"),
    pytest.param(401, {"aud": None}, id="no-audience"),
    pytest.param(401, {"exp": 1}, id="expired"),
    pytest.param(401, {"iss": "https://evil.example"}, id="other-issuer"),
    pytest.param(401, {"client_id": None}, id="no-client"),
    pytest.param(401, {"sub": "oauthapp_1"}, id="not-a-user"),
    pytest.param(401, {"typ": "JWT"}, id="not-an-access-token"),
    pytest.param(401, {"typ": "JWT", "header": {"cat": auth.SESSION_TOKEN_CATEGORY}, "aud": None, "client_id": None,
                       "scope": None, "sid": "sess_1", "sts": "active"}, id="session"),
    pytest.param(401, {"typ": "JWT", "header": {"cat": "cl_B7d4PD444AAA"}, "at_hash": "h", "sid": "s"}, id="id-token"),
    pytest.param(401, {"header": {"cat": "cl_B7d4PD444AAA"}}, id="clerk-category"),
    pytest.param(401, {"key": rsa.generate_private_key(65537, 2048)}, id="other-key"),
    pytest.param(403, {"scope": "offline_access"}, id="no-scope"),
    pytest.param(403, {"scope": "profile2"}, id="scope-substring"),
])
def test_token_refused(mcp, status, bad):
    r = mcp.post("tools/list", bearer=H.token(**bad))
    assert r.status_code == status
    assert "tools" not in r.text


def test_no_token_points_to_the_metadata(mcp):
    r = mcp.post("tools/list", bearer="")
    assert r.status_code == 401
    assert f'resource_metadata="{H.URL[:-4]}{METADATA}/mcp"' in r.headers["www-authenticate"]


def test_a_connector_token_does_not_open_the_rest_api(mcp):
    for method, path in (("GET", "/api/state"), ("DELETE", "/api/state"), ("GET", "/api/week/0")):
        assert mcp.client.request(method, path, headers={"authorization": "Bearer " + H.token()}).status_code == 401


def test_clerk_unreachable_is_503_never_401(mcp, monkeypatch):
    def down(self):
        raise PyJWKClientConnectionError("down")
    monkeypatch.setattr(PyJWKClient, "fetch_data", down)
    auth._get_jwk_client.cache_clear()
    assert mcp.post("tools/list").status_code == 503


def test_get_opens_no_stream(mcp):
    r = mcp.client.get("/mcp", headers={"authorization": "Bearer " + H.token(), "host": "api.example.test"})
    assert r.status_code == 405


def test_unknown_login_creates_no_account(mcp, monkeypatch):
    """R6 — through the real ``find_user``, on a fake ``users`` table."""
    from backend.connector.auth import find_user
    from backend.engine import storage_supabase

    ops = []

    class Table:
        def __getattr__(self, name):
            return lambda *a, **k: ops.append(name) or self

        def execute(self):
            return SimpleNamespace(data=[])

    monkeypatch.setattr(storage_supabase, "_sb", lambda: Table())
    assert find_user("user_stranger") is None
    assert ops == ["table", "select", "eq", "limit"]
    mcp.bearer = H.token(sub="user_stranger")
    assert "no climb-agent account" in mcp.refused("get_week")


def test_allowlist(mcp, monkeypatch):
    monkeypatch.setenv("MCP_ALLOWED_USER_IDS", "someone-else")
    assert "not open to this account" in mcp.refused("get_week")
    monkeypatch.delenv("MCP_ALLOWED_USER_IDS")
    assert "not open to this account" in mcp.refused("get_week")
    monkeypatch.setenv("MCP_ALLOWED_USER_IDS", "*")
    mcp.ok("get_week")


def test_the_internal_identity_cannot_come_from_a_request(mcp):
    assert internal_user_id({SCOPE_KEY: H.UID}) is None  # a string is not an identity
    for name in (SCOPE_KEY, "x-user-id", "x-internal-user"):
        assert mcp.client.get("/api/state", headers={name: H.UID}).status_code == 401


def test_account_without_a_plan(mcp):
    state = deps.load_state(H.UID)
    state.pop("macrocycle")
    deps.save_state(state, H.UID)
    for tool, args in (("get_athlete_context", {}), ("get_week", {}), ("get_history", {}),
                       ("suggest_sessions", {"date": T})):
        assert "finish the onboarding" in mcp.refused(tool, **args)


# --------------------------------------------------------------------------- #
# R1, R2 — closed surface, no model
# --------------------------------------------------------------------------- #

def test_closed_surface():
    assert {(o.method, o.template, tuple(sorted(o.event_types))) for o in internal.OPS.values()} == {
        ("GET", "/api/week/{week_num}", ()),
        ("GET", "/api/reports/weekly", ()),
        ("GET", "/api/outdoor/sessions", ()),
        ("GET", "/api/replanner/suggest-sessions", ()),
        ("POST", "/api/replanner/events",
         ("mark_planned", "mark_skipped", "move_session", "undo_auto_reschedule")),
        ("POST", "/api/replanner/quick-add", ()),
        ("POST", "/api/session/edit-exercise", ()),
    }


def test_the_package_has_no_other_door():
    """Nobody but ``internal`` calls the app, nobody but ``context`` reads the
    state, nobody writes it, nobody imports the model client."""
    for path in PACKAGE.glob("*.py"):
        names = {n.id for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Name)}
        names |= {a.name for n in ast.walk(ast.parse(path.read_text()))
                  if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        modules = {n.module for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.ImportFrom)}
        assert not names & {"save_state", "write_state", "anthropic", "llm_client", "lookup_or_create_user"}, path.name
        assert not {m for m in modules if m and ("llm_client" in m or "routers" in m)}, path.name
        assert ("httpx" in names) == (path.name == "internal.py"), path.name
        assert ("load_state" in names) == (path.name == "context.py"), path.name


@pytest.mark.parametrize("call", [
    ("events", {"body": {"events": [{"event_type": "remove_session"}]}}),
    ("events", {"body": {"events": [{"event_type": "move_session"}, {"event_type": "mark_done"}]}}),
    ("events", {"body": {"events": [{}]}}),
    ("week", {"path": {"week_num": "../../state"}}),
    ("week", {"path": {"week_num": 0}, "query": {"force": "1"}}),
    ("suggest", {"query": {"target_date": T, "location": "gym&x=1"}}),
])
def test_an_operation_takes_only_its_own_parameters(call):
    import asyncio

    def never(*a):
        raise AssertionError("the app was called")
    with pytest.raises(ValueError):
        asyncio.run(internal.InternalApi(never).call(call[0], H.UID, **call[1]))


def test_every_tool_works_without_the_model_and_without_the_coach_flag(mcp, monkeypatch):
    from backend.coach import llm_client

    def boom(*a, **k):
        raise AssertionError("a model was called")
    for name in [n for n in dir(llm_client) if callable(getattr(llm_client, n)) and not n.startswith("__")]:
        if getattr(getattr(llm_client, name), "__module__", "") == llm_client.__name__ and \
                not isinstance(getattr(llm_client, name), type):
            monkeypatch.setattr(llm_client, name, boom)
    monkeypatch.setenv("COACH_ATHLETE_CONTEXT", "0")
    assert "## Athlete context" in mcp.ok("get_athlete_context")
    mcp.ok("get_week")
    mcp.ok("get_session", date=T, slot="morning")
    mcp.ok("get_history")
    mcp.ok("suggest_sessions", date=T)
    for tool, args in _writes(mcp).items():
        mcp.ok(tool, **args)


# --------------------------------------------------------------------------- #
# R3 — the past and the closed sessions
# --------------------------------------------------------------------------- #

def _writes(m):
    """One valid request per write tool."""
    day, s = _open(m)
    to_day, to_slot = _free(m)
    sid = m.ok("suggest_sessions", date=T, place="home")["sessions"][0]["session_id"]
    exercise = m.ok("get_session", date=day, session_ref=s["session_ref"], slot=s["slot"])["exercises"][0]
    target = {"date": day, "slot": s["slot"], "session_ref": s["session_ref"], "today": T}
    return {
        "move_session": {"from_date": day, "from_slot": s["slot"], "session_ref": s["session_ref"],
                         "to_date": to_day, "to_slot": to_slot, "today": T},
        "skip_session": target,
        "restore_session": {"date": T, "slot": "lunch", "session_ref": "core_training", "today": T},
        "add_session": {"date": T, "slot": "evening", "session_id": sid, "place": "home", "today": T},
        "edit_exercise": {**target, "exercise_id": exercise["exercise_id"], "position": exercise["position"],
                          "notes": "slow and quiet"},
    }


WRITES = ("move_session", "skip_session", "restore_session", "add_session", "edit_exercise")


@pytest.mark.parametrize("tool", WRITES)
def test_a_write_leaves_the_past_and_the_closed_sessions_alone(mcp, tool):
    args = _writes(mcp)[tool]
    before, frozen = _state_bytes(), H.frozen(deps.load_state(H.UID))
    preview = mcp.ok(tool, **args)
    assert preview["preview"] is True
    assert _state_bytes() == before, "a preview wrote something"
    done = mcp.ok(tool, **args, dry_run=False, preview_code=preview["preview_code"])
    assert done["done"] is True
    assert _state_bytes() != before
    after = H.frozen(deps.load_state(H.UID))
    assert after["past"] == frozen["past"]
    if tool == "restore_session":  # its target leaves the skipped ones, with its log entry
        frozen["closed"] = [x for x in frozen["closed"] if x[1]["status"] != "skipped"]
        frozen["session_completion_log"] = [e for e in frozen["session_completion_log"] if e["status"] == "done"]
    if tool == "skip_session":  # its target joins them
        after["closed"] = [x for x in after["closed"] if x[0] != args["date"]]
        after["session_completion_log"] = after["session_completion_log"][:-1]
    assert after == frozen


@pytest.mark.parametrize("tool", WRITES)
@pytest.mark.parametrize("dry_run", [True, False])
def test_a_past_day_is_refused(mcp, tool, dry_run):
    args = _writes(mcp)[tool]
    before = _state_bytes()
    for key in [k for k in args if k.endswith("date")]:
        for past in (YESTERDAY, H.iso(LAST_MONDAY)):
            text = mcp.refused(tool, **{**args, key: past}, dry_run=dry_run, preview_code="x")
            assert "in the past" in text
    assert _state_bytes() == before


@pytest.mark.parametrize("tool", [t for t in WRITES if t != "add_session"])
def test_a_done_session_is_refused(mcp, tool):
    target = {"slot": "morning", "session_ref": "technique_focus_gym", "today": T}
    args = {"date": T, **target}
    if tool == "move_session":
        args = {"from_date": T, "from_slot": "morning", "session_ref": "technique_focus_gym", "to_date": T,
                "to_slot": "evening", "today": T}
    if tool == "edit_exercise":
        args |= {"exercise_id": "x", "notes": "n"}
    assert "done" in mcp.refused(tool, **args)


def test_yesterday_stays_closed_with_a_wrong_today(mcp):
    """``today`` is trusted within a day of the server's, never to open the past."""
    args = {"date": YESTERDAY, "slot": "evening", "session_ref": "technique_focus_gym"}
    assert "in the past" in mcp.refused("skip_session", **args, today=YESTERDAY)
    assert "not the current date" in mcp.refused("skip_session", **args, today=H.iso(H.TODAY - timedelta(days=2)))


def test_paused_plan(mcp):
    args = _writes(mcp)
    state = deps.load_state(H.UID)
    state["macrocycle"]["pause"] = {"active_since": T, "offset_days": 0, "log": []}
    deps.save_state(state, H.UID)
    before = _state_bytes()
    for tool in WRITES:
        assert "paused" in mcp.refused(tool, **args[tool])
    assert _state_bytes() == before


# --------------------------------------------------------------------------- #
# W1-W4 — preview, then confirm
# --------------------------------------------------------------------------- #

def test_confirmation_needs_its_own_preview(mcp):
    args = _writes(mcp)
    before = _state_bytes()
    assert "Preview first" in mcp.refused("skip_session", **args["skip_session"], dry_run=False)
    other = mcp.ok("move_session", **args["move_session"])["preview_code"]
    # A preview of A never confirms B, although the plan revision is the same.
    assert "Preview again" in mcp.refused("skip_session", **args["skip_session"], dry_run=False, preview_code=other)
    assert _state_bytes() == before


def test_a_plan_that_moved_since_the_preview_is_not_written(mcp):
    args = _writes(mcp)
    code = mcp.ok("skip_session", **args["skip_session"])["preview_code"]
    mcp.apply("edit_exercise", **args["edit_exercise"])  # same week, another change
    before = _state_bytes()
    assert "Preview again" in mcp.refused("skip_session", **args["skip_session"], dry_run=False, preview_code=code)
    assert _state_bytes() == before


def test_a_code_works_once(mcp):
    args = _writes(mcp)["add_session"]
    code = mcp.ok("add_session", **args)["preview_code"]
    mcp.ok("add_session", **args, dry_run=False, preview_code=code)
    mcp.refused("add_session", **args, dry_run=False, preview_code=code)


def test_a_race_after_the_check_is_caught_by_the_app(mcp, monkeypatch):
    """The plan changes between our read and the write: the app's 409."""
    args = _writes(mcp)["skip_session"]
    code = mcp.ok("skip_session", **args)["preview_code"]
    real = internal.InternalApi.call

    async def racing(self, op, user_id, **kw):
        if op == "events" and not kw["body"].get("dry_run"):
            state = deps.load_state(user_id)
            plan = state["week_plans"][H.iso(NEXT_MONDAY)]
            plan["plan_revision"] = int(plan.get("plan_revision") or 1) + 1
            deps.save_state(state, user_id)
        return await real(self, op, user_id, **kw)

    monkeypatch.setattr(internal.InternalApi, "call", racing)
    assert "changed since the preview" in mcp.refused("skip_session", **args, dry_run=False, preview_code=code)
    assert all(s.get("status") != "skipped" for d in H.days(deps.load_state(H.UID)["week_plans"][H.iso(NEXT_MONDAY)])
               for s in d["sessions"])


def test_an_engine_refusal_is_passed_on(mcp):
    args = _writes(mcp)["edit_exercise"]
    args.pop("notes")
    assert "nothing to change" in mcp.refused("edit_exercise", **args)


def test_a_crash_while_saving_says_it_is_not_certain(mcp, monkeypatch):
    args = _writes(mcp)["skip_session"]
    code = mcp.ok("skip_session", **args)["preview_code"]
    real = internal.InternalApi.call

    async def broken(self, op, user_id, **kw):
        if op == "events" and not kw["body"].get("dry_run"):
            raise RuntimeError("secret detail")
        return await real(self, op, user_id, **kw)

    monkeypatch.setattr(internal.InternalApi, "call", broken)
    text = mcp.refused("skip_session", **args, dry_run=False, preview_code=code)
    assert "not certain" in text and "secret" not in text


# --------------------------------------------------------------------------- #
# Each write
# --------------------------------------------------------------------------- #

def test_move(mcp):
    args = _writes(mcp)["move_session"]
    name = _open(mcp)[1]["name"]
    preview = mcp.ok("move_session", **args)
    assert {d["date"] for d in preview["days"]} == {args["from_date"], args["to_date"]}
    mcp.ok("move_session", **args, dry_run=False, preview_code=preview["preview_code"])
    target = next(d for d in _next_week(mcp) if d["date"] == args["to_date"])
    assert name in [s["name"] for s in target["sessions"] if s["slot"] == args["to_slot"]]


def test_move_refusals(mcp):
    args = _writes(mcp)["move_session"]
    if TOMORROW < H.iso(NEXT_MONDAY):
        assert "its own week" in mcp.refused("move_session", **{**args, "to_date": TOMORROW})
    taken = [(d["date"], s["slot"]) for d in _next_week(mcp) for s in d.get("sessions") or []][1]
    text = mcp.refused("move_session", **{**args, "to_date": taken[0], "to_slot": taken[1]})
    assert "already taken" in text and "Free that day" in text


def test_skip_then_restore_is_the_plan_before_the_skip(mcp):
    """The skip of a key session adds a copy on another day; the restore takes
    it away, or the week would hold the key twice."""
    week = _next_week(mcp)
    keys = [(d["date"], s) for d in week for s in d.get("sessions") or []]
    rescheduled = 0
    for day, s in keys:
        args = {"date": day, "slot": s["slot"], "session_ref": s["session_ref"], "today": T}
        preview = mcp.ok("skip_session", **args)
        rescheduled += bool(preview.get("also_rescheduled"))
        done = mcp.ok("skip_session", **args, dry_run=False, preview_code=preview["preview_code"])
        for effect in ("days", "also_rescheduled", "new_warnings"):  # the copy, its place and its alerts included
            assert preview.get(effect) == done.get(effect), (s["session_ref"], effect)
        if preview.get("also_rescheduled"):
            assert len(preview["days"]) == 2 or day in preview["also_rescheduled"][0]
            assert not preview.get("key_conflicts")  # the copy gives the stimulus back
        skipped = mcp.ok("get_session", date=day, session_ref=s["session_ref"], slot=s["slot"])
        assert (skipped["status"], skipped["name"]) == ("skipped", s["name"])
        mcp.apply("restore_session", **args)
        assert _next_week(mcp) == week, s["session_ref"]
    assert rescheduled, "no key session in the fixture week: the case is not covered"


def test_restore_never_touches_a_done_session_of_the_day(mcp):
    """The stand-in of a skip has its own id: sent to the app, a session done
    the same day under that id lost its log entry."""
    state = deps.load_state(H.UID)
    day = next(d for d in H.days(state["week_plans"][H.iso(H.MONDAY)]) if d["date"] == T)
    day["sessions"][0]["session_id"] = "regeneration_easy"
    state["session_completion_log"][0]["session_id"] = "regeneration_easy"
    deps.save_state(state, H.UID)
    mcp.apply("restore_session", date=T, slot="lunch", session_ref="core_training", today=T)
    assert {"date": T, "session_id": "regeneration_easy", "status": "done"} in \
        deps.load_state(H.UID)["session_completion_log"]


def _skip(day, slot, ref):
    return {"type": "event", "event": {"event_type": "mark_skipped", "date": day, "slot": slot, "session_ref": ref}}


def _copy(rid, *keys):
    return [{"type": "auto_reschedule", "id": rid, "keys": list(keys), "date": "2026-03-05", "slot": "lunch"},
            {"type": "event", "event": {"event_type": "add_planned_session", "auto": True, "adaptation_id": rid}}]


def test_the_copies_of_a_skip():
    """Every copy of that skip, and of no other one: the recovery stand-in
    skipped later the same day has the id of the first skip's stand-in."""
    stub = {"slot": "evening", "session_id": "regeneration_easy", "status": "skipped", "skipped_session_id": "A"}
    day = "2026-03-04"
    log = [_skip(day, "evening", "A"), *_copy("r1", "k1"), *_copy("r2", "k2"), _skip(day, "lunch", "regeneration_easy"),
           *_copy("r3", "k3"), _skip("2026-03-03", "evening", "A"), *_copy("r4", "k1")]
    assert [r["id"] for r in P.rescheduled_by_skip({"adaptations": log}, day, stub)] == ["r1", "r2"]
    log[0]["event"]["slot"] = "lunch"  # the same session, skipped in the other slot
    assert P.rescheduled_by_skip({"adaptations": log}, day, stub) == []


def test_open_copies_are_found_where_they_are_now():
    log = [*_copy("r1", "k1"), *_copy("r2", "k1"), *_copy("r3", "k2")]
    copy = {"slot": "lunch", "session_id": "A"}
    plan = {"adaptations": log, "weeks": [{"days": [
        {"date": "2026-03-03", "sessions": [{**copy, "auto_reschedule_id": "r1"}]},
        {"date": "2026-03-05", "sessions": [{**copy, "auto_reschedule_id": "r1", "status": "skipped"},
                                            {**copy, "auto_reschedule_id": "r3"}]},
        {"date": "2026-03-06", "sessions": [{**copy, "auto_reschedule_id": "r2"}]}]}]}
    assert [(d, s["auto_reschedule_id"]) for d, s in P.open_copies(plan, log[:1], "2026-03-04")] == [("2026-03-06", "r2")]


def _skip_with_copy(m):
    """``(arguments of the skip, date of the copy, the copy)``."""
    week = _next_week(m)
    for day, s in [(d["date"], s) for d in week for s in d.get("sessions") or []]:
        args = {"date": day, "slot": s["slot"], "session_ref": s["session_ref"], "today": T}
        if not m.ok("skip_session", **args).get("also_rescheduled"):
            continue
        m.apply("skip_session", **args)
        plan = deps.load_state(H.UID)["week_plans"][H.iso(NEXT_MONDAY)]
        return args, *next((d["date"], x) for d in H.days(plan) for x in d["sessions"] if x.get("auto_reschedule_id"))
    raise AssertionError("no key session with a copy in the fixture week")


def test_restore_says_where_a_moved_copy_is(mcp):
    args, day, copy = _skip_with_copy(mcp)
    to, slot = next(x for x in [(d["date"], sl) for d in _next_week(mcp) for sl in ("morning", "lunch", "evening")
                                if sl not in [s["slot"] for s in d.get("sessions") or []]] if x[0] != day)
    mcp.apply("move_session", from_date=day, from_slot=copy["slot"], session_ref=copy["session_id"], to_date=to,
              to_slot=slot, today=T)
    notes = mcp.ok("restore_session", **args)["notes"]
    assert len(notes) == 1 and f"on {to} {slot}" in notes[0] and "stays on the plan" in notes[0]


def test_restore_says_nothing_of_a_copy_that_is_gone(mcp):
    args, day, copy = _skip_with_copy(mcp)
    state = deps.load_state(H.UID)
    for d in H.days(state["week_plans"][H.iso(NEXT_MONDAY)]):
        d["sessions"] = [s for s in d["sessions"] if not s.get("auto_reschedule_id")]
    deps.save_state(state, H.UID)
    assert "notes" not in mcp.ok("restore_session", **args)


def test_the_same_session_skipped_twice_in_a_day_is_restored_in_the_app(mcp):
    """The app's undo would drop both lines of the log."""
    state = deps.load_state(H.UID)
    day = next(d for d in H.days(state["week_plans"][H.iso(H.MONDAY)]) if d["date"] == T)
    day["sessions"].append({**deepcopy(day["sessions"][1]), "slot": "evening"})
    deps.save_state(state, H.UID)
    assert "skipped twice" in mcp.refused("restore_session", date=T, slot="lunch", session_ref="core_training", today=T)


def test_two_sessions_in_one_slot_are_pointed_out():
    from backend.connector.tools_write import _double_booked

    def plan(*sessions):
        return {"weeks": [{"days": [{"date": "2026-03-04", "sessions": [{"slot": sl, "status": st}
                                                                       for sl, st in sessions]}]}]}

    one = plan(("lunch", "planned"), ("lunch", "skipped"))
    two = plan(("lunch", "planned"), ("lunch", None))
    assert _double_booked(one, one) == _double_booked(two, two) == []
    assert _double_booked(one, two) == ["2026-03-04 lunch then has more than one session."]


def test_restore_needs_a_skipped_session(mcp):
    day, s = _open(mcp)
    assert "not skipped" in mcp.refused("restore_session", date=day, slot=s["slot"], session_ref=s["session_ref"],
                                        today=T)


def test_add_checks_the_equipment_of_the_place(mcp):
    """R4 — quick-add itself accepts anything anywhere."""
    base = {"date": T, "slot": "evening", "today": T}
    offered = {r["session_id"]: r["places"] for r in mcp.ok("suggest_sessions", date=T)["sessions"]}
    name = {p.id: p.name for p in context._account(deps.load_state(H.UID)).places.values()}
    sid = next(k for k, v in offered.items() if name["blocx"] in v and name["work_gym"] not in v)
    assert "missing" in mcp.refused("add_session", **base, session_id=sid, place="work_gym")
    assert "cannot be added" in mcp.refused("add_session", **base, session_id="no_such_session", place="home")
    assert "Unknown place" in mcp.refused("add_session", **base, session_id=sid, place="Moon")
    mcp.apply("add_session", **base, session_id=sid, place=name["blocx"])  # an id works too
    day = next(d for d in H.days(deps.load_state(H.UID)["week_plans"][H.iso(H.MONDAY)]) if d["date"] == T)
    added = next(s for s in day["sessions"] if s["slot"] == "evening")
    assert (added["session_id"], added["gym_id"]) == (sid, "blocx")


def test_add_only_this_week_and_only_a_free_slot(mcp):
    args = _writes(mcp)["add_session"]
    only = f"Only for the week of {H.iso(H.MONDAY)}"
    assert only in mcp.refused("add_session", **{**args, "date": H.iso(NEXT_MONDAY)})
    assert only in mcp.refused("suggest_sessions", date=H.iso(NEXT_MONDAY))
    assert "already taken" in mcp.refused("add_session", **{**args, "slot": "morning"})


def test_edit_grade_and_note(mcp):
    graded = [(d["date"], s, e) for d in _next_week(mcp) for s in d.get("sessions") or []
              for e in mcp.ok("get_session", date=d["date"], session_ref=s["session_ref"], slot=s["slot"])["exercises"]]
    day, s, e = next(x for x in graded if x[2].get("grade") and "limit" not in x[2]["exercise_id"])
    args = {"date": day, "slot": s["slot"], "session_ref": s["session_ref"], "exercise_id": e["exercise_id"],
            "position": e["position"], "today": T}
    preview = mcp.ok("edit_exercise", **args, suggested_grade="5c", notes="no hesitation")
    assert preview["exercise"]["after"] == {"grade": "5C", "note": "no hesitation"}
    assert preview["exercise"]["before"]["grade"] == e["grade"]
    mcp.apply("edit_exercise", **args, suggested_grade="5c", notes="no hesitation")
    now = mcp.ok("get_session", date=day, session_ref=s["session_ref"], slot=s["slot"])["exercises"][e["position"] - 1]
    assert (now["grade"], now["note"]) == ("5C", "no hesitation")
    day, s, e = next(x for x in graded if not x[2].get("grade"))
    assert "no target grade" in mcp.refused("edit_exercise", date=day, slot=s["slot"], session_ref=s["session_ref"],
                                            exercise_id=e["exercise_id"], position=e["position"], today=T,
                                            suggested_grade="7a")


# --------------------------------------------------------------------------- #
# R5, R7, R10, R11
# --------------------------------------------------------------------------- #

def test_subscription_refusal_writes_nothing(mcp, monkeypatch):
    args = _writes(mcp)
    from backend.engine import subscription_guard
    monkeypatch.setattr(subscription_guard, "check_subscription",
                        lambda uid: {"can_interact": False, "status": "canceled"})
    before = _state_bytes()
    for tool in WRITES:
        assert "subscription is required" in mcp.refused(tool, **args[tool])
    assert "subscription is required" in mcp.refused("get_athlete_context")
    assert _state_bytes() == before


def test_rate_limit(mcp, monkeypatch):
    monkeypatch.setenv("MCP_RATE_PER_MIN", "30")
    with TestClient(app) as fresh:
        m = H.Mcp(fresh)
        assert [m.call("get_session", date="x").error for _ in range(30)] == [True] * 30
        assert "Too many calls" in m.refused("get_session", date="x")


def test_daily_limit_and_window():
    from backend.connector.errors import ConnectorError
    from backend.connector.limits import RateLimiter

    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    for _ in range(300):
        limiter.hit("a")
        now[0] += 10
    with pytest.raises(ConnectorError, match="Daily limit"):
        limiter.hit("a")
    limiter.hit("b")
    now[0] = 86400.0
    limiter.hit("a")


def test_one_log_line_per_call_without_ids_or_payload(mcp, caplog):
    caplog.set_level("WARNING")
    args = _writes(mcp)["edit_exercise"]
    caplog.clear()
    mcp.ok("edit_exercise", **args)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("mcp tool=")]
    assert len(lines) == 1
    assert "tool=edit_exercise" in lines[0] and "dry_run=True outcome=ok" in lines[0]
    assert H.UID not in caplog.text and args["notes"] not in caplog.text and H.CLERK_ID not in caplog.text


def test_tool_list(mcp):
    tools = {t["name"]: t for t in mcp.post("tools/list").json()["result"]["tools"]}
    assert set(tools) == {"get_athlete_context", "get_week", "get_session", "get_history", "suggest_sessions", *WRITES}
    for name, t in tools.items():
        hints = t["annotations"]
        assert hints["openWorldHint"] is False
        assert hints["readOnlyHint"] is (name not in WRITES)
        if name in WRITES:
            assert hints["destructiveHint"] is (name != "add_session")
            assert "today" in t["inputSchema"]["required"]
            assert t["inputSchema"]["properties"]["dry_run"]["default"] is True


def test_instructions_fit(mcp):
    from backend.connector.instructions import INSTRUCTIONS
    r = mcp.post("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert r["instructions"] == INSTRUCTIONS
    assert len(INSTRUCTIONS) <= 1500


def test_a_verifier_error_is_not_a_session(env):
    """The verifier alone, on the claims the SDK reads."""
    import asyncio

    from backend.connector import config
    v = ClerkAccessTokenVerifier(config.load())
    t = asyncio.run(v.verify_token(H.token()))
    assert (t.subject, t.resource, t.scopes) == (H.CLERK_ID, H.URL, ["profile", "offline_access"])
    assert asyncio.run(v.verify_token("not-a-jwt")) is None


# --------------------------------------------------------------------------- #
# Found by the security review (2026-12-18)
# --------------------------------------------------------------------------- #

def _lines(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("mcp tool=")]


def test_calls_the_sdk_refuses_are_counted_and_logged_too(mcp, monkeypatch, caplog):
    monkeypatch.setenv("MCP_RATE_PER_MIN", "3")
    with TestClient(app) as fresh:
        m = H.Mcp(fresh)
        caplog.clear()
        assert m.call("get_week", week_offset=99).error
        m.post("tools/call", {"name": "x\nmcp tool=move_session outcome=ok", "arguments": {}})
        m.post("tools/call", {"arguments": {}})
        assert "Too many calls" in m.refused("get_week")
    assert [x.split()[1] + " " + x.split()[4] for x in _lines(caplog)] == [
        "tool=get_week outcome=invalid_call", "tool=unknown outcome=invalid_call",
        "tool=unknown outcome=invalid_call", "tool=get_week outcome=rate_limited"]
    assert "move_session" not in caplog.text


def test_only_the_methods_of_a_tools_server(mcp, caplog):
    for method in ("prompts/get", "resources/read", "completion/complete", "logging/setLevel", "no/such"):
        r = mcp.post(method, {"name": "forged", "uri": "forged"})
        assert r.json()["error"]["code"] == -32601, method
    assert "forged" not in caplog.text
    for method in ("prompts/list", "resources/list", "resources/templates/list", "ping"):
        assert "result" in mcp.post(method).json(), method  # clients ask for them


def test_a_large_body_is_refused_before_it_is_read(mcp):
    assert mcp.post("tools/call", {"name": "get_session", "arguments": {"date": "x" * 20_000}}).status_code == 413


def test_clerk_answering_garbage_is_503(mcp, monkeypatch):
    def garbage(self):
        return json.loads("<html>")

    monkeypatch.setattr(PyJWKClient, "fetch_data", garbage)
    auth._get_jwk_client.cache_clear()
    assert mcp.post("tools/list").status_code == 503


def test_a_deeply_nested_token_is_401(mcp):
    part = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode()  # noqa: E731
    token = f"{part(json.dumps({'alg': 'RS256', 'kid': 'k', 'typ': 'at+jwt'}).encode())}.{part(b'[' * 200_000)}.AA"
    assert mcp.post("tools/list", bearer=token).status_code == 401


def test_unknown_keys_do_not_make_us_hammer_clerk(mcp, monkeypatch):
    fetched = []

    def fetch(self):
        fetched.append(1)
        self.jwk_set_cache.put(H.jwks())  # as the real one
        return H.jwks()

    monkeypatch.setattr(PyJWKClient, "fetch_data", fetch)
    for i in range(5):
        assert mcp.post("tools/list", bearer=H.token(header={"kid": f"other{i}"})).status_code == 401
    assert len(fetched) <= 2
    assert mcp.post("tools/list").status_code == 200


def test_a_server_that_does_not_start_leaves_the_api_up(env):
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

    def broken(self):
        raise RuntimeError("no")

    env.setattr(StreamableHTTPSessionManager, "run", broken)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert c.post("/mcp", json={}).status_code == 404


# --------------------------------------------------------------------------- #
# What the model is told (review with a model's eyes, 2026-12-18)
# --------------------------------------------------------------------------- #

def test_switched_off_while_running(mcp, env):
    assert mcp.post("tools/list").status_code == 200
    env.delenv("MCP_ENABLED")
    assert mcp.post("tools/list").status_code == 404


def test_a_code_is_of_one_request_one_revision_and_its_effects():
    plan = {"start_date": "2026-03-02", "plan_revision": 4}
    code = P.preview_code("move_session", {"slot": "lunch"}, plan, {"days": []})
    assert code == P.preview_code("move_session", {"slot": "lunch"}, dict(plan), {"days": []})
    assert len({code, P.preview_code("skip_session", {"slot": "lunch"}, plan, {"days": []}),
                P.preview_code("move_session", {"slot": "evening"}, plan, {"days": []}),
                P.preview_code("move_session", {"slot": "lunch"}, {**plan, "plan_revision": 5}, {"days": []}),
                P.preview_code("move_session", {"slot": "lunch"}, {**plan, "start_date": "2026-03-09"}, {"days": []}),
                P.preview_code("move_session", {"slot": "lunch"}, plan, {"days": [1]})}) == 6


def test_a_custom_session_is_edited_in_the_app(mcp):
    day, s = _open(mcp)
    state = deps.load_state(H.UID)
    target = next(d for d in H.days(state["week_plans"][H.iso(NEXT_MONDAY)]) if d["date"] == day)
    for x in target["sessions"]:
        x["is_custom"] = True
    deps.save_state(state, H.UID)
    assert "in the app" in mcp.refused("edit_exercise", date=day, slot=s["slot"], session_ref=s["session_ref"],
                                       exercise_id="x", notes="y", today=T)


def test_the_context_comes_after_the_week_is_built(env):
    """The app builds a week when it is first read: asked for the context
    first, the connector said every key session was missing."""
    deps.save_state(H.athlete_state(), H.UID)
    with TestClient(app) as client:
        m = H.Mcp(client)
        first = m.ok("get_athlete_context")
        m.ok("get_week")
        assert m.ok("get_athlete_context") == first


def test_the_context_names_the_session_that_was_skipped(mcp):
    state = deps.load_state(H.UID)
    last = H.days(state["week_plans"][H.iso(LAST_MONDAY)])
    day = next(d for d in last if d["date"] >= H.iso(H.TODAY - timedelta(days=7)) and not d["sessions"])
    day["sessions"] = [_session(0, "lunch", "regeneration_easy", status="skipped", skipped_session_id="core_training",
                                skipped_original=_session(0, "lunch", "core_training"))]
    deps.save_state(state, H.UID)
    line = next(x for x in mcp.ok("get_athlete_context").splitlines() if x.startswith(f"- {day['date']} lunch"))
    assert "Core" in line and "regeneration" not in line.lower() and line.endswith("(skipped)")


def test_a_past_day_never_logged_is_not_called_planned(mcp):
    sessions = [s for d in mcp.ok("get_week", week_offset=-1)["days"] for s in d.get("sessions") or []]
    assert [s["status"] for s in sessions] == ["done", "not_logged"]


def test_a_skipped_session_points_to_restore(mcp):
    for tool in ("skip_session", "edit_exercise"):
        extra = {"exercise_id": "x", "notes": "y"} if tool == "edit_exercise" else {}
        assert "restore_session" in mcp.refused(tool, date=T, slot="lunch", session_ref="core_training", today=T, **extra)


def _limits_of(m, day, monkeypatch):
    """The engine's guards with one restriction on *day*, and who asked."""
    asked = []

    def build(state, user_id, as_of, *, with_proposals):
        asked.append({d["date"]: [s["session_id"] for s in d["sessions"]]
                      for p in state["week_plans"].values() for d in H.days(p)})
        return {"guards": {"days": [{"date": day, "weekday": "xxx", "finger_max_ok": False, "heavy_pull_ok": True,
                                     "hiit_ok": True, "finger_codes": []}]}}

    monkeypatch.setattr("backend.coach.athlete_block.build_context", build)
    return asked


def test_add_and_suggest_say_the_recovery_limits_of_the_day(mcp, env):
    _limits_of(mcp, T, env)
    offer = mcp.ok("suggest_sessions", date=T)
    assert offer["free_slots"] == ["evening"] and "no max finger work" in offer["recovery_limits"][0]
    preview = mcp.ok("add_session", date=T, slot="evening", session_id=offer["sessions"][0]["session_id"],
                     place=offer["sessions"][0]["places"][0], today=T)
    assert preview["recovery_limits"] == offer["recovery_limits"]


def test_a_moved_session_does_not_count_against_itself(mcp, env):
    day, s = _open(mcp)
    to = next(d["date"] for d in _next_week(mcp) if d["date"] > day and "morning" not in
              [x["slot"] for x in d.get("sessions") or []])
    asked = _limits_of(mcp, to, env)
    preview = mcp.ok("move_session", from_date=day, from_slot=s["slot"], session_ref=s["session_ref"], to_date=to,
                     to_slot="morning", today=T)
    assert "no max finger work" in preview["recovery_limits"][0]
    stored = {d["date"]: [x["session_id"] for x in d["sessions"]]
              for d in H.days(deps.load_state(H.UID)["week_plans"][H.iso(NEXT_MONDAY)])}
    assert s["session_ref"] in stored[day] and s["session_ref"] not in asked[0][day]
