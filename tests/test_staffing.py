from app import app
from database import db
from models import (
    Workspace,
    User,
    Person,
    PersonDepartment,
    Title,
    Unit,
    Engagement,
    Booking,
    AppSettings,
    StaffingDemand,
    BookingAudit,
)
from werkzeug.security import generate_password_hash
from bs4 import BeautifulSoup
from datetime import date

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
with app.app_context():
    db.create_all()
    db.session.add_all(
        [
            Workspace(id=1, name='Test', code='TEST'),
            Workspace(id=2, name='Other', code='OTHER'),
            Unit(workspace_id=1, short_name='FS', long_name='FS'),
            Unit(workspace_id=1, short_name='TR', long_name='TR'),
            Title(workspace_id=1, name='Senior', sort_order=1),
            Title(workspace_id=1, name='Manager', sort_order=0),
            Engagement(id=1, workspace_id=1, name='Audit', client='Bank', category='FS'),
            Engagement(id=2, workspace_id=1, name='Tax', category='TR'),
            Engagement(id=9, workspace_id=2, name='Secret', category='FS'),
        ]
    )
    for uid, name, role in [(1, 'boss', 'admin'), (2, 'second', 'admin'), (3, 'viewer', 'user')]:
        db.session.add(
            User(
                id=uid,
                username=name,
                password=generate_password_hash('test-only'),
                display_name=name.title(),
                role=role,
                workspace_id=1,
            )
        )
    for pid, name, title, unit in [
        (1, 'Ada', 'Senior', 'FS'),
        (2, 'Bora', 'Senior', 'FS'),
        (3, 'Can', 'Manager', 'FS'),
        (4, 'Derya', 'Senior', 'TR'),
        (5, 'Ece', 'Senior', 'FS'),
    ]:
        db.session.add(Person(id=pid, workspace_id=1, name=name, title=title, is_active=pid != 5))
        db.session.add(PersonDepartment(person_id=pid, department=unit))
    db.session.add(Person(id=90, workspace_id=2, name='Outsider', title='Senior'))
    db.session.add_all(
        [
            Booking(person_id=1, engagement_id=2, week_start=date(2027, 6, 7), hours=30),
            Booking(person_id=2, engagement_id=2, week_start=date(2027, 6, 7), hours=8),
        ]
    )
    db.session.commit()
    AppSettings.set(1, 'week_start', '2027-05-31')
    AppSettings.set(1, 'week_end', '2027-08-30')


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


with app.app_context():
    pass
boss, second, viewer = client('boss'), client('second'), client('viewer')


def ok(c, path, args):
    r = c.post(path, json=args)
    assert r.status_code == 200, (path, r.status_code, r.json)
    return r.json


def bad(c, path, args, code):
    r = c.post(path, json=args)
    assert r.status_code == code, (path, r.status_code, r.json)
    return r.json


def page(c, path):
    r = c.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return BeautifulSoup(r.data, 'html.parser')


def names(doc):
    return [a.get_text(strip=True) for a in doc.select('.staff-table .person-link')]


find = '/search?tab=find&title=Senior&unit=FS&start=2027-06-02&weeks=2&hours=24'
doc = page(viewer, find)
assert names(doc) == ['Bora', 'Ada'], names(doc)
assert (
    'Tam uygun' in doc.select('.staff-table tbody tr')[0].text
    and '1/2 hafta' in doc.select('.staff-table tbody tr')[1].text
)
assert [s.text for s in doc.select('.staff-table tbody tr')[1].select('.staff-slot')] == ['40', '10']
assert not doc.select('[data-assign]') and page(boss, find + '&engagement=1').select('[data-assign]')
assert names(page(boss, '/search?tab=find&start=2027-06-02&weeks=1&hours=40')) == ['Can', 'Ada', 'Bora', 'Derya']
for query in [
    'start=2020-01-01&weeks=2&hours=8',
    'start=x&weeks=2&hours=8',
    'start=2027-06-07&weeks=99&hours=8',
    'start=2027-06-07&weeks=2&hours=nan',
    'start=2027-06-07&weeks=2&hours=0',
]:
    assert page(boss, '/search?tab=find&' + query).select_one('[role=alert]').text.strip(), query
