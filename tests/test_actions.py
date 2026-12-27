from datetime import date
from bs4 import BeautifulSoup
from werkzeug.security import generate_password_hash
from app import app
from database import db
from models import (
    Workspace,
    User,
    Person,
    Title,
    Unit,
    Engagement,
    Booking,
    AppSettings,
    BookingAudit,
    PersonDepartment,
    StaffingDemand,
)

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
with app.app_context():
    db.create_all()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Workspace(id=2, name='B', code='B'),
            Unit(id=1, workspace_id=1, short_name='FS', long_name='F', sort_order=3),
            Unit(id=2, workspace_id=1, short_name='TR', long_name='T', sort_order=3),
            Unit(id=9, workspace_id=2, short_name='X', long_name='X'),
            Title(id=1, workspace_id=1, name='Manager'),
            Title(id=2, workspace_id=1, name='Partner'),
            Title(id=3, workspace_id=1, name='Analyst'),
            Person(id=1, workspace_id=1, name='Ada', title='Manager'),
            Engagement(id=1, workspace_id=1, name='Audit', category='FS'),
            Engagement(id=2, workspace_id=1, name='Tax', category='FS'),
        ]
        + [
            User(username=r, password=generate_password_hash('test-only'), display_name=r, role=r, workspace_id=1)
            for r in ('admin', 'resourcer', 'planner')
        ]
    )
    db.session.add_all(
        [
            Person(id=7, workspace_id=1, name='Rs', title='Manager', is_active=False),
            PersonDepartment(person_id=7, department='FS'),
        ]
    )
    db.session.flush()
    User.query.filter_by(username='resourcer').one().person_id = 7
    db.session.commit()
    AppSettings.set(1, 'week_start', '2027-04-19')
    AppSettings.set(1, 'week_end', '2027-05-31')


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


admin, res, plan = map(client, ('admin', 'resourcer', 'planner'))


def post(c, path, data, status=200):
    r = c.post(path, json=data)
    assert r.status_code == status, (path, r.status_code, r.json)
    return r.json


W = ['2027-04-19', '2027-04-26', '2027-05-03']


def row(i, **extra):
    return dict(person_id=1, engagement_id=1, week_start=W[i], **extra)


def state():
    with app.app_context():
        return {
            b.week_start.isoformat(): (
                b.hours,
                b.booking_type,
                b.note,
                [d.hours for d in sorted(b.daily_allocations, key=lambda d: d.day)],
            )
            for b in Booking.query.filter_by(engagement_id=1)
        }


act = lambda action, rows, status=200, c=res: post(c, '/api/booking/action', dict(action=action, bookings=rows), status)
for i, hours in enumerate((40, 42.01, 8)):
    post(res, '/api/booking', row(i, hours=hours, note=f'n{i}', booking_type='ghost'))
post(res, '/api/booking', dict(row(0, hours=11), engagement_id=2))

done = act('even', [row(0), row(1)])
assert done['done'] == 2 and state()[W[1]][3] == [8.41, 8.4, 8.4, 8.4, 8.4] and state()[W[0]][3] == [8] * 5
post(res, '/api/booking/undo', {'token': done['undo_token']})
assert not state()[W[0]][3] and not state()[W[1]][3]
# Capacity is 45 hours a week in April and 40 in May: the week of 26 April runs Mon-Fri inside April.
assert (
    act('sequential', [row(1), row(2)])['done'] == 2
    and state()[W[1]][3] == [9, 9, 9, 9, 6.01]
    and state()[W[2]][3] == [8]
)
done = act('sequential', [row(2, hours=41), row(0)])
assert (
    done['skipped'] == ['03/05'] and done['done'] == 1 and state()[W[2]][0] == 8 and state()[W[0]][3] == [9, 9, 9, 9, 4]
)
act('sequential', [row(2, hours=41)], 400)
act('even', [row(0, hours=121)], 400)
act('even', [row(0, hours=0)], 400)
assert act('even', [row(2, hours=20, booking_type='final', note='yeni')]) and state()[W[2]] == (
    20,
    'final',
    'yeni',
    [4] * 5,
)
assert act('even', [row(2)])['undo_token'] is None
print(
    'PASS: hours are spread evenly or day by day; weeks that do not fit are reported and left alone; one undo restores all.'
)

before = state()
done = act('delete', [row(0, expected=dict(hours=40, booking_type='ghost', note='n0')), row(1), row(2)])
assert all(value == (0, 'final', None, []) for value in state().values())
with app.app_context():
    assert (
        Booking.query.filter_by(engagement_id=2).one().hours == 11
        and BookingAudit.query.order_by(BookingAudit.id.desc()).first().action == 'Booking silme'
    )
