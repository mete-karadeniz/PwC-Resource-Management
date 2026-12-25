from datetime import date
from werkzeug.security import generate_password_hash
from app import app, db, init_planner_schema, Workspace, User, Person, Title, Unit, Engagement, Booking, DailyAllocation, AppSettings
from models import HubGroup, HubHours, HubMember, HubEngagement, HubPlanner, HubStatus, HubTag, HubTask, HubTaskTag
# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
W = ['2027-01-04', '2027-01-11', '2027-01-18', '2027-01-25']
with app.app_context():
    init_planner_schema()
    db.session.add_all([Workspace(id=1, name='T', code='T'), Unit(workspace_id=1, short_name='FS', long_name='F'), Title(workspace_id=1, name='Manager'),
                        Engagement(id=1, workspace_id=1, name='Audit', client='Bank', category='FS'), Engagement(id=2, workspace_id=1, name='Tax', category='FS'), Engagement(id=3, workspace_id=1, name='GizliPlan', category='FS')])
    for pid, name in enumerate(('Mete', 'Pelin', 'Ada', 'Rana', 'Dış'), 1): db.session.add(Person(id=pid, workspace_id=1, name=name, title='Manager'))
    for uid, name in enumerate(('mete', 'pelin', 'ada', 'rana', 'dis'), 1): db.session.add(User(id=uid, username=name, password=generate_password_hash('test-only'), display_name=name, role='user', person_id=uid, workspace_id=1))
    db.session.add_all([HubGroup(id=1, workspace_id=1, name='Spirit', fields='actual,reviewer,priority,tags'), HubGroup(id=2, workspace_id=1, name='Öteki', fields='reviewer'),
                        HubStatus(id=1, group_id=1, name='Sürüyor', color='#145ba1', position=0), HubStatus(id=2, group_id=1, name='Reviewed', color='#2e7d4f', outcome='done', position=1), HubStatus(id=3, group_id=1, name='Cancelled', color='#a32020', outcome='cancelled', position=2),
                        HubTag(id=1, group_id=1, name='Acil', color='#a32020'), HubTag(id=9, group_id=2, name='Başka', color='#a32020'), HubEngagement(group_id=1, engagement_id=1), HubEngagement(group_id=1, engagement_id=2), HubEngagement(group_id=2, engagement_id=2), HubPlanner(group_id=1, engagement_id=1, person_id=2)])
    db.session.add_all([HubMember(group_id=1, person_id=i, is_manager=i == 1) for i in (1, 2, 3, 4)] + [HubMember(group_id=2, person_id=3, is_manager=True)])
    db.session.add_all([Booking(person_id=3, engagement_id=1, week_start=date(2027, 1, 11), hours=16, daily_allocations=[DailyAllocation(day=date(2027, 1, 11), hours=6)]), Booking(person_id=3, engagement_id=3, week_start=date(2027, 1, 11), hours=20)])
    db.session.commit()
def client(name): c = app.test_client(); assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302; return c
mete, pelin, ada, rana, dis = map(client, ('mete', 'pelin', 'ada', 'rana', 'dis'))
API = '/hub/api/group/1'
def call(c, path, data=None, status=200, method='post'):
    r = getattr(c, method)(API + path, json=data) if method != 'get' else c.get(API + path); assert r.status_code == status, (path, r.status_code, r.text[:300]); return r.json
def table(c=mete, scale='week', start=W[0]): return call(c, f'/table?scale={scale}&start={start}', method='get')
def task(tid, **kw): return next(t for t in table(**kw)['tasks'] if t['id'] == tid)

