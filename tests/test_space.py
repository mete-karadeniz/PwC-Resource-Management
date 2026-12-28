"""A Hub group that works like the plan: the plan's pages under /g/<id>, on the group's own bookings."""

from datetime import date, timedelta

from bs4 import BeautifulSoup
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from app import app
from database import db
from models import (
    AppSettings,
    Booking,
    BookingAudit,
    DailyAllocation,
    Engagement,
    Person,
    PersonDepartment,
    StaffingDemand,
    Title,
    Unit,
    User,
    Workspace,
)
from schema import init_planner_schema
from models import (
    HubEngagement,
    HubGroup,
    HubMember,
    HubMonthHours,
    HubPlanner,
    HubStatus,
    HubSub,
)

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
today = date.today()
W = [today - timedelta(days=today.weekday()) + timedelta(weeks=i) for i in range(12)]
iso = [w.isoformat() for w in W]
with app.app_context():
    # A database from before groups had their own bookings, with people kept as task rows.
    db.create_all()
    with db.engine.begin() as con:
        for table in ('staffing_demands', 'booking_audit', 'booking_undo'):
            con.execute(text(f'ALTER TABLE {table} DROP COLUMN space_id'))
        con.execute(text('DROP TABLE bookings'))
        con.execute(
            text(
                "CREATE TABLE bookings (id INTEGER NOT NULL, person_id INTEGER NOT NULL, engagement_id INTEGER NOT NULL, week_start DATE NOT NULL, hours FLOAT, color VARCHAR(20), note VARCHAR(200), "
                "block_start BOOLEAN DEFAULT 0 NOT NULL, booking_type VARCHAR(8) DEFAULT 'final' NOT NULL, created_at DATETIME, PRIMARY KEY (id), CONSTRAINT unique_booking UNIQUE (person_id, engagement_id, week_start), "
                "FOREIGN KEY(person_id) REFERENCES persons (id), FOREIGN KEY(engagement_id) REFERENCES engagements (id))"
            )
        )
        con.execute(text('ALTER TABLE hub_subs DROP COLUMN icon'))
        con.execute(text("INSERT INTO hub_subs VALUES (9,9,'Eski','#145ba1',0)"))
        con.execute(
            text(
                "INSERT INTO bookings (id, person_id, engagement_id, week_start, hours, note) VALUES (7, 2, 1, :w, 30, 'plan notu')"
            ),
            dict(w=iso[1]),
        )
        con.execute(text('INSERT INTO daily_allocations VALUES (7, :d, 8)'), dict(d=iso[1]))
    with db.engine.begin() as con:
        con.execute(text('ALTER TABLE hub_tasks DROP COLUMN budget'))
        [
            con.execute(text(f'ALTER TABLE hub_tasks ADD COLUMN {c} FLOAT NOT NULL DEFAULT 0'))
            for c in ('preparer_budget', 'reviewer_budget')
        ]
        con.execute(text('ALTER TABLE hub_members DROP COLUMN roles'))
        con.execute(
            text(
                "INSERT INTO hub_groups (id, workspace_id, name, description, color, kind, layout, fields, created_by) VALUES (8,1,'Eski','','#145ba1','tasks','rows','reviewer','x')"
            )
        )
        con.execute(text('INSERT INTO hub_members (group_id, person_id, is_manager) VALUES (8,1,1),(8,2,0)'))
        con.execute(text('INSERT INTO hub_planners VALUES (8,1,2)'))
        con.execute(text("ALTER TABLE hub_tasks ADD COLUMN note VARCHAR(1000) NOT NULL DEFAULT ''"))
        con.execute(
            text(
                "INSERT INTO hub_tasks (id, group_id, engagement_id, name, preparer_budget, reviewer_budget, priority, note, created_by) VALUES (90,9,1,'x',6,1.5,'','eski not','Ada'),(91,9,1,'y',0,0,'','','Ada')"
            )
        )
    init_planner_schema()
    init_planner_schema()
    from models import HubNote, HubTask

    assert [m.get_roles() for m in HubMember.query.order_by(HubMember.person_id)] == [
        ['manager', 'reviewer', 'preparer'],
        ['planner', 'reviewer', 'preparer'],
    ]
    db.session.delete(db.session.get(HubGroup, 8))
    db.session.commit()
    assert (
        [(n.task_id, n.text, n.author) for n in HubNote.query] == [(90, 'eski not', 'Ada')]
        and [t.budget for t in HubTask.query.order_by(HubTask.id)] == [7.5, 0]
        and 'note' not in {c['name'] for c in inspect(db.engine).get_columns('hub_tasks')}
    )
    [db.session.delete(t) for t in HubTask.query]
    db.session.commit()
    rows = lambda space: sorted(
        (b.person_id, b.engagement_id, b.week_start, b.hours, len(b.daily_allocations))
        for b in Booking.query.filter_by(space_id=space)
    )
    assert rows(0) == [(2, 1, W[1], 30, 1)] and HubSub.query.one().icon == 'fas fa-sitemap'
    db.session.delete(HubSub.query.one())
    assert {'ix_bookings_engagement', 'ix_bookings_week'} <= {
        i['name'] for i in inspect(db.engine).get_indexes('bookings')
    } and 'bookings_new' not in inspect(db.engine).get_table_names()
    print('PASS: older databases keep their plan, with a place for the bookings of groups.')

    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Workspace(id=2, name='B', code='B'),
            Unit(workspace_id=1, short_name='FS', long_name='Fin'),
            Unit(workspace_id=1, short_name='TR', long_name='Tr'),
            Unit(workspace_id=1, short_name='XX', long_name='Bos'),
            Title(workspace_id=1, name='Senior'),
        ]
    )
    for eid, name, unit in ((1, 'Audit', 'FS'), (2, 'Vergi', 'TR'), (3, 'PlanIsi', 'FS')):
        db.session.add(Engagement(id=eid, workspace_id=1, name=name, category=unit, leader_id=9))
    for pid, name, unit in (
        (1, 'Ada', 'FS'),
        (2, 'Bora', 'FS'),
        (3, 'Can', 'TR'),
        (4, 'Derya', 'TR'),
        (9, 'Disari', 'FS'),
    ):
        db.session.add_all(
            [
                Person(id=pid, workspace_id=1, name=name, title='Senior'),
                PersonDepartment(person_id=pid, department=unit),
            ]
        )
    for uid, name, role, pid, ws in (
        (1, 'boss', 'admin', None, 1),
        (2, 'ada', 'user', 1, 1),
        (3, 'bora', 'user', 2, 1),
        (4, 'can', 'user', 3, 1),
        (5, 'derya', 'resourcer', 4, 1),
        (6, 'disari', 'resourcer', 9, 1),
        (7, 'other', 'admin', None, 2),
    ):
        db.session.add(
            User(
                id=uid,
                username=name,
                password=generate_password_hash('test-only'),
                display_name=name.title(),
                role=role,
                person_id=pid,
                workspace_id=ws,
            )
        )
    # Ada manages the group, Bora plans Audit, Can and Derya are members; the account roles do not matter here.
    db.session.add_all(
        [
            HubGroup(id=1, workspace_id=1, name='CA', kind='plan'),
            HubGroup(id=2, workspace_id=1, name='Gorevli', kind='tasks'),
        ]
    )
    db.session.add_all(
        [HubMember(group_id=1, person_id=p, is_manager=p == 1, roles='planner' if p == 2 else '') for p in (1, 2, 3, 4)]
        + [HubMember(group_id=2, person_id=1, is_manager=True), HubMember(group_id=2, person_id=2)]
    )
    db.session.add_all(
        [
            HubEngagement(group_id=1, engagement_id=1, status_id=5),
            HubEngagement(group_id=1, engagement_id=2),
            HubEngagement(group_id=2, engagement_id=1),
            HubPlanner(group_id=1, engagement_id=1, person_id=2),
            HubStatus(id=5, group_id=1, name='Yolda', color='#145ba1'),
            HubStatus(id=6, group_id=2, name='Baska', color='#145ba1'),
        ]
        + [
            Booking(
                space_id=1,
                person_id=p,
                engagement_id=e,
                week_start=w,
                hours=h,
                daily_allocations=[DailyAllocation(day=w + timedelta(days=d), hours=x) for d, x in enumerate(days)],
            )
            for p, e, w, h, days in ((2, 1, W[0], 7, (3, 4)), (2, 1, W[2], 5, (5,)), (3, 2, W[0], 0, ()))
        ]
    )
    db.session.commit()
    AppSettings.set(1, 'week_start', iso[0])
    AppSettings.set(1, 'week_end', iso[-1])


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


