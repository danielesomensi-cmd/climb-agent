"""A340 — the second and last door: two reads that have no REST route.

- :func:`read_account`: the few facts of the state the tools need (places,
  pause, custom names) — never the state itself.
- :func:`athlete_context`: the block the in-app coach gets.

Both are read only, run in a worker thread (storage and engine are sync) and
open their own storage memo.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Set, Tuple

import anyio.to_thread

from backend.connector.errors import ConnectorError

#: The coach block is cut at 3 500 characters for the prompt; here it has the
#: room of one tool answer (R7), minus the recent sessions added below.
_CONTEXT_CHARS = 5000


@dataclass(frozen=True)
class Place:
    id: str  # "home" or a gym_id
    name: str
    location: str  # "home" | "gym", the engine's vocabulary
    equipment: FrozenSet[str]


@dataclass(frozen=True)
class Account:
    paused: bool
    places: Mapping[str, Place]
    home_kit: tuple = ()
    custom_names: Mapping[str, str] = field(default_factory=dict)
    #: ``(date, session_id)`` → how the session felt, from the feedback log
    #: (the weekly report does not carry it).
    felt: Mapping[Tuple[str, str], str] = field(default_factory=dict)

    def place(self, ref: str) -> Place:
        """A place by id or, for a person's sake, by name."""
        wanted = " ".join(str(ref).split()).lower()
        hits = [p for p in self.places.values() if wanted in (p.id.lower(), p.name.lower())]
        if len(hits) != 1:
            known = ", ".join(f"{p.name} ({p.id})" for p in self.places.values())
            raise ConnectorError("unknown_place", f"Unknown place {str(ref)[:60]!r}. Saved places: {known}.")
        return hits[0]

    def label(self, place: Place) -> str:
        """Its name, or its id when two places share the name: either works in
        :meth:`place`."""
        same = [p for p in self.places.values() if p.name.lower() == place.name.lower()]
        return place.name if len(same) == 1 else place.id

    def missing_equipment(self, session_id: str, place: Place) -> Optional[Set[str]]:
        """What *place* lacks for *session_id* (empty: it fits), or None when
        the session is not made for that kind of place. The engine's own check
        of "change gym" (A326), so the connector and the app agree (R4)."""
        from backend.engine.planner_v2 import _SESSION_META
        from backend.engine.replanner_v1 import _venue_check

        if session_id not in _SESSION_META:
            return None
        home = place.location == "home"
        ok, missing = _venue_check(session_id, place.location, set() if home else set(place.equipment),
                                   list(self.home_kit), set(place.equipment) if home else None)
        return set(missing) if ok else None


def _account(state: Mapping[str, Any]) -> Account:
    from backend.engine.equipment_utils import expand_equipment
    from backend.engine.replanner_v1 import _gym_equipment

    equipment = state.get("equipment") or {}
    home_kit = tuple(equipment.get("home") or ())
    places: Dict[str, Place] = {"home": Place("home", "home", "home", frozenset(expand_equipment(home_kit)))}
    for gym in equipment.get("gyms") or []:
        if gym.get("gym_id"):
            places[gym["gym_id"]] = Place(gym["gym_id"], str(gym.get("name") or gym["gym_id"]), "gym",
                                          frozenset(_gym_equipment(gym)))
    return Account(
        paused=bool(((state.get("macrocycle") or {}).get("pause") or {}).get("active_since")),
        places=places,
        home_kit=home_kit,
        custom_names={f"custom_{c['id']}": str(c["name"]) for c in state.get("custom_sessions") or []
                      if isinstance(c, Mapping) and c.get("id") and c.get("name")},
        felt=_felt(state.get("feedback_log") or []),
    )


def _felt(log: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], str]:
    """``"ok"``, or the exercise ratings counted: ``"2 ok, 1 hard"``."""
    out: Dict[Tuple[str, str], str] = {}
    for entry in log:
        ratings = entry.get("exercise_feedback")
        counts = Counter(str(v) for v in ratings.values() if v) if isinstance(ratings, Mapping) else Counter()
        text = ", ".join(f"{n} {label}" for label, n in counts.most_common()) or str(entry.get("difficulty") or "")
        if text:
            out[(str(entry.get("date")), str(entry.get("session_id")))] = text
    return out


def _load(user_id: str) -> Dict[str, Any]:
    from backend.api.deps import load_state

    state = load_state(user_id)
    if not (state.get("macrocycle") or {}).get("phases"):
        raise ConnectorError("no_plan", "This account has no training plan yet: finish the onboarding in the app, "
                                        "https://climbagent.app.")
    return state


