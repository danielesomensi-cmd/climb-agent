"""A332 — treadmill settings log: what the athlete ran at last time.

- ``GET /api/cardio-log/last?exercise_id=…`` — for each exercise asked for
  (repeat the parameter; none = every catalog exercise that logs settings),
  the incline / speed recorded in its most recent done session.

Read-only. The settings are stored with the session's own actuals
(``actual_exercises[].cardio``, written by ``POST /api/feedback``) and this
endpoint is a read over them: hot weeks first, and only for an exercise they
do not hold, the week archive of the last ``LOOKBACK_DAYS`` (A221 moves a past
week to the cold store after about two weeks). An archive that cannot be read
is not an error: the answer is what the hot weeks hold.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query

from backend.api import ladder_archive as _ladder_archive
from backend.api.deps import get_user_id, load_state
from backend.engine import cardio_log
from backend.engine.adaptive_replan import load_exercises_by_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cardio-log", tags=["cardio-log"])

#: How far back the archive is read for an exercise the hot weeks do not hold.
LOOKBACK_DAYS = 365
#: Cap on the ids one request may ask for (a session has a handful of rows).
MAX_IDS = 20


@router.get("/last")
def get_last(
    exercise_id: Optional[List[str]] = Query(default=None),
    user_id: Optional[str] = Depends(get_user_id),
) -> Dict[str, Any]:
    catalog = load_exercises_by_id()
    asked = list(dict.fromkeys(exercise_id or []))[:MAX_IDS]
    if asked:
        wanted = [e for e in asked if cardio_log.log_fields(catalog.get(e))]
    else:
        wanted = [eid for eid, ex in catalog.items() if cardio_log.log_fields(ex)]
    if not wanted:
        return {"last": {}}

    state = load_state(user_id)
    found = cardio_log.last_settings(state, wanted)
    missing = [e for e in wanted if e not in found]
    if missing:
        start = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat()
        try:
            archived = _ladder_archive.read_range(user_id, start, _ladder_archive.OPEN_END)
        except Exception:
            logger.warning("A332: week archive unavailable — last cardio settings from hot weeks only (user=%s)",
                           user_id, exc_info=True)
            archived = None
        if archived:
            found.update(cardio_log.last_settings(state, missing, archived))
    return {"last": found}