boss, ada, bora, can, derya, disari, other = map(client, ('boss', 'ada', 'bora', 'can', 'derya', 'disari', 'other'))


def call(c, path, data=None, status=200, method='post'):
    r = getattr(c, method)(path, json=data)
    assert r.status_code == status, (path, r.status_code, r.text[:300])
    return r.json


def doc(c, path):
    r = c.get(path)
    assert r.status_code == 200, (path, r.status_code, r.headers.get('Location'))
    return BeautifulSoup(r.data, 'html.parser')


def stored(space, pid, eid):
    with app.app_context():
        return {
            b.week_start: b.hours
            for b in Booking.query.filter_by(space_id=space, person_id=pid, engagement_id=eid)
            if b.hours
        }


names = lambda page: {x['data-plan-person'] for x in page.select('[data-plan-person]')}
jobs = lambda page: {x['data-name'] for x in page.select('[data-plan-engagement]')}
menu = lambda page: [x.get_text(strip=True) for x in page.select('.nav-group .nav-item > span')]

for c in (disari, other):
    for path in ('/g/1/merge', '/g/1/availability', '/g/1/api/quick-search?q=a', '/g/1/setup', '/g/99/merge'):
        assert c.get(path).status_code == 404, path
    call(c, '/g/1/api/booking', dict(person_id=2, engagement_id=1, week_start=iso[3], hours=8), 404)