new = dict(engagement_id=1, name='  Kasa  sayımı ', preparer_id=3, reviewer_id=4, start='2027-01-06', end='2027-01-19', preparer_budget=20, reviewer_budget=0.05, spread=True, tags=[1], priority='high', note=' dikkat ')
tid = call(pelin, '/tasks', new)['id']; t = task(tid)
assert (t['name'], t['preparer'], t['reviewer'], t['status'], t['tags'], t['priority'], t['note']) == ('Kasa sayımı', 3, 4, 1, [1], 'high', 'dikkat')
assert t['hours']['preparer']['budget'][:4] == [6, 10, 4, 0] and t['hours']['preparer']['sum'] == [20, 0] and t['hours']['reviewer']['sum'][0] == .05
with app.app_context(): days = {h.day.isoformat(): h.budget for h in HubHours.query.filter_by(role='preparer')}; assert set(days.values()) == {2} and min(days) == '2027-01-06' and max(days) == '2027-01-19' and '2027-01-09' not in days
other = call(mete, '/tasks', dict(engagement_id=2, name='Boş'))['id']; assert task(other)['preparer'] is None and task(other)['start'] == ''
print('PASS: a task is planned with people, dates and budget; the budget is spread over its working days.')

for c, eid in ((ada, 1), (pelin, 2)): call(c, '/tasks', dict(engagement_id=eid, name='x'), 400)
call(dis, '/table', status=404, method='get'); call(dis, '/tasks', new, 404); call(dis, f'/task/{tid}', dict(name='x'), 404); call(dis, f'/load?from={W[0]}&to={W[1]}', status=404, method='get')
for bad in (dict(engagement_id=3), dict(engagement_id='1'), dict(name=' '), dict(preparer_id=5), dict(preparer_id='3'), dict(start='2027-02-01'), dict(start='x'), dict(start='', end=''), dict(preparer_budget=-1), dict(preparer_budget='5'), dict(preparer_budget=300), dict(tags=[9]), dict(priority='x'), dict(note=5)):
    before = len(table()['tasks']); call(pelin, '/tasks', dict(new, **bad), 400); assert len(table()['tasks']) == before, bad
for c in (ada, rana): call(c, f'/task/{tid}', dict(name='x'), 400); call(c, f'/task/{tid}', status=400, method='delete')
call(ada, f'/task/{tid}', dict(status_id=2)); assert task(tid)['status'] == 2; call(ada, f'/task/{tid}', dict(status_id=2, name='x'), 400); call(ada, f'/task/{other}', dict(status_id=2), 400); call(ada, f'/task/{tid}', dict(status_id=99), 400); call(rana, f'/task/{tid}', dict(status_id=None)); call(pelin, f'/task/{tid}', dict(status_id=1))
can = lambda c, i=tid: next(t for t in table(c)['tasks'] if t['id'] == i)['can']
assert can(ada) == dict(plan=False, status=True, actual=['preparer']) and can(pelin) == dict(plan=True, status=True, actual=[]) and can(mete)['actual'] == ['preparer', 'reviewer'] and not can(ada, other)['status']
print('PASS: planners and managers plan, the people on a task change its status, everyone else only looks.')

hours = lambda c, cells, status=200, role='preparer', measure='budget', scale='week', i=tid: call(c, f'/task/{i}/hours', dict(role=role, measure=measure, scale=scale, cells=[dict(start=s, hours=h) for s, h in cells]), status)
hours(pelin, [(W[0], 7), (W[1], 0)]); hours(pelin, [('2027-01-18', 3)], scale='day'); hours(ada, [(W[0], 5)], measure='actual'); hours(mete, [(W[1], 2)], measure='actual', role='reviewer')
assert task(tid)['hours']['preparer']['budget'][:4] == [7, 0, 5, 0] and task(tid)['hours']['preparer']['actual'][0] == 5 and task(tid)['hours']['reviewer']['actual'][1] == 2
day = task(tid, scale='day')['hours']['preparer']['budget']; assert day[:5] == [0, 0, 2.34, 2.33, 2.33] and day[10:12] == [3, 2]
hours(pelin, [(W[3], 4)]); assert task(tid)['hours']['preparer']['budget'][3] == 4
for c, kw in ((ada, {}), (rana, dict(measure='actual')), (pelin, dict(measure='actual')), (pelin, dict(role='x')), (pelin, dict(measure='x')), (pelin, dict(scale='month'))): hours(c, [(W[0], 1)], 400, **kw)
for cells in ([(W[0], -1)], [(W[0], 121)], [(W[0], '4')], [(W[0], True)], [('x', 1)], []): hours(pelin, cells, 400)
hours(pelin, [(W[0], 25)], 400, scale='day'); hours(mete, [(W[0], 6)], i=other)
with app.app_context(): db.session.get(HubGroup, 1).fields = 'reviewer'; db.session.commit()
hours(mete, [(W[0], 1)], 400, measure='actual')
with app.app_context(): db.session.get(HubGroup, 1).fields = 'actual,reviewer,priority,tags'; db.session.commit()
print('PASS: weeks and days show the same hours; budget and own actual hours have separate rights.')

