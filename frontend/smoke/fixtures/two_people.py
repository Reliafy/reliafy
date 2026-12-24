"""The app for the tests that need two signed-in people (teamhandover.spec.js).

The suite's own server (smoke/serve.mjs) has sign-in off: one fixed user, an operator, with no plans.
This one has two ordinary accounts, Sam on Pro and Mia on Free, and plans in force. Which one a
browser is comes from its ``smoke_as`` cookie ("sam" or "mia"). Everything is in memory and starts
empty; it listens on this machine only.

    python smoke/fixtures/two_people.py <port>      # from frontend/, with a built dist
"""
import logging
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PEOPLE = {
    who: {"uid": f"smoke-{who}", "name": who.capitalize(), "email": f"{who}@example.org", "email_verified": True}
    for who in ("sam", "mia")
}


def main(port: int) -> None:
    # AUTH_DISABLED only while the app loads, so it looks for no sign-in service.
    os.environ.update(AUTH_DISABLED="true", BILLING_ENABLED="true", SEED_SAMPLES="false",
                      EXTENSIONS_DISABLED="true", PUSH_ERROR_ALERTS="false", MPLBACKEND="Agg")
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)

    import uvicorn
    from fastapi import Request

    from backend import config
    from backend.auth import get_current_user
    from backend.db import get_db
    from backend.main import app
    from backend.services import billing

    config.AUTH_DISABLED = False
    logging.disable(logging.INFO)  # the suite's own output stays readable; a failure still shows

    def person(request: Request) -> dict:
        return dict(PEOPLE.get(request.cookies.get("smoke_as"), PEOPLE["sam"]))

    app.dependency_overrides[get_current_user] = person
    billing.set_plan(get_db(), PEOPLE["sam"]["uid"], "pro")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", timeout_keep_alive=120)


if __name__ == "__main__":
    main(int(sys.argv[1]))
