"""A340 — the second and last door: two reads that have no REST route.

- :func:`read_account`: the few facts of the state the tools need (places,
  pause, custom names) — never the state itself.
- :func:`athlete_context`: the block the in-app coach gets.

Both are read only, run in a worker thread (storage and engine are sync) and
open their own storage memo.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, Mapping, Optional, Set, Tuple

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
            raise ConnectorError("unknown_place", f"Unknown place {ref!r}. Saved places: {known}.")
        return hits[0]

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

    def read() -> str:
        from fastapi import HTTPException

        from backend.api.deps import require_active_subscription
        from backend.coach.athlete_block import build_context
        from backend.engine.athlete_context import render_coach_block
        from backend.engine.storage_memo import request_scope

        try:
            require_active_subscription(user_id)  # the coach route has it (R5)
        except HTTPException:
            raise ConnectorError("subscription_required", "A climb-agent subscription is required — open "
                                                          "https://climbagent.app.", status=402) from None
        with request_scope():
            ctx = build_context(_load(user_id), user_id, day, with_proposals=True)
            return render_coach_block(ctx, max_chars=_CONTEXT_CHARS) + _recent(ctx.get("recent") or {})

    return await anyio.to_thread.run_sync(read)


def _recent(recent: Mapping[str, Any]) -> str:
    lines = [f"- {s['date']} {s.get('slot') or ''}: {s.get('name') or s.get('session_id')} "
             f"({'not done' if s.get('missed') else s.get('status')})" for s in recent.get("sessions") or []]
    lines += [f"- {o['date']} outdoor, {o.get('spot')}: {o.get('sent')} of {o.get('routes')} routes sent"
              for o in recent.get("outdoor") or []]
    return "\nLast 7 days (outdoor: 14):\n" + "\n".join(lines) if lines else ""