second = ada.post('/hub/api/group/2/tasks', json=dict(engagement_id=2, name='Öteki iş', preparer_id=3, start=W[1], end='2027-01-15', preparer_budget=10, spread=True)).json['id']
data = table(); assert data['load']['3'][1] == [0, 10, 36] and data['load']['3'][0] == [7, 0, 0] and data['booked'] == {'3:1': [0, 16] + [0] * 11} and data['capacity'][0] == 45 and 'Öteki' not in str(data) and 'GizliPlan' not in str(data)
days = table(scale='day', start=W[1]); assert days['load']['3'][0] == [0, 2, 12] and days['capacity'][0] == 9 and len(days['columns']) == 15 and days['columns'][5]['start'] == W[2]
period = call(ada, f'/load?from=2027-01-04&to=2027-01-17', method='get'); assert period['load']['3'] == [7, 10, 36] and period['capacity'] == 90
call(pelin, f'/task/{tid}', dict(status_id=3)); assert table()['load']['3'][0] == [0, 0, 0]; call(pelin, f'/task/{tid}', dict(status_id=1))
for q in ('from=x&to=y', f'from={W[1]}&to={W[0]}', ''): call(ada, '/load?' + q, status=400, method='get')
call(ada, '/table?start=x', status=400, method='get'); assert table(start='2027-01-07')['start'] == W[0]
print('PASS: load adds this group, other groups and the plan without naming hidden work; cancelled tasks do not count.')

call(pelin, f'/task/{tid}', dict(start='2027-01-11', end='2027-01-12', preparer_budget=9, spread=True)); t = task(tid); assert t['hours']['preparer']['budget'][:4] == [0, 9, 0, 0] and t['hours']['preparer']['actual'][0] == 5
call(pelin, f'/task/{tid}', dict(end='2027-01-01'), 400); call(pelin, f'/task/{tid}', dict(preparer_budget=100, spread=True), 400); assert task(tid)['preparer_budget'] == 9
call(mete, '/list/statuses', dict(items=[dict(id=2, name='Reviewed', color='#2e7d4f', outcome='done')])); call(mete, '/list/tags', dict(items=[])); t = task(tid); assert t['status'] is None and t['tags'] == []
call(mete, '/engagement/1', status=400, method='delete'); call(mete, '/member/3', method='delete'); assert task(tid)['preparer'] is None and task(tid)['hours']['preparer']['sum'][0] == 9
page = mete.get('/hub/group/1'); assert page.status_code == 200 and mete.get('/hub/group/1/settings').status_code == 200 and dis.get('/hub/group/1').status_code == 404
call(mete, '', dict(kind='plan')); assert mete.get('/hub/group/1').headers['Location'].endswith('/settings'); call(mete, '', dict(kind='tasks'))
with app.app_context(): db.session.get(User, 1).role = 'admin'; db.session.commit()
mete = client('mete'); assert mete.delete('/api/person/4').status_code == 200 and task(tid)['reviewer'] is None and mete.delete('/api/engagement/1').status_code == 200
with app.app_context(): assert [x.id for x in HubTask.query.order_by(HubTask.id)] == [other, second] and {h.task_id for h in HubHours.query} == {other, second}
call(mete, f'/task/{other}', method='delete'); call(mete, '', method='delete')
with app.app_context(): assert HubTask.query.count() == 1 and Booking.query.filter_by(engagement_id=3).count() == 1
print('PASS: removing statuses, tags, members, people or engagements never leaves broken tasks.')
