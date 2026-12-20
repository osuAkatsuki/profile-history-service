#!/usr/bin/env python3
from __future__ import annotations

import uvicorn

from app.common import settings

try:
    __import__("uvloop").install()
except ImportError:
    pass


def main() -> int:
    # run the server
    uvicorn.run(
        "app.api_boot:api",
        host=settings.APP_HOST,
        port=settings.APP_PORT,
        reload=settings.APP_ENV in ("staging", "local"),
        server_header=False,
        date_header=False,
        # nginx keeps idle connections open for an hour, and has to close them before this does.
        timeout_keep_alive=2 * 60 * 60,
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
