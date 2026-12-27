from datetime import date
from werkzeug.security import generate_password_hash
from app import app
from database import db
from models import Workspace, User, Person, Title, Unit, Engagement, Booking, DailyAllocation
from schema import init_planner_schema
from models import (
    HubGroup,
    HubHours,
    HubMember,
    HubNote,
    HubEngagement,
    HubPlanner,
    HubStatus,
    HubTag,
    HubTask,
    HubWeekHours,
)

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


def call(c, path, data=None, status=200, method='post'):
    r = getattr(c, method)(API + path, json=data) if method != 'get' else c.get(API + path)
    assert r.status_code == status, (path, r.status_code, r.text[:300])
    return r.json


def table(c=mete, scale='week', start=W[0]):
    # The page gets hours per day; the checks below look at 13 weeks or 15 working days from a Monday.
    from datetime import timedelta

    data, first = call(c, '/table', method='get'), date.fromisoformat(start)
    weeks = [first + timedelta(weeks=i) for i in range(13)]
    columns = (
        [[w + timedelta(days=i) for i in range(7)] for w in weeks]
        if scale == 'week'
        else [[w + timedelta(days=i)] for w in weeks[:3] for i in range(5)]
    )
    add = lambda days: [round(sum(days.get(d.isoformat(), 0) for d in column), 2) for column in columns]
    for t in data['tasks']:
        for role in t['hours'].values():
            loose = role.pop('loose')
            role['loose'] = loose
            role['sum'] = [round(sum(role[m].values()) + sum(loose[m].values()), 2) for m in ('budget', 'actual')]
            role.update(
                {
                    m: add(
                        {
                            **role[m],
                            **{(date.fromisoformat(w) + timedelta(days=6)).isoformat(): h for w, h in loose[m].items()},
                        }
                    )
                    for m in ('budget', 'actual')
                }
            )
    data['load'] = {pid: add(days) for pid, days in data['load'].items()}
    return data


def task(tid, **kw):
    return next(t for t in table(**kw)['tasks'] if t['id'] == tid)


new = dict(
    engagement_id=1,
    name='  Kasa  sayımı ',
    preparer_id=3,
    reviewer_id=4,
    start='2027-01-06',
    end='2027-01-19',
    budget=20,
    spread=True,
    tags=[1],
    priority='high',
    note=' dikkat ',
)
tid = call(pelin, '/tasks', new)['id']
t = task(tid)
assert (
    t['name'],
    t['preparer'],
    t['reviewer'],
    t['status'],
    t['tags'],
    t['priority'],
    [n['text'] for n in t['notes']],
) == ('Kasa sayımı', 3, 4, 1, [1], 'high', ['dikkat'])
assert (
    t['hours']['preparer']['budget'][:4] == [6, 10, 4, 0]
    and t['hours']['preparer']['sum'] == [20, 0]
    and t['hours']['reviewer']['sum'][0] == 0
    and t['budget'] == 20
)
with app.app_context():
    assert not HubHours.query.count() and {(h.week.isoformat(), h.role): h.budget for h in HubWeekHours.query} == {
        (W[0], 'preparer'): 6,
        (W[1], 'preparer'): 10,
        (W[2], 'preparer'): 4,
    }
other = call(mete, '/tasks', dict(engagement_id=2, name='Boş'))['id']
assert task(other)['preparer'] is None and task(other)['start'] == ''
print('PASS: a task is planned with people, dates and budget; the budget is spread over its working days.')

for c, eid in ((ada, 1), (pelin, 2)):
    call(c, '/tasks', dict(engagement_id=eid, name='x'), 400)
call(dis, '/table', status=404, method='get')
call(dis, '/tasks', new, 404)
call(dis, f'/task/{tid}', dict(name='x'), 404)
call(dis, f'/load?from={W[0]}&to={W[1]}', status=404, method='get')
for bad in (
    dict(engagement_id=3),
    dict(engagement_id='1'),
    dict(name=' '),
    dict(preparer_id=5),
    dict(preparer_id='3'),
    dict(start='2027-02-01'),
    dict(start='x'),
    dict(start='', end=''),
    dict(budget=-1),
    dict(budget='5'),
    dict(budget=300),
    dict(tags=[9]),
    dict(priority='x'),
    dict(note=5),
):
    before = len(table()['tasks'])
    call(pelin, '/tasks', dict(new, **bad), 400)
    assert len(table()['tasks']) == before, bad