assert BeautifulSoup(res.get('/merge').data, 'html.parser').select_one('tr[data-plan-id="1"][data-plan-person="Ada"]')
post(res, '/api/booking/undo', {'token': done['undo_token']})
assert state() == before
for bad, status in (
    ([row(0, expected=dict(hours=39))], 409),
    ([], 400),
    ([row(0), row(0)], 400),
    ([dict(row(0), person_id=5)], 400),
    ([dict(row(0), week_start='2027-05-10')], 400),
    ([row(0, visible_types=['final'])], 400),
    ('x', 400),
):
    act('delete', bad, status)
act('nope', [row(0)], 400)
act('delete', [row(0)], 403, plan)
assert state() == before
print(
    'PASS: deleting clears hours, days and note, keeps the person listed and other jobs untouched; stale, hidden or unknown rows are refused.'
)

with app.app_context():
    db.session.add_all(
        [
            Person(id=2, workspace_id=1, name='Bora', title='Manager'),
            Engagement(id=3, workspace_id=1, name='Two', units=['FS', 'TR']),
        ]
    )
    db.session.commit()
for pid, eid in ((2, 1), (2, 3), (1, 3)):
    post(res, '/api/booking', dict(person_id=pid, engagement_id=eid, week_start=W[0], hours=3))


def rows(page, pid):
    return {
        (r['data-plan-key'] if r.has_attr('data-plan-key') else r['data-plan-id']): str(r.select('.gantt-cell'))
        for r in page.select('tr[data-plan-id]')
        if r['data-plan-person'] == pid
    }


for path in ('/merge', '/unit/FS', '/merge?types=ghost', '/merge?scale=day'):
    whole, part = (
        BeautifulSoup(res.get(url).data, 'html.parser')
        for url in (path, path + ('&' if '?' in path else '?') + 'people=1')
    )
    assert rows(whole, 'Ada') == rows(part, 'Ada') != {} and not rows(part, 'Bora') and rows(whole, 'Bora')
    assert str(whole.select('.totals-row')) == str(part.select('.totals-row')) and len(
        whole.select('.gantt-table')
    ) == len(part.select('.gantt-table'))
assert res.get('/merge?people=x').status_code == 400
print('PASS: the plan returns one person exactly as in the whole page, with full week totals.')

names = lambda kind: [
    n.text.strip()
    for n in BeautifulSoup(admin.get('/admin/settings').data, 'html.parser').select(
        f'[data-sort-list="{kind}"] [data-sort-id] strong'
    )
]
assert names('units') == ['FS', 'TR'] and names('titles') == ['Analyst', 'Manager', 'Partner']
post(admin, '/api/order/units', {'ids': [2, 1]})
post(admin, '/api/order/titles', {'ids': [2, 1, 3]})
assert names('units') == ['TR', 'FS'] and names('titles') == ['Partner', 'Manager', 'Analyst']
post(admin, '/api/title', {'name': 'Intern'})
post(admin, '/api/unit', dict(short_name='ZZ', long_name='Z'))
assert names('titles')[-1] == 'Intern' and names('units')[-1] == 'ZZ'
for bad in ([1], [1, 2, 9], ['1', 2, 3], None, [1, 1, 2]):
    post(admin, '/api/order/units', {'ids': bad}, 409)
post(res, '/api/order/units', {'ids': [1, 2, 3]}, 403)
assert admin.post('/api/order/x', json={'ids': []}).status_code == 404 and names('units') == ['TR', 'FS', 'ZZ']
print('PASS: titles and units keep a dragged order and new ones go to the end.')


menu = lambda c: [
    n.text.strip() for n in BeautifulSoup(c.get('/merge').data, 'html.parser').select('.sidebar-nav a[href^="/unit/"]')
]


def person(name, pid, *units):
    with app.app_context():
        db.session.query(User).filter_by(username=name).one().person_id = pid
        if pid:
            PersonDepartment.query.filter_by(person_id=pid).delete()
            db.session.add_all([PersonDepartment(person_id=pid, department=u) for u in units])
        db.session.commit()


with app.app_context():
    db.session.add_all(
        [
            Engagement(id=4, workspace_id=1, name='OnlyTr', units=['TR']),
            Person(id=8, workspace_id=1, name='Pl', title='Manager', is_active=False),
            User(
                username='user',
                password=generate_password_hash('test-only'),
                display_name='user',
                role='user',
                workspace_id=1,
            ),
            StaffingDemand(
                id=50,
                workspace_id=1,
                engagement_id=4,
                title='',
                people_count=1,
                first_week=date(2027, 4, 19),
                last_week=date(2027, 4, 19),
                hours=8,
                created_by='x',
            ),
        ]
    )
    db.session.commit()
tr = dict(person_id=2, engagement_id=4, week_start=W[0], hours=6)
post(admin, '/api/booking', tr)
viewer = client('user')
assert menu(admin) == ['TR', 'FS', 'ZZ'] and menu(res) == ['FS'] and menu(plan) == [] == menu(viewer)
for path in (
    '/merge',
    '/availability',
    '/availability?people=2',
    '/search/person/2',
    '/history',
    '/demands',
    '/search?q=Only',
    '/dashboard',
    '/search?tab=find',
):
    assert 'OnlyTr' not in res.get(path).text, path
