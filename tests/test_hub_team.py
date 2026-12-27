from datetime import date, timedelta
from werkzeug.security import generate_password_hash
from app import app
from database import db
from models import Workspace, User, Person, Title, Unit, Engagement, Booking, DailyAllocation
from schema import init_planner_schema
from models import HubGroup, HubHours, HubMember, HubEngagement, HubPlanner, HubStatus, HubTag, HubTask, HubWeekHours

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
W = ['2027-01-04', '2027-01-11', '2027-01-18', '2027-01-25']
with app.app_context():
    init_planner_schema()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Unit(workspace_id=1, short_name='FS', long_name='F'),
            Title(workspace_id=1, name='Manager'),
            Engagement(id=1, workspace_id=1, name='Audit', client='Bank', category='FS'),
            Engagement(id=2, workspace_id=1, name='Tax', category='FS'),
            Engagement(id=3, workspace_id=1, name='GizliPlan', category='FS'),
        ]
    )
    for pid, name in enumerate(('Mete', 'Pelin', 'Ada', 'Rana', 'Dış'), 1):
        db.session.add(Person(id=pid, workspace_id=1, name=name, title='Manager'))
    for uid, name in enumerate(('mete', 'pelin', 'ada', 'rana', 'dis'), 1):
        db.session.add(
            User(
                id=uid,
                username=name,
                password=generate_password_hash('test-only'),
                display_name=name,
                role='user',
                person_id=uid,
                workspace_id=1,
            )
        )
    db.session.add_all(
        [
            HubGroup(id=1, workspace_id=1, name='Spirit', fields='actual,reviewer,priority,tags'),
            HubGroup(id=2, workspace_id=1, name='Öteki', fields='reviewer'),
            HubStatus(id=1, group_id=1, name='Sürüyor', color='#145ba1', position=0),
            HubStatus(id=2, group_id=1, name='Reviewed', color='#2e7d4f', outcome='done', position=1),
            HubStatus(id=3, group_id=1, name='Cancelled', color='#a32020', outcome='cancelled', position=2),
            HubTag(id=1, group_id=1, name='Acil', color='#a32020'),
            HubTag(id=9, group_id=2, name='Başka', color='#a32020'),
            HubEngagement(group_id=1, engagement_id=1),
            HubEngagement(group_id=1, engagement_id=2),
            HubEngagement(group_id=2, engagement_id=2),
            HubPlanner(group_id=1, engagement_id=1, person_id=2),
        ]
    )
    db.session.add_all(
        [HubMember(group_id=1, person_id=i, is_manager=i == 1, roles='planner,reviewer,preparer') for i in (1, 2, 3, 4)]
        + [HubMember(group_id=2, person_id=3, is_manager=True, roles='preparer')]
    )
    db.session.add_all(
        [
            Booking(
                person_id=3,
                engagement_id=1,
                week_start=date(2027, 1, 11),
                hours=16,
                daily_allocations=[DailyAllocation(day=date(2027, 1, 11), hours=6)],
            ),
            Booking(person_id=3, engagement_id=3, week_start=date(2027, 1, 11), hours=20),
        ]
    )
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


mete, pelin, ada, rana, dis = map(client, ('mete', 'pelin', 'ada', 'rana', 'dis'))
API = '/hub/api/group/1'
# The team table starts this week, so its data is written around today.
now = date.today() - timedelta(days=date.today().weekday())
later = now + timedelta(weeks=1)
iso = date.isoformat
with app.app_context():
    HubHours.query.delete()
    HubWeekHours.query.delete()
    Booking.query.delete()
    DailyAllocation.query.delete()
    db.session.add(HubGroup(id=8, workspace_id=1, name='Planlı', kind='plan', fields=''))
    make = lambda **kw: HubTask(
        **dict(dict(group_id=1, engagement_id=1, name='Kasa', preparer_id=3, status_id=1, budget=9), **kw)
    )
    open_, gone, away = (
        make(reviewer_id=4),
        make(name='İptal iş', status_id=3),
        make(group_id=2, engagement_id=2, name='Gizli görev', status_id=None),
    )
    db.session.add_all([open_, gone, away])
    db.session.flush()
    db.session.add_all(
        [
            HubHours(task_id=open_.id, role='preparer', day=later, budget=3),
            HubWeekHours(task_id=open_.id, role='preparer', week=later, budget=5),
            HubWeekHours(task_id=open_.id, role='reviewer', week=now, budget=2),
            HubWeekHours(task_id=open_.id, role='preparer', week=now - timedelta(weeks=1), budget=9),
            HubWeekHours(task_id=gone.id, role='preparer', week=now, budget=8),
            HubWeekHours(task_id=away.id, role='preparer', week=now, budget=4),
            Booking(
                person_id=3,
                engagement_id=1,
                week_start=later,
                hours=16,
                daily_allocations=[DailyAllocation(day=later, hours=6)],
            ),
            Booking(person_id=3, engagement_id=3, week_start=later, hours=20),
            Booking(person_id=3, engagement_id=3, week_start=later, hours=7, space_id=8),
        ]
    )
    db.session.commit()