guest = app.test_client()
assert (
    guest.get('/g/1/merge').headers['Location'] == '/login'
    and guest.get('/g/1/api/booking/grid-days').status_code == 401
)
for path in ('/g/1/admin/settings', '/g/1/manage/people', '/g/1/utilization', '/g/1/hub/', '/g/1/login'):
    assert boss.get(path).status_code == 404, path
for path in ('/api/person', '/api/unit', '/api/weekly-limits', '/api/monthly-work-hours'):
    call(boss, '/g/1' + path, {}, 404)
assert (
    boss.get('/setup').status_code == 404
    and ada.get('/g/2/merge').headers['Location'] == '/hub/group/2'
    and ada.get('/hub/group/1').headers['Location'] == '/g/1/merge'
)
print('PASS: only members and admins enter a group, and settings of the plan do not open inside it.')

plan, group = doc(boss, '/merge'), doc(boss, '/g/1/merge')
assert (
    names(plan) == {'Bora'}
    and names(group) == {'Bora', 'Can'}
    and jobs(plan) == {'Audit', 'Vergi', 'PlanIsi'}
    and jobs(group) == {'Audit', 'Vergi'}
    and not plan.select('.col-status, #status-lists')
)
assert (
    [x.get_text(strip=True) for x in group.select('.gantt-table')[0].select('.month-row .sticky-col')]
    == ['Engagement', 'Status', 'Kişi', 'Title']
    and 'Yolda' in group.select_one('[data-plan-person=Bora] .col-status').text
    and len(group.select('tbody .col-status')) == 2
)
week = dict(person_id=2, engagement_id=1, week_start=iso[1])
before = stored(0, 2, 1)
token = call(ada, '/g/1/api/booking', dict(week, hours=12))['undo_token']
assert stored(1, 2, 1)[W[1]] == 12 and stored(0, 2, 1) == before
call(boss, '/api/booking/undo', dict(token=token), 409)
call(ada, '/api/booking/undo', dict(token=token), 403)
call(ada, '/g/1/api/booking/undo', dict(token=token))
assert W[1] not in stored(1, 2, 1) and stored(0, 2, 1) == before
token = call(boss, '/api/booking', dict(week, hours=31))['undo_token']
call(boss, '/g/1/api/booking/undo', dict(token=token), 409)
call(boss, '/api/booking/undo', dict(token=token))
assert stored(0, 2, 1) == before
call(ada, '/g/1/api/booking', dict(week, hours=12))
load = ada.get(f'/g/1/api/booking/workload?person_id=2&engagement_id=2&week={iso[1]}').json['weeks'][0]
assert load['total'] == 12
assert boss.get(f'/api/booking/workload?person_id=2&engagement_id=2&week={iso[1]}').json['weeks'][0]['total'] == 30
for bad in (dict(week, person_id=9), dict(week, engagement_id=3)):
    call(ada, '/g/1/api/booking', dict(bad, hours=5), 400)
