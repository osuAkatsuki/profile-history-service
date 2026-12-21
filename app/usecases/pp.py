from __future__ import annotations

import datetime

from app.common.context import Context
from app.models.pp import PPCapture
from app.models.pp import PPHistory
from app.repositories.pp import PPRepo
from app.usecases import history


async def fetch_many(
    ctx: Context,
    user_id: int,
    mode: int,
    days: int | None,
) -> PPHistory:
    """
    Returns the records of some days, or, without days, the last 89 of them. One from now is added in the api.
    """
    repo = PPRepo(ctx)
    if days is None:
        resp = await repo.fetch_many(user_id, mode)
    else:
        records = await repo.fetch_last_days(
            user_id,
            mode,
            days,
            limit=days * history.RECORDS_PER_DAY_AT_MOST,
        )
        resp = history.of_days(records, days)

    resp = resp[::-1]  # swap it so its in right order.

    data_structure = {"user_id": user_id, "mode": mode, "captures": resp}

    return PPHistory.from_mapping(data_structure)


async def fetch_current(
    ctx: Context,
    user_id: int,
    mode: int,
) -> PPCapture | None:
    params = {
        "user_id": user_id,
        "mode": mode,
    }
    current_pp = await ctx.db.fetch_val(
        """
        SELECT `pp`
        FROM `user_stats`
        WHERE `user_id` = :user_id
        AND `mode` = :mode
        """,
        params,
    )

    if not current_pp:
        return None

    current_pp_captured_at = datetime.datetime.now()
    data_structure = {"captured_at": current_pp_captured_at, "pp": current_pp}

    return PPCapture.from_mapping(data_structure)
