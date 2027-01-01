"""Made-up data: it fits the workspace, and removing it leaves exactly what was there before."""

import os

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import Booking, DailyAllocation, Engagement, Person  # noqa: E402
from schema import init_planner_schema, seed_data  # noqa: E402

run = lambda *words: app.test_cli_runner().invoke(args=['test-data', *words])
everything = lambda: {
    t.name: sorted(tuple(map(str, row)) for row in db.session.execute(t.select())) for t in db.metadata.sorted_tables
}
with app.app_context():
    init_planner_schema()
    seed_data()
    before = everything()
done = run('1', '--people', '60', '--engagements', '40')
assert done.exit_code == 0 and '60 kişi, 40 engagement' in done.output, done.output
assert run('1').exit_code and run('9').exit_code
with app.app_context():
    made = Person.query.filter(Person.guid.startswith('TEST-'))
    jobs = Engagement.query.filter(Engagement.ipower_code.startswith('TEST-'))
    assert made.count() == 60 and all(p.get_departments() and p.title for p in made)
    assert jobs.count() == 40 and all(j.get_units() == [j.category] and j.bookings for j in jobs)
    assert all(b.week_start.weekday() == 0 and 0 < b.hours <= 40 for b in Booking.query)
    spread = {}
    for row in DailyAllocation.query:
        spread[row.booking_id] = spread.get(row.booking_id, 0) + row.hours
    assert all(round(total, 2) <= db.session.get(Booking, bid).hours for bid, total in spread.items())
print('PASS: every made-up person and engagement is complete, and days never exceed their week.')

assert '60 uydurma kişi ve 40 uydurma engagement silindi' in run('1', '--remove').output
with app.app_context():
    assert everything() == before
print('PASS: removing it leaves the other records exactly as they were.')