assert page(boss, '/search?q=Ada').select_one('.search-card') and page(boss, '/search').select_one(
    '.search-placeholder'
)
print('PASS: available people are ranked by weeks that fit, then free hours; bad periods explain themselves.')

demand = dict(
    engagement_id=1,
    title='Senior',
    people_count=2,
    start='2027-06-01',
    weeks=2,
    hours=24,
    booking_type='ghost',
    note='İngilizce',
)
did = ok(boss, '/api/demand', demand)['id']
bad(viewer, '/api/demand', demand, 403)
for change in [
    dict(engagement_id=9),
    dict(title='Nope'),
    dict(people_count=0),
    dict(hours=0),
    dict(weeks=0),
    dict(start=''),
]:
    bad(boss, '/api/demand', dict(demand, **change), 400)
from bookings import demand_fill
from models import StaffingDemand as D


def state():
    with app.app_context():
        d = db.session.get(D, did)
        from flask_login import login_user

        with app.test_request_context():
            login_user(db.session.get(User, 1))
            got = demand_fill().get(did, 0)
    doc = page(boss, '/demands')
    row = doc.select_one(f'[data-demand="{did}"]')
    return f'{got} / {d.people_count}', row.select('.badge')[-1].text


assert state() == ('0 / 2', 'Bekliyor')
doc = page(boss, f'/search?tab=find&demand={did}')
assert (
    doc.select_one('#find-remaining').text == '2'
    and names(doc) == ['Bora', 'Ada']
    and doc.select_one('.staff-table')['data-type'] == 'ghost'
)
assign = dict(person_id=2, engagement_id=1, start='2027-05-31', weeks=2, hours=24, booking_type='ghost', demand_id=did)
first = ok(boss, '/api/staffing/assign', assign)
assert first['remaining'] == 1
bad(boss, '/api/staffing/assign', assign, 409)
ada = dict(assign, person_id=1)
assert bad(boss, '/api/staffing/assign', ada, 409)['over'] == 1
with app.app_context():
    assert Booking.query.filter_by(person_id=1, engagement_id=1).count() == 0
last = ok(boss, '/api/staffing/assign', dict(ada, allow_over=True))
assert last['remaining'] == 0 and state() == ('2 / 2', 'Karşılandı')
assert bad(boss, '/api/staffing/assign', dict(assign, person_id=3), 409)['stale']
ok(boss, '/api/booking/undo', {'token': last['undo_token']})
assert state() == ('1 / 2', 'Bekliyor')
preview = ok(boss, '/api/engagement/1/replace-person', dict(source_id=2, target_id=3))
moved = ok(
    boss, '/api/engagement/1/replace-person', dict(source_id=2, target_id=3, preview_token=preview['preview_token'])
)
assert state() == ('1 / 2', 'Bekliyor')
ok(boss, '/api/booking/undo', {'token': moved['undo_token']})
assert state() == ('1 / 2', 'Bekliyor')
for args in [
    dict(person_id=5),
    dict(person_id=90),
    dict(engagement_id=9),
    dict(engagement_id=2),
    dict(start='2027-07-05'),
    dict(hours=0),
]:
    bad(boss, '/api/staffing/assign', dict(assign, person_id=3, **{}) | args, 400)
bad(viewer, '/api/staffing/assign', assign, 403)
bad(boss, f'/api/demand/{did}/reject', {}, 400)
ok(boss, f'/api/demand/{did}/reject', {'reason': 'Gerek kalmadı'})
assert state()[1] == 'Reddedildi'
bad(boss, '/api/staffing/assign', ada, 400)
ok(boss, f'/api/demand/{did}/reopen', {})
assert viewer.post(f'/api/demand/{did}/delete', json={}).status_code == 403
print('PASS: demands open, fill, reopen on undo, follow a replaced person, and stay inside the workspace.')

cell = dict(person_id=2, engagement_id=1, week_start='2027-05-31')
seen = dict(hours=24, booking_type='ghost', note=None)
ok(second, '/api/booking', dict(cell, hours=16, expected=seen))
stale = bad(boss, '/api/booking', dict(cell, hours=32, expected=seen), 409)
assert stale['stale'] and 'Second' in stale['error'] and '24 → 16' in stale['error']
bad(
    boss,
    '/api/booking/bulk',
    {
        'bookings': [
            dict(cell, hours=32, expected=seen),
            dict(cell, week_start='2027-06-14', hours=8, expected=dict(hours=0)),
        ]
    },
    409,
)
with app.app_context():
    assert (
        Booking.query.filter_by(**dict(cell, week_start=date(2027, 5, 31))).one().hours == 16
        and not Booking.query.filter_by(person_id=2, week_start=date(2027, 6, 14)).first()
    )