reply = ada.get(API + '/team')
assert reply.status_code == 200 and 'Gizli' not in reply.text and 'İptal iş' not in reply.text
team = reply.json
assert team['weeks'][0] == iso(now) and [m['name'] for m in team['members']] == ['Ada', 'Mete', 'Pelin', 'Rana']
rows = lambda name: [
    (l['source'], l['name'], l['role'], l['days'], l['loose'])
    for l in next(m for m in team['members'] if m['name'] == name)['lines']
]
assert rows('Rana') == [('hub', 'Kasa', 'Reviewer', {}, {iso(now): 2})] and rows('Mete') == []
assert sorted(rows('Ada'), key=str) == sorted(
    [
        ('hub', 'Kasa', 'Preparer', {iso(later): 3}, {iso(later): 5}),
        ('hub', 'Diğer gruplar', '', {}, {iso(now): 4, iso(later): 7}),
        ('plan', 'Audit', '', {iso(later): 6}, {iso(later): 10}),
        ('plan', 'Plandaki diğer işler', '', {}, {iso(later): 20}),
    ],
    key=str,
), rows('Ada')
assert (
    dis.get(API + '/team').status_code == dis.get('/hub/group/1/team').status_code == 404
    and all(
        mark in ada.get('/hub/group/1/team').text
        for mark in ('data-team', 'data-view-wait="Ekip Tablosu açılıyor…" data-fetched')
    )
    and mete.get('/hub/group/8/team').status_code == 404
)
print(
    'PASS: the team table shows the hours of every member from this week on, Hub and plan apart, and names no work of others.'
)

# The history tells who changed what, joins the change itself and stays when the task is gone.
from models import HubTaskLog

call = lambda c, path, data=None, status=200, method='post': (
    lambda r: (r.json, r.status_code == status or (_ for _ in ()).throw(AssertionError((path, r.status_code, r.json))))[
        0
    ]
)(getattr(c, method)(API + path, **({} if data is None else dict(json=data))))
tid = call(mete, '/tasks', dict(engagement_id=1, name='Mutabakat', preparer_id=3, budget=12, status_id=1))['id']
call(mete, f'/task/{tid}', dict(name='Banka mutabakatı', budget=15.5, reviewer_id=4, tags=[1]))
call(mete, f'/task/{tid}', dict(name='Banka mutabakatı'))
call(ada, f'/task/{tid}', dict(status_id=2))
call(ada, f'/task/{tid}/notes', dict(text='Belge geldi'))
call(
    mete,
    f'/task/{tid}/hours',
    dict(role='preparer', measure='budget', scale='week', cells=[dict(start=iso(now), hours=5)]),
)
call(mete, f'/task/{tid}', dict(preparer_id=4), 400)
rows = call(rana, f'/task/{tid}/history', method='get')['rows']
assert [(r['user'], r['action']) for r in rows] == [
    ('mete', 'Saat yazıldı'),
    ('ada', 'Not eklendi'),
    ('ada', 'Durum değişti'),
    ('mete', 'Görev düzenlendi'),
    ('mete', 'Görev eklendi'),
], rows
assert (
    rows[3]['text']
    == 'Ad: Mutabakat → Banka mutabakatı · Reviewer: Boş → Rana · Budget: 12 sa → 15,5 sa · Etiketler: Yok → Acil'
    and rows[2]['text'] == 'Durum: Sürüyor → Reviewed'
    and f'{now:%d/%m/%Y} haftası 0 → 5 sa' in rows[0]['text']
    and 'Preparer: Ada' in rows[4]['text']
)
call(mete, f'/task/{tid}', method='delete')
page = rana.get('/hub/group/1/history?q=mutabakat').text
assert (
    'Görev silindi' in page
    and 'Banka mutabakatı' in page
    and 'Audit' in page
    and 'Kasa' not in page
    and 'Bu filtreye uyan' in rana.get('/hub/group/1/history?from=2001-01-01&to=2001-01-02').text
)
assert (
    dis.get('/hub/group/1/history').status_code == dis.get(API + f'/task/{tid}/history').status_code == 404
    and rana.get('/hub/group/1/history?page=9&user=x&from=oops').status_code == 200
)
call(mete, '', method='delete')
with app.app_context():
    assert not HubTaskLog.query.filter_by(group_id=1).count()
print('PASS: every change of a task is in its history, failed changes are not, and only the group sees it.')
