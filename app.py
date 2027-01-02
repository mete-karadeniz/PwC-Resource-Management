"""Starts the application: python app.py. It brings the parts together; the code of the pages is in pages/ and in the
modules beside it."""

import commands  # noqa: F401 (adds the terminal commands)

# The Hub is spread over several files; importing them adds their addresses to its blueprint.
import hub_dashboard  # noqa: F401
import hub_history  # noqa: F401
import hub_report  # noqa: F401
import hub_tasks  # noqa: F401
import hub_team  # noqa: F401

# The pages of the plan add themselves to the app.
from pages import (  # noqa: F401
    account,
    activity_page,
    booking_import,
    bookings_api,
    columns,
    dashboard,
    guide,
    history,
    icons,
    layout,
    plan,
    record_import,
    records,
    requests,
    search,
    settings,
    team_api,
)

from advice import advice
from backup import keep_copies
from core import app
from features import features
from hub import hub
from notice import ENABLED, TEXTS, notice
from scenarios import scenarios
from schema import init_planner_schema, seed_data
from space_pages import space
from supply import supply

app.jinja_env.globals.update(demo_notice=ENABLED, legal_texts=TEXTS)
if ENABLED:
    app.register_blueprint(notice)  # First, so that its question comes before the sign-in of the other parts.
for part in (hub, features, advice, scenarios, supply, space):
    app.register_blueprint(part)


if __name__ == '__main__':
    with app.app_context():
        init_planner_schema()
        seed_data()
    keep_copies(app)
    app.run(host='127.0.0.1', port=5000)