ok(boss, '/api/booking', dict(cell, hours=20, expected=dict(seen, hours=16)))
ok(boss, '/api/booking', dict(cell, hours=20))
ok(boss, '/api/booking/daily', dict(cell, hours=[8, 8, 0, 0, 0], expected=dict(weekly=20, daily=[0] * 5)))
assert bad(
    second, '/api/booking/daily', dict(cell, hours=[4, 4, 0, 0, 0], expected=dict(weekly=20, daily=[0] * 5)), 409
)['stale']
# Days above the booking of the week are refused, unless the person agreed to raise the week.
over = dict(cell, hours=[8, 8, 8, 0, 0], expected=dict(weekly=20, daily=[8, 8, 0, 0, 0]))
for extra in ({}, {'raise_weekly': False}, {'raise_weekly': 'evet'}):
    assert 'aşamaz' in bad(boss, '/api/booking/daily', dict(over, **extra), 400)['error']
raised = ok(boss, '/api/booking/daily', dict(over, raise_weekly=True))
bad(boss, '/api/booking/daily', dict(cell, hours=[8, 8, 4, 0, 0], expected=dict(weekly=20, daily=[8, 8, 8, 0, 0])), 409)
ok(boss, '/api/booking/undo', dict(token=raised['undo_token']))
assert bad(boss, '/api/booking/daily', over, 400)
bad(boss, '/api/booking', dict(cell, hours=1, expected='x'), 400)
print('PASS: an edit based on an outdated cell is refused and names who changed it; nothing is half-saved.')

doc = page(boss, '/history')
text = doc.get_text(' ', strip=True)
for part in [
    'Uygun kişi atama',
    'Geri alma',
    'Kişi değiştirme',
    'Saat girişi',
    'Günlere dağıtma',
    '24 → 16 sa',
    'Second',
]:
    assert part in text, part
assert viewer.get('/history').status_code == 302
assert 'Second' not in [r.select('td')[1].text for r in page(boss, '/history?user=1').select('tbody tr')]
assert (
    page(boss, '/history?q=Bora').select('tbody tr')
    and not page(boss, '/history?q=%25').select('tbody tr')
    and not page(boss, '/history?to=2001-01-01').select('tbody tr')
)
with app.app_context():
    count = BookingAudit.query.count()
bad(boss, '/api/booking', dict(cell, hours=999), 400)
ok(boss, '/api/booking', dict(cell, hours=20))
with app.app_context():
    assert BookingAudit.query.count() == count
assert boss.delete('/api/person/2').status_code == 200 and state() == ('0 / 2', 'Bekliyor')
text = page(boss, '/history?q=Bora').get_text(' ', strip=True)
assert 'Kişi silindi' in text and 'Uygun kişi atama' in text
assert boss.delete('/api/engagement/1').status_code == 200
with app.app_context():
    assert StaffingDemand.query.count() == 0
assert 'Engagement silindi' in page(boss, '/history?q=Audit').text
print(
    'PASS: history covers every write path, survives deletions, ignores failed or empty saves, and is hidden from viewers.'
)
with app.app_context():
    db.session.get(User, 3).person_id = 1
    db.session.commit()  # Users see the jobs they are booked on.
for path in [
    '/merge',
    '/unit/FS',
    '/availability',
    '/dashboard',
    '/search/person/1',
    '/search/engagement/2',
    '/demands',
]:
    for c in (boss, viewer):
        if path != '/demands' or c is boss:
            page(c, path)
print('PASS: all pages render for admins and viewers.')

from datetime import date as _date
from access import grid_day

for cookie, shown in ((None, '04/01'), ('mon', 'Oca 04'), ('dmy', '04/01'), ('x', '04/01')):
    with app.test_request_context('/', headers={'Cookie': f'planner_dates={cookie}'} if cookie else {}):
        assert grid_day(_date(2027, 1, 4)) == shown, cookie
print('PASS: dates in the grids follow the personal setting, and an unknown value falls back to day/month.')