async def read_account(user_id: str) -> Account:
    def read() -> Account:
        from backend.engine.storage_memo import request_scope

        with request_scope():
            return _account(_load(user_id))

    return await anyio.to_thread.run_sync(read)


async def athlete_context(user_id: str, day: str) -> str:
    """The text block. It works whatever ``COACH_ATHLETE_CONTEXT`` says."""
    from backend.engine.athlete_context import render_coach_block

    def text(state: Dict[str, Any], ctx: Dict[str, Any]) -> str:
        return (render_coach_block(ctx, max_chars=_CONTEXT_CHARS) + _athlete(state, ctx)
                + _recent(state, ctx.get("recent") or {}))

    return await _with_context(user_id, day, text)


async def day_limits(user_id: str, today: str, day: str, *,
                     without: Optional[Tuple[str, str, str]] = None) -> List[str]:
    """What the engine advises against on *day* (fingers, pulling, HIIT). The
    app's answer to an add or a move does not say it. *without*: the
    ``(date, slot, session_id)`` being moved, or it would count against itself."""
    from backend.engine.athlete_context import _restricted_days_en, day_guard

    def lines(state: Dict[str, Any], ctx: Dict[str, Any]) -> List[str]:
        row = day_guard(ctx, day)
        return [x[2:] for x in _restricted_days_en({"guards": {"days": [row]}}, 1)] if row else []

    return await _with_context(user_id, today, lines, without=without)


async def _with_context(user_id: str, day: str, use: Callable[[Dict[str, Any], Dict[str, Any]], Any], *,
                        without: Optional[Tuple[str, str, str]] = None) -> Any:
    def read() -> Any:
        from fastapi import HTTPException

        from backend.api.deps import require_active_subscription
        from backend.coach.athlete_block import build_context
        from backend.engine.storage_memo import request_scope

        try:
            require_active_subscription(user_id)  # the coach route has it (R5)
        except HTTPException:
            raise ConnectorError("subscription_required", "A climb-agent subscription is required — open "
                                                          "https://climbagent.app.", status=402) from None
        with request_scope():
            state = _load(user_id)
            if without:
                state = _without(state, *without)
            return use(state, build_context(state, user_id, day, with_proposals=without is None))

    return await anyio.to_thread.run_sync(read)


def _without(state: Dict[str, Any], day: str, slot: str, session_id: str) -> Dict[str, Any]:
    state = deepcopy(state)
    for plan in [*(state.get("week_plans") or {}).values(), state.get("current_week_plan") or {}]:
        for d in (d for w in plan.get("weeks") or [] for d in w.get("days") or [] if d.get("date") == day):
            d["sessions"] = [s for s in d.get("sessions") or []
                             if (s.get("slot"), s.get("session_id")) != (slot, session_id)]
    return state


def _athlete(state: Mapping[str, Any], ctx: Mapping[str, Any]) -> str:
    from backend.engine.athlete_context import _grades_en

    weight = (ctx.get("anchors") or {}).get("bodyweight_kg")
    edges = sorted({m["edge_mm"] for m in (ctx.get("maxima") or {}).values() if m and m.get("edge_mm")})
    limits = (ctx.get("limits") or {}).get("active_flags") or []
    facts = [f"bodyweight {weight:g} kg" if weight else "", _grades_en(state),
             f"hangs on a {'/'.join(f'{e:g}' for e in edges)} mm edge" if edges else "",
             "active limitations: " + (", ".join(map(str, limits)) or "none recorded")]
    return "\nAthlete: " + "; ".join(f for f in facts if f)


def _recent(state: Mapping[str, Any], recent: Mapping[str, Any]) -> str:
    from backend.connector.projections import session_name
    from backend.engine.stimulus import iter_plan_days

    account = _account(state)
    # The engine's list has ids, and a skipped session under its stand-in's.
    names = {(d, s.get("slot"), s.get("session_id")): session_name(s, account)
             for d, day, _ in iter_plan_days(state) for s in day.get("sessions") or []}
    lines = [f"- {s['date']} {s.get('slot') or ''}: "
             f"{names.get((s['date'], s.get('slot'), s.get('session_id'))) or s.get('name') or s.get('session_id')} "
             f"({'not logged' if s.get('missed') else s.get('status')})" for s in recent.get("sessions") or []]
    lines += [f"- {o['date']} outdoor, {o.get('spot')}: {o.get('sent')} of {o.get('routes')} routes sent"
              for o in recent.get("outdoor") or []]
    return "\nSessions of the last 7 days, outdoor days of the last 14:\n" + "\n".join(lines) if lines else ""