assert (
    'OnlyTr' in admin.get('/history').text
    and 'OnlyTr' in admin.get('/demands').text
    and 'Başka iş' in res.get('/availability').text
    and res.get('/unit/TR').status_code == 404 == res.get('/search/engagement/4').status_code
)
work = res.get(f'/api/booking/workload?person_id=2&engagement_id=1&week={W[0]}').json['weeks'][0]
assert {o['name'] for o in work['others']} == {'Two', 'Başka iş'} and work['total'] == 9
for path, data in (
    ('/api/booking', tr),
    ('/api/booking/daily', dict(tr, hours=[1, 1, 1, 1, 1])),
    ('/api/booking/action', dict(action='delete', bookings=[tr])),
    (
        '/api/team-booking/block',
        dict(person_id=2, engagement_id=4, first=W[0], last=W[0], action='move', target_first=W[1]),
    ),
    ('/api/staffing/assign', dict(tr, start=W[0], weeks=1)),
):
    post(res, path, data, 400)
for path in ('/api/engagement/4/add-person', '/api/engagement/4/replace-person'):
    post(res, path, dict(person_ids=[1], source_id=2, target_id=1), 404)
assert (
    res.get('/api/engagement/4/people-options').status_code == 404
    and 'OnlyTr' not in res.get('/api/team-booking/options').text
    and res.get('/search?tab=find&demand=50').status_code == 404
)
post(res, '/api/demand/50/reject', dict(reason='olmaz'), 404)
assert 'nav-count' in admin.get('/merge').text and 'nav-count' not in res.get('/merge').text
post(res, '/api/booking', dict(person_id=2, engagement_id=3, week_start=W[1], hours=4))
person('planner', 8, 'ZZ')
assert menu(plan) == ['ZZ']
with app.app_context():
    db.session.get(Engagement, 4).leader_id = 8
    db.session.commit()
assert (
    menu(plan) == ['TR', 'ZZ']
    and 'OnlyTr' in plan.get('/merge').text
    and plan.get('/unit/TR').status_code == 200
    and plan.get('/unit/FS').status_code == 404
)
person('user', 2, 'FS')
assert menu(viewer) == ['TR', 'FS'] and 'OnlyTr' in viewer.get('/merge').text
person('resourcer', 7)
assert menu(res) == [] and 'bilgine uyan bir iş yok' in res.get('/merge').text
person('resourcer', None)
assert 'bağlı değil' in res.get('/merge').text and res.get('/dashboard').status_code == 200
print(
    'PASS: resourcers see and edit only their own units; planners and users get their units plus those of their jobs; admins see all.'
)

# Spreading in order fills what the other work of that week leaves free: 18 hours take Monday and Tuesday, the next 12
# go on from Wednesday.
from datetime import date

with app.app_context():
    for b in Booking.query.filter_by(person_id=1):
        db.session.delete(b)
    db.session.commit()
res = admin
act = lambda action, rows, status=200: post(admin, "/api/booking/action", dict(action=action, bookings=rows), status)
two = lambda i, **extra: dict(row(i, **extra), engagement_id=2)


def days(eid, i=0):
    with app.app_context():
        b = Booking.query.filter_by(person_id=1, engagement_id=eid, week_start=date.fromisoformat(W[i])).one()
        found = {a.day.isoformat(): a.hours for a in b.daily_allocations}
        return [found.get(f'{W[i][:8]}{int(W[i][8:]) + d:02d}', 0) for d in range(5)]


for item in (row(0, hours=18), two(0, hours=12)):
    post(res, '/api/booking', item)
act('sequential', [row(0)])
assert days(1) == [9, 9, 0, 0, 0]
free = res.get('/api/booking/day-workload', query_string=dict(two(0), day=0)).json
assert free['free'] == [0, 0, 9, 9, 9] and free['capacity'] == 9
act('sequential', [two(0)])
assert days(2) == [0, 0, 9, 3, 0]
# Its own days do not count against it, and what does not fit is left for the planner.
act('sequential', [row(0)])
assert days(1) == [9, 9, 0, 0, 0]
reply = act('sequential', [two(0, hours=30)], 400)
assert 'overbooking' in reply['error'] and days(2) == [0, 0, 9, 3, 0]
for item in (row(1, hours=18), two(1, hours=30), row(2, hours=10), two(2, hours=10)):
    post(res, '/api/booking', item)
done = act('sequential', [row(1), two(1), row(2), two(2)])
assert (
    done['skipped'] == ['26/04']
    and done['done'] == 3
    and days(1, 2) == [8, 2, 0, 0, 0]
    and days(2, 2) == [0, 6, 4, 0, 0]
)
print('PASS: spreading in order respects the other work of the week and reports overbooking.')
