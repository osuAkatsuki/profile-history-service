#!/usr/bin/env python3.10
# To run it you need to:
# `cd path/to/profile-history-service && python -m app.workers.cronjobs.crawler`
from __future__ import annotations

import asyncio
import datetime
import time
from typing import TypedDict

import aioredis

from app.common import settings
from app.services import database

USERS_PER_BATCH = 1000
# After this many days without gaining pp, players aren't on the leaderboards any more.
ACTIVE_DAYS = 60


class PartialUser(TypedDict):
    id: int
    privileges: int
    country: str


class ModeStats(TypedDict):
    pp: int
    latest_pp_awarded: int


class Ranks(TypedDict):
    rank: int
    country_rank: int | None


class Record(TypedDict):
    user_id: int
    mode: int
    pp: int
    rank: int
    country_rank: int | None


UserAndMode = tuple[int, int]

redis: aioredis.Redis
db: database.Database

redis_map = {
    0: ("leaderboard", "std"),
    1: ("leaderboard", "taiko"),
    2: ("leaderboard", "ctb"),
    3: ("leaderboard", "mania"),
    4: ("relaxboard", "std"),
    5: ("relaxboard", "taiko"),
    6: ("relaxboard", "ctb"),
    8: ("autoboard", "std"),
}


async def fetch_stats(first_id: int, last_id: int) -> dict[UserAndMode, ModeStats]:
    """Returns the pp of these players, and the time of their last pp gain, for every mode."""
    rows = await db.fetch_all(
        """
        SELECT `user_id`, `mode`, `pp`, `latest_pp_awarded`
        FROM `user_stats`
        WHERE `user_id` BETWEEN :first_id AND :last_id
        """,
        {"first_id": first_id, "last_id": last_id},
    )
    return {
        (row["user_id"], row["mode"]): {
            "pp": row["pp"],
            "latest_pp_awarded": row["latest_pp_awarded"],
        }
        for row in rows
    }


async def fetch_last_ranks(first_id: int, last_id: int) -> dict[UserAndMode, Ranks]:
    """Returns the ranks that were last saved of these players, of the modes that have any."""
    rows = await db.fetch_all(
        """
        SELECT `user_id`, `mode`, `rank`, `country_rank`
        FROM `user_profile_history`
        INNER JOIN (
            SELECT `user_id`, `mode`, MAX(`captured_at`) AS `captured_at`
            FROM `user_profile_history`
            WHERE `user_id` BETWEEN :first_id AND :last_id
            GROUP BY `user_id`, `mode`
        ) AS `newest` USING (`user_id`, `mode`, `captured_at`)
        """,
        {"first_id": first_id, "last_id": last_id},
    )
    return {
        (row["user_id"], row["mode"]): {
            "rank": row["rank"],
            "country_rank": row["country_rank"],
        }
        for row in rows
    }


async def fetch_current_ranks(
    players: list[tuple[PartialUser, int]],
) -> dict[UserAndMode, Ranks]:
    """Returns the ranks on the leaderboards of these players in these modes. 0 is for none."""
    async with redis.pipeline(transaction=False) as pipe:
        for user, mode in players:
            redis_key, mode_name = redis_map[mode]
            leaderboard = f"ripple:{redis_key}:{mode_name}"
            for key in (leaderboard, f"{leaderboard}:{user['country'].lower()}"):
                # A pipeline only sends its commands when it's executed.
                pipe.zrevrank(key, user["id"])  # type: ignore[unused-awaitable]
        places = await pipe.execute()

    ranks = [0 if place is None else place + 1 for place in places]
    return {
        (user["id"], mode): {"rank": rank, "country_rank": country_rank}
        for (user, mode), rank, country_rank in zip(
            players,
            ranks[::2],
            ranks[1::2],
            strict=True,
        )
    }


def is_on_leaderboards(user: PartialUser, stats: ModeStats, now: float) -> bool:
    inactive_days = (now - stats["latest_pp_awarded"]) / 60 / 60 / 24
    return inactive_days <= ACTIVE_DAYS and bool(user["privileges"] & 1)


async def save(records: list[Record]) -> None:
    captured_at = datetime.datetime.now()
    places = ", ".join(
        f"(:user_id_{i}, :mode_{i}, :pp_{i}, :rank_{i}, :country_rank_{i}, :captured_at)"
        for i in range(len(records))
    )
    values = {
        f"{column}_{i}": value
        for i, record in enumerate(records)
        for column, value in record.items()
    }
    await db.execute(
        f"""
        INSERT INTO `user_profile_history`
        (`user_id`, `mode`, `pp`, `rank`, `country_rank`, `captured_at`)
        VALUES {places}
        """,
        {**values, "captured_at": captured_at},
    )


async def gather_profile_histories(users: list[PartialUser]) -> None:
    """The users have to be all of those between the first and the last one's id, sorted by it."""
    now = int(time.time())
    first_id, last_id = users[0]["id"], users[-1]["id"]
    stats = await fetch_stats(first_id, last_id)
    last_ranks = await fetch_last_ranks(first_id, last_id)
    current_ranks = await fetch_current_ranks(
        [
            (user, mode)
            for user in users
            for mode in redis_map
            if is_on_leaderboards(user, stats[user["id"], mode], now)
        ],
    )

    # Who isn't on the leaderboards any more keeps the ranks that they had last.
    ranks = last_ranks | current_ranks
    records: list[Record] = [
        {
            "user_id": user["id"],
            "mode": mode,
            "pp": stats[user["id"], mode]["pp"],
            **ranks[user["id"], mode],
        }
        for user in users
        for mode in redis_map
        if (user["id"], mode) in ranks
    ]
    records = [record for record in records if record["rank"] or record["pp"]]
    if records:
        await save(records)


async def async_main() -> int:
    global redis, db

    redis = await aioredis.from_url(  # type: ignore[no-untyped-call]
        f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}",
    )
    db = database.Database(
        read_dsn="mysql+asyncmy://{username}:{password}@{host}:{port}/{db}".format(
            username=settings.READ_DB_USER,
            password=settings.READ_DB_PASS,
            host=settings.READ_DB_HOST,
            port=settings.READ_DB_PORT,
            db=settings.READ_DB_NAME,
        ),
        write_dsn="mysql+asyncmy://{username}:{password}@{host}:{port}/{db}".format(
            username=settings.WRITE_DB_USER,
            password=settings.WRITE_DB_PASS,
            host=settings.WRITE_DB_HOST,
            port=settings.WRITE_DB_PORT,
            db=settings.WRITE_DB_NAME,
        ),
    )
    await db.connect()

    rows = await db.fetch_all(
        """
        SELECT `id`, `privileges`, `country`
        FROM `users`
        ORDER BY `id`
        """,
    )
    users: list[PartialUser] = [
        {"id": row["id"], "privileges": row["privileges"], "country": row["country"]}
        for row in rows
    ]
    for start in range(0, len(users), USERS_PER_BATCH):
        await gather_profile_histories(users[start : start + USERS_PER_BATCH])

    await db.disconnect()
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(async_main())
    raise SystemExit(exit_code)