for c in (ada, rana):
    call(c, f'/task/{tid}', dict(name='x'), 400)
    call(c, f'/task/{tid}', status=400, method='delete')
call(ada, f'/task/{tid}', dict(status_id=2))
assert task(tid)['status'] == 2
call(ada, f'/task/{tid}', dict(status_id=2, name='x'), 400)
call(ada, f'/task/{other}', dict(status_id=2), 400)
call(ada, f'/task/{tid}', dict(status_id=99), 400)
call(rana, f'/task/{tid}', dict(status_id=None))
call(pelin, f'/task/{tid}', dict(status_id=1))
can = lambda c, i=tid: next(t for t in table(c)['tasks'] if t['id'] == i)['can']
assert (
    can(ada) == dict(plan=False, status=True, actual=['preparer'])
    and can(pelin) == dict(plan=True, status=True, actual=[])
    and can(mete)['actual'] == ['preparer', 'reviewer']
    and not can(ada, other)['status']
)
print('PASS: planners and managers plan, the people on a task change its status, everyone else only looks.')

hours = lambda c, cells, status=200, role='preparer', measure='budget', scale='week', i=tid: call(
    c,
    f'/task/{i}/hours',
    dict(role=role, measure=measure, scale=scale, cells=[dict(start=s, hours=h) for s, h in cells]),
    status,
)
hours(pelin, [(W[0], 7), (W[1], 0)])
hours(pelin, [('2027-01-18', 3)], scale='day')
hours(ada, [(W[0], 5)], measure='actual')
hours(mete, [(W[1], 2)], measure='actual', role='reviewer')
assert (
    task(tid)['hours']['preparer']['budget'][:4] == [7, 0, 4, 0]
    and task(tid)['hours']['preparer']['actual'][0] == 5
    and task(tid)['hours']['reviewer']['actual'][1] == 2
)
prep = lambda: task(tid)['hours']['preparer']
days = lambda: task(tid, scale='day')['hours']['preparer']['budget']
assert prep()['loose']['budget'] == {W[0]: 7, W[2]: 1} and days()[:5] == [0] * 5 and days()[10:12] == [3, 0]
hours(pelin, [('2027-01-19', 4)], scale='day')
assert prep()['budget'][2] == 7 and W[2] not in prep()['loose']['budget']
hours(pelin, [(W[2], 9)])
assert days()[10:12] == [3, 4] and prep()['loose']['budget'][W[2]] == 2
old = hours(pelin, [(W[2], 5)])['before']
assert days()[10:12] == [0, 0] and prep()['budget'][2] == 5 and len(old) == 3
call(pelin, f'/task/{tid}/hours', dict(role='preparer', measure='budget', scale='restore', cells=old))
assert days()[10:12] == [3, 4] and prep()['budget'][2] == 9
call(
    pelin,
    f'/task/{tid}/hours',
    dict(role='preparer', measure='budget', scale='restore', cells=[dict(start=W[0], hours=1, kind='x')]),
    400,
)
hours(pelin, [(W[3], 4)])
assert prep()['budget'][3] == 4
for c, kw in (
    (ada, {}),
    (rana, dict(measure='actual')),
    (pelin, dict(measure='actual')),
    (pelin, dict(role='x')),
    (pelin, dict(measure='x')),
    (pelin, dict(scale='month')),
):
    hours(c, [(W[0], 1)], 400, **kw)
for cells in ([(W[0], -1)], [(W[0], 121)], [(W[0], '4')], [(W[0], True)], [('x', 1)], []):
    hours(pelin, cells, 400)
hours(pelin, [(W[0], 25)], 400, scale='day')
hours(mete, [(W[0], 6)], i=other)
with app.app_context():
    db.session.get(HubGroup, 1).fields = 'reviewer'
    db.session.commit()