call(ada, '/api/booking', dict(week, hours=5), 403)
for c in (bora, can, derya):
    call(c, '/g/1/api/booking', dict(week, hours=5), 403)
call(
    ada,
    '/g/1/api/booking/bulk',
    dict(bookings=[dict(person_id=3, engagement_id=2, week_start=w, hours=20) for w in iso[1:4]]),
)
call(ada, '/g/1/api/team-booking/block', dict(), 400)
call(ada, '/g/1/api/booking/action', dict(action='even', bookings=[dict(week)]))
call(ada, '/g/1/api/engagement/2/add-person', dict(person_ids=[4]))
call(ada, '/g/1/api/engagement/2/add-person', dict(person_ids=[9]), 404)
assert (
    names(doc(ada, '/g/1/merge')) == {'Bora', 'Can', 'Derya'}
    and names(doc(boss, '/merge')) == {'Bora'}
    and stored(0, 3, 2) == {}
)
days = ada.get('/g/1/api/booking/grid-days?week=' + iso[1]).json['rows']
assert (
    days['2:1']['weekly'] == 12
    and sum(days['2:1']['daily']) == 12
    and boss.get('/api/booking/grid-days?week=' + iso[1]).json['rows'].keys() == {'2:1'}
)
print('PASS: bookings of the plan and of a group never touch or show in each other, undo included.')

for scale in ('year', 'month', 'week', 'day', 'free'):
    for path in ('merge', 'availability', 'unit/FS', 'search/person/2', 'search/engagement/1'):
        doc(ada, f'/g/1/{path}?scale={scale}')
team = doc(ada, '/g/1/availability')
assert {a.text for a in team.select('#av-table .person-link')} == {'Ada', 'Bora', 'Can', 'Derya'} and team.select(
    '.planner-util-grid'
)
assert len(doc(ada, '/g/1/merge?people=2').select('[data-plan-person]')) == 1 and {
    p['name'] for p in ada.get('/g/1/api/staffing/people').json['people']
} == {'Ada', 'Bora', 'Can', 'Derya'}
found = doc(ada, f'/g/1/search?tab=find&start={iso[1]}&weeks=1&hours=40')
assert 'Ada' in found.text and 'Disari' not in found.text
hit = ada.get('/g/1/api/quick-search?q=a').json
assert (
    all(r['url'].startswith('/g/1/') for r in hit['people'] + hit['engagements'])
    and 'PlanIsi' not in str(hit)
    and 'Disari' not in str(hit)
)
board = doc(ada, '/g/1/dashboard')
assert 'PlanIsi' not in board.text
doc(boss, '/dashboard')
assert (
    ada.get('/g/1/search/person/9').status_code == 404
    and ada.get('/g/1/search/engagement/3').status_code == 404
    and 'Disari' not in doc(boss, '/g/1/search?q=Disari').select_one('.content-area').text.replace('Disari', '', 1)
)
call(ada, '/g/1/api/staffing/assign', dict(person_id=4, engagement_id=1, start=iso[5], weeks=2, hours=10))
assert len(stored(1, 4, 1)) == 2 and not stored(0, 4, 1)
sheet = ada.post(
    '/g/1/export/planner.xlsx',
    json=dict(
        page='merge', mode='plan', sections=[dict(title='', rows=[[[0, 1, 1, 'x', False, '']]])], pairs=[[2, 1], [2, 3]]
    ),
)
assert sheet.status_code == 200
from io import BytesIO
from openpyxl import load_workbook

raw = [r for r in load_workbook(BytesIO(sheet.data))['Booking verisi'].iter_rows(min_row=2, values_only=True)]
assert sorted(r[7] for r in raw) == [5, 7, 12]
print('PASS: dashboard, plans in every scale, search, finding people and Excel work inside the group.')

assert menu(doc(ada, '/g/1/merge')) == [
    'Dashboard',
    'Engagement Planı',
    'Ekip Planı',
    'Kişi Bul',
    'Talep Oluştur',
    'FS',
    'TR',
    'Gelen Talepler',
    'Geçmiş',
    'Kurulum',
]
assert (
    menu(doc(bora, '/g/1/merge'))
    == ['Dashboard', 'Engagement Planı', 'Ekip Planı', 'Kişi Bul', 'Talep Oluştur', 'FS', 'Grup bilgisi']
    and 'Talep Oluştur' not in menu(doc(can, '/g/1/merge'))
    and menu(doc(boss, '/g/1/merge')) == menu(doc(ada, '/g/1/merge'))
)
assert (
    jobs(doc(bora, '/g/1/merge')) == {'Audit'}
    and jobs(doc(can, '/g/1/merge')) == {'Vergi'}
    and 'Başka iş' in str(doc(can, '/g/1/availability'))
    and 'Audit' not in doc(can, '/g/1/availability').select_one('.content-area').decode()
)
for page in (
    doc(c, '/g/1/' + path) for c in (ada, boss, can) for path in ('merge', 'dashboard', 'setup', 'availability')
):
    for a in page.select('a[href^="/"]'):
        r = (
            (ada if 'Kurulum' in page.text else can).get(a['href'])
            if 'logout' not in a['href'] and '/side/' not in a['href']
            else None
        )
        assert r is None or r.status_code in (200, 302), a['href']
print('PASS: the menu follows the role in the group, members see their own jobs, and no link is broken.')

ask = dict(kind='new', engagement_id=1, person_id=3, weeks=[dict(week=iso[4], hours=16)])
call(can, '/g/1/api/demand', ask, 403)
call(bora, '/api/demand', ask, 403)
call(bora, '/g/1/api/demand', dict(ask, engagement_id=2), 400)
did = call(bora, '/g/1/api/demand', ask)['id']
assert (
    doc(ada, '/g/1/merge').select_one('.nav-count').text == '1'
    and not doc(boss, '/merge').select('.nav-count')
    and not doc(boss, '/demands').select('[data-demand]')
    and doc(ada, '/g/1/demands').select(f'[data-demand="{did}"]')
)
call(
    boss, f'/api/demand/{did}/approve', dict(person_id=3, weeks=[dict(week=iso[4], hours=16, current=0, source=0)]), 400
)
call(bora, f'/g/1/api/demand/{did}/approve', {}, 403)
call(ada, f'/g/1/api/demand/{did}/approve', dict(person_id=3, weeks=[dict(week=iso[4], hours=16, current=0, source=0)]))
assert stored(1, 3, 1) == {W[4]: 16} and not stored(0, 3, 1) and 'Onaylandı' in doc(bora, '/g/1/requests').text
assert (
    'Talep onayı' in doc(ada, '/g/1/history').text
    and 'Talep onayı' not in doc(boss, '/history').text
    and {o.text for o in doc(ada, '/g/1/history').select('select[name=user] option')}
    <= {'Herkes', 'Tümü', 'Ada', 'Boss'}
)
print('PASS: planners of the group ask, its managers approve, and history stays in the group.')

lists = lambda c, items, status=200: call(c, '/hub/api/group/1/list/statuses', dict(items=items), status)
lists(bora, [], 403)
done = lists(ada, [dict(id=5, name='Yolda', color='#145ba1'), dict(name='Bitti', color='#2e7d4f')])['ids'][1]
assert (
    [x['value'] for x in doc(ada, '/g/1/setup').select('#hub-statuses [data-hub-list] [type=text]')]
    == ['Yolda', 'Bitti']
    and not doc(ada, '/g/1/setup').select('#hub-statuses [data-outcome]')
    and not doc(can, '/g/1/setup').select('[data-hub-list]')
)
call(bora, '/g/1/api/status/1', dict(status_id=done))
call(can, '/g/1/api/status/2', dict(status_id=5))
call(derya, '/g/1/api/status/2', dict(status_id=5), 404)
for bad in (dict(status_id=6), dict(status_id=True), dict(status_id='1'), {}):
    call(can, '/g/1/api/status/2', bad, 400)