hours(mete, [(W[0], 1)], 400, measure='actual')
with app.app_context():
    db.session.get(HubGroup, 1).fields = 'actual,reviewer,priority,tags'
    db.session.commit()
print(
    'PASS: hours on a week are not divided, days use them up and undo is exact; budget and own actual hours have separate rights.'
)

second = ada.post(
    '/hub/api/group/2/tasks',
    json=dict(engagement_id=2, name='Öteki iş', preparer_id=3, start=W[1], end='2027-01-15', budget=10, spread=True),
).json['id']
data = table()
assert (
    data['load']['3'][:2] == [7, 10]
    and data['capacity']['limits'][0] == 45
    and W[1] in data['weeks']
    and 'Öteki' not in str(data)
    and 'GizliPlan' not in str(data)
)
days = table(scale='day', start=W[1])
assert days['load']['3'][0] == 2
one = call(ada, f'/load?from={W[1]}&to={W[1]}', method='get')
assert one['load']['3'] == [0, 2, 12] and one['capacity'] == 9
period = call(ada, f'/load?from=2027-01-04&to=2027-01-17', method='get')
assert period['load']['3'] == [7, 10, 36] and period['capacity'] == 90 and period['booked'] == {'3:1': 16}
call(pelin, f'/task/{tid}', dict(status_id=3))
assert table()['load']['3'][0] == 0
call(pelin, f'/task/{tid}', dict(status_id=1))
for q in ('from=x&to=y', f'from={W[1]}&to={W[0]}', ''):
    call(ada, '/load?' + q, status=400, method='get')
page = ada.get('/hub/group/1/dashboard?range=all')
assert (
    page.status_code == 200
    and all(x in page.text for x in ('Budget kullanımı', 'Audit', 'exec-weekly'))
    and 'Öteki iş' not in page.text
    and dis.get('/hub/group/1/dashboard').status_code == 404
    and ada.get('/hub/group/1/dashboard?range=x&sub=99').status_code == 200
)
print('PASS: load adds this group, other groups and the plan without naming hidden work; cancelled tasks do not count.')

call(rana, f'/task/{tid}/notes', dict(text='  Müşteri\nbekleniyor '))
call(dis, f'/task/{tid}/notes', dict(text='x'), 404)
call(rana, '/task/999/notes', dict(text='x'), 404)
for bad in (dict(text=' '), dict(text='x' * 1001), dict(text=5), {}):
    call(rana, f'/task/{tid}/notes', bad, 400)
own = lambda c: [
    (n['text'], n['author'], n['can_delete']) for n in next(t for t in table(c)['tasks'] if t['id'] == tid)['notes']
]
assert own(rana) == [('dikkat', 'pelin', False), ('Müşteri\nbekleniyor', 'rana', True)] and [
    n[2] for n in own(mete)
] == [True, True]
first, last = (n['id'] for n in task(tid)['notes'])
call(ada, f'/task/{tid}/note/{last}', status=400, method='delete')
call(rana, f'/task/{other}/note/{last}', status=404, method='delete')
call(rana, f'/task/{tid}/note/{last}', method='delete')
call(mete, f'/task/{tid}/note/{first}', method='delete')
assert not own(mete)
call(ada, f'/task/{tid}/notes', dict(text='kalan'))
for path in ('', '?sub=99', '/mine'):
    assert ada.get('/hub/group/1' + path).status_code == 200 and dis.get('/hub/group/1' + path).status_code == 404
assert (
    b'data-mine' in ada.get('/hub/group/1/mine').data
    and 'Görevlerim' in ada.get('/hub/group/1').text
    and 'Yönetim' not in ada.get('/hub/group/1').text
    and 'Yönetim' in mete.get('/hub/group/1').text
)
print('PASS: everyone in the group writes notes; writers and managers delete them; my tasks opens for members only.')

call(pelin, f'/task/{tid}', dict(start='2027-01-11', end='2027-01-12', budget=9, spread=True))
t = task(tid)
assert t['hours']['preparer']['budget'][:4] == [0, 9, 0, 0] and t['hours']['preparer']['actual'][0] == 5
call(pelin, f'/task/{tid}', dict(end='2027-01-01'), 400)
call(pelin, f'/task/{tid}', dict(budget=100, spread=True), 400)
assert task(tid)['budget'] == 9
hours(pelin, [(W[2], 4)], role='reviewer')
call(pelin, f'/task/{tid}', dict(spread=True))
t = task(tid)
assert (
    t['hours']['preparer']['budget'][:4] == [0, 5, 0, 0] and t['hours']['reviewer']['sum'][0] == 4 and t['budget'] == 9
)
call(pelin, f'/task/{tid}', dict(budget=3))
call(pelin, f'/task/{tid}', dict(spread=True), 400)
call(ada, f'/task/{tid}', dict(budget=1), 400)
hours(pelin, [(W[2], 0)], role='reviewer')
call(pelin, f'/task/{tid}', dict(budget=9, spread=True))
call(mete, '/list/statuses', dict(items=[dict(id=2, name='Reviewed', color='#2e7d4f', outcome='done')]))
call(mete, '/list/tags', dict(items=[]))
t = task(tid)
assert t['status'] is None and t['tags'] == []
call(mete, '/engagement/1', status=400, method='delete')
call(mete, '/member/3', method='delete')
assert task(tid)['preparer'] is None and task(tid)['hours']['preparer']['sum'][0] == 9
role = lambda pid, name, on, status=200: call(mete, f'/member/{pid}', dict(role=name, on=on), status)
call(mete, '/tasks', dict(engagement_id=2, name='x', preparer_id=4, reviewer_id=4), 400)
two = call(mete, '/tasks', dict(engagement_id=2, name='İki', preparer_id=4, reviewer_id=2))['id']
call(mete, f'/task/{two}', dict(preparer_id=2), 400)
call(mete, f'/task/{two}', dict(preparer_id=2, reviewer_id=4))
role(4, 'reviewer', False)
call(mete, f'/task/{two}', dict(reviewer_id=4))
call(mete, f'/task/{two}', dict(reviewer_id=None))
assert 'Reviewer rolünde değil' in call(mete, f'/task/{two}', dict(reviewer_id=4), 400)['error']
assert next(m for m in table()['members'] if m['id'] == 4)['roles'] == ['planner', 'preparer']
role(2, 'planner', False, 400)
role(4, 'planner', False)
assert 'Planner rolünü ver' in call(mete, '/engagement/2', dict(planner_ids=[4]), 400)['error']
role(4, 'planner', True)
call(mete, '/engagement/2', dict(planner_ids=[4]))
role(4, 'x', True, 400)
role(4, 'planner', 1, 400)
call(pelin, '/member/4', dict(role='planner', on=True), 403)
assert {p['id'] for p in call(mete, '/people?role=planner', method='get')['people']} == {1, 2, 4}
role(4, 'reviewer', True)
call(mete, '/engagement/2', dict(planner_ids=[]))
call(mete, f'/task/{two}', method='delete')
print('PASS: planners, preparers and reviewers come from their roles, and nobody reviews their own task.')
page = mete.get('/hub/group/1')
assert (
    page.status_code == 200
    and mete.get('/hub/group/1/settings').status_code == 200
    and dis.get('/hub/group/1').status_code == 404
)
call(mete, '', dict(kind='plan'), 400)
with app.app_context():
    db.session.get(User, 1).role = 'admin'
    db.session.commit()
mete = client('mete')
assert (
    mete.delete('/api/person/4').status_code == 200
    and task(tid)['reviewer'] is None
    and mete.delete('/api/engagement/1').status_code == 200
)
with app.app_context():
    assert [x.id for x in HubTask.query.order_by(HubTask.id)] == [other, second] and {
        h.task_id for h in [*HubHours.query, *HubWeekHours.query]
    } == {other, second}
call(mete, f'/task/{other}', method='delete')
call(mete, '', method='delete')
with app.app_context():
    assert (
        HubTask.query.count() == 1
        and not HubNote.query.count()
        and Booking.query.filter_by(engagement_id=3).count() == 1
    )
print('PASS: removing statuses, tags, members, people or engagements never leaves broken tasks.')