page = doc(ada, '/g/1/merge')
assert (
    [b.text for b in page.select('button[data-status="1"]')] == ['Bitti']
    and page.select_one('button[data-status="2"]').text == 'Yolda'
    and page.select_one('[data-eng-filter=status]')
    and not plan.select_one('[data-eng-filter=status]')
    and page.select_one('#status-menu[data-setup]')
    and not doc(bora, '/g/1/merge').select_one('#status-menu[data-setup]')
)
block = page.select_one('button[data-status="1"]').parent
assert (
    int(block['rowspan']) == len(page.select('[data-plan-id="1"][data-plan-person]')) > 1
    and 'col-engagement' in block.find_previous_sibling()['class']
    and 'col-person' in block.find_next_sibling()['class']
)
lists(ada, [dict(id=done, name='Tamam', color='#2e7d4f')])
page = doc(ada, '/g/1/merge')
assert (
    page.select_one('button[data-status="1"]').text == 'Tamam'
    and page.select_one('button[data-status="2"]').text == 'Seç'
)
call(ada, '/g/1/api/status/1', dict(status_id=None))
assert boss.post('/api/status/1', json=dict(status_id=5)).status_code == 404
with app.app_context():
    assert (
        not HubEngagement.query.filter(HubEngagement.status_id.isnot(None)).count()
        and HubStatus.query.filter_by(group_id=2).count() == 1
    )
print('PASS: each engagement has one status from the list of the group, chosen by its people, planners and managers.')

ids = call(
    ada,
    '/hub/api/group/1/list/subs',
    dict(items=[dict(name='Alfa/1', color='#145ba1', icon='fas fa-rocket'), dict(name='Beta', color='#2e7d4f')]),
)['ids']
for bad in ('rocket', 'fas fa-x" onclick', 5):
    call(ada, '/hub/api/group/1/list/subs', dict(items=[dict(name='X', color='#145ba1', icon=bad)]), 400)
assert [i['class'][-1] for i in doc(ada, '/g/1/merge').select('.category-header i')][:2] == [
    'fa-rocket',
    'fa-sitemap',
] and doc(ada, '/g/1/setup').select_one('.hub-icon')['data-icon'] == 'fas fa-rocket'
call(ada, '/hub/api/group/1/engagement/1', dict(sub_ids=ids))
call(ada, '/hub/api/group/1/member/2', dict(sub_ids=[ids[0]]))
page = doc(ada, '/g/1/merge')
assert (
    menu(page)[5:8] == ['Alfa/1', 'Beta', 'Diğer']
    and 'Subhub’lar' in page.select_one('.nav-group').text
    and [len(t.select('[data-plan-engagement]')) for t in page.select('.gantt-table')] == [1, 1, 1]
)
assert (
    jobs(doc(ada, '/g/1/unit/Alfa/1')) == {'Audit'}
    and jobs(doc(ada, '/g/1/unit/Diğer')) == {'Vergi'}
    and menu(doc(can, '/g/1/merge'))[4:7] == ['Alfa/1', 'Beta', 'Diğer']
    and ada.get('/g/1/unit/FS').status_code == 404
)
total = lambda page, i: page.select('.gantt-table')[i].select('.totals-row th')[1].get_text(strip=True)
assert total(page, 0) == total(page, 1) == '12' and total(page, 2) == '20'
assert (
    doc(ada, f'/g/1/search?tab=find&start={iso[1]}&weeks=1&hours=40&unit=Alfa/1').select('.person-link')[0].text
    == 'Bora'
    and len(doc(ada, f'/g/1/search?tab=find&start={iso[1]}&weeks=1&hours=40&unit=Alfa/1').select('table .person-link'))
    == 1
)
doc(ada, '/g/1/dashboard?unit=Beta')
assert menu(doc(boss, '/merge')) == [] and {'FS', 'TR'} <= {
    x.get_text(strip=True) for x in doc(boss, '/merge').select('.nav-item > span')
}
setup = doc(boss, '/g/1/setup')
assert 'PlanIsi' in setup.select_one('#hub-engagement-options').decode() and [
    x['value'] for x in setup.select('#hub-unit option')
][1:] == ['FS', 'TR', 'XX']
print('PASS: subhubs take the place of units, with a page each, and work without a subhub stays visible.')

year, m = W[1].year, W[1].month
blank = [None] * 12
hours = lambda **own: dict(year=year, hours=[own.get(f'm{i}') for i in range(1, 13)])
call(boss, '/api/monthly-work-hours', dict(year=year, hours=[160] * 12))
util = lambda c, path: doc(c, path).select_one('.planner-util-grid thead').get_text(' ', strip=True)
assert '160' in util(boss, '/availability') and '160' in util(ada, '/g/1/availability')
call(ada, '/g/1/api/month-hours', hours(**{f'm{m}': 123.5}))
assert '123' in util(ada, '/g/1/availability') and '123' not in util(boss, '/availability')
field = doc(ada, '/g/1/setup' + f'?capacity_year={year}').select('#hub-months input[max="744"]')
assert field[m - 1]['value'] == '123.5' and field[m % 12]['value'] == '' and field[m % 12]['placeholder'] == '160'
for bad in (
    dict(year=year),
    dict(year='x', hours=blank),
    dict(year=year, hours=[1]),
    dict(year=year, hours=[745] + [None] * 11),
    dict(year=year, hours=[True] + [None] * 11),
    [],
):
    call(ada, '/g/1/api/month-hours', bad, 400)
call(can, '/g/1/api/month-hours', dict(year=year, hours=blank), 403)
assert (
    not doc(can, '/g/1/setup').select('#monthly-work-form')
    and boss.post('/api/month-hours', json=dict(year=year, hours=blank)).status_code == 404
)
call(ada, '/g/1/api/month-hours', dict(year=year, hours=blank))
assert '123' not in util(ada, '/g/1/availability')
call(ada, '/g/1/api/month-hours', hours(m1=100))
print('PASS: a group may have its own working hours per month; empty months follow the plan.')

load = ada.get(f'/hub/api/group/2/load?from={iso[1]}&to={(W[1] + timedelta(days=6)).isoformat()}').json['load']['2']
assert load == [0, 12, 30], load
days = ada.get('/hub/api/group/2/table').json['load']['2']
assert sum(h for d, h in days.items() if iso[1] <= d < iso[2]) == 12
call(ada, '/hub/api/group/1/member/3', method='delete')
assert 'Can' not in names(doc(ada, '/g/1/merge')) and can.get('/g/1/merge').status_code == 404
call(ada, '/hub/api/group/1/members', dict(person_ids=[3]))
assert 'Can' in names(doc(ada, '/g/1/merge'))
call(boss, '/api/person/3', method='delete')
call(boss, '/api/engagement/2', method='delete')
with app.app_context():
    assert (
        not Booking.query.filter(db.or_(Booking.person_id == 3, Booking.engagement_id == 2)).count()
        and DailyAllocation.query.filter(~DailyAllocation.booking_id.in_(db.select(Booking.id))).count() == 0
        and Booking.query.filter_by(space_id=1).count()
    )
bora.post(
    '/g/1/api/demand',
    json=dict(kind='new', title='Senior', people_count=1, engagement_id=1, start=iso[6], weeks=1, hours=8),
)
call(ada, '/hub/api/group/1', method='delete')
with app.app_context():
    assert (
        not any(model.query.filter_by(space_id=1).count() for model in (Booking, StaffingDemand, BookingAudit))
        and not HubStatus.query.filter_by(group_id=1).count()
        and not HubMonthHours.query.count()
        and Booking.query.filter_by(space_id=0).count() == 1
        and BookingAudit.query.filter_by(space_id=0).count()
    )
print(
    'PASS: hours count as another group elsewhere in the Hub, and deleting a person, job or group leaves nothing behind.'
)
