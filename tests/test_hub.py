from bs4 import BeautifulSoup
from werkzeug.security import generate_password_hash
from app import app
from database import db
from models import Workspace, User, Person, PersonDepartment, Title, Unit, Engagement
from schema import init_planner_schema
from models import (
    HubPlanner,
    HubSub,
    HubSubPerson,
    HubSubEngagement,
    HubGroup,
    HubMember,
    HubStatus,
    HubTag,
    HubEngagement,
)

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
from sqlalchemy import inspect, text

with app.app_context():
    # The first Hub version had only "counts as done" on a status.
    with db.engine.begin() as con:
        con.execute(
            text(
                "CREATE TABLE hub_groups (id INTEGER PRIMARY KEY, workspace_id INTEGER NOT NULL, name VARCHAR(80) NOT NULL, description VARCHAR(300) NOT NULL, color VARCHAR(7) NOT NULL, fields VARCHAR(200) NOT NULL, created_by VARCHAR(100) NOT NULL, created_at DATETIME)"
            )
        )
        con.execute(
            text(
                "CREATE TABLE hub_statuses (id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL, name VARCHAR(40) NOT NULL, color VARCHAR(7) NOT NULL, is_done BOOLEAN NOT NULL, position INTEGER NOT NULL)"
            )
        )
        con.execute(text("INSERT INTO hub_groups VALUES (70,1,'Eski','','#d04a02','due,engagement,tags','x',NULL)"))
        con.execute(
            text("INSERT INTO hub_statuses VALUES (70,70,'Bitti',  '#d04a02',1,0),(71,70,'Yeni','#d04a02',0,1)")
        )
    init_planner_schema()
    init_planner_schema()
    old = db.session.get(HubGroup, 70)
    assert (old.kind, old.get_fields(), [s.outcome for s in old.statuses]) == (
        'tasks',
        ['tags'],
        ['done', ''],
    ) and 'is_done' not in {c['name'] for c in inspect(db.engine).get_columns('hub_statuses')}
    db.session.delete(old)
    db.session.commit()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Workspace(id=2, name='B', code='B'),
            Unit(workspace_id=1, short_name='FS', long_name='F'),
            Unit(workspace_id=1, short_name='TR', long_name='T'),
            Title(workspace_id=1, name='Manager'),
            Person(id=90, workspace_id=2, name='Yabancı', title='Manager'),
            Engagement(id=1, workspace_id=1, name='Audit', category='FS', manager_id=2),
            Engagement(id=2, workspace_id=1, name='GizliIs', category='TR'),
            Engagement(id=9, workspace_id=2, name='Baska', category='FS'),
        ]
    )
    for pid, name, unit, active in (
        (1, 'Ada', 'FS', True),
        (2, 'Bora', 'FS', True),
        (3, 'Can', 'TR', True),
        (4, 'Derya', 'TR', True),
        (5, 'Eski', 'TR', False),
    ):
        db.session.add_all(
            [
                Person(id=pid, workspace_id=1, name=name, title='Manager', is_active=active),
                PersonDepartment(person_id=pid, department=unit),
            ]
        )
    for uid, name, role, pid, ws in (
        (1, 'boss', 'admin', None, 1),
        (2, 'bora', 'planner', 2, 1),
        (3, 'can', 'user', 3, 1),
        (4, 'derya', 'user', 4, 1),
        (5, 'loose', 'user', None, 1),
        (6, 'other', 'admin', 90, 2),
    ):
        db.session.add(
            User(
                id=uid,
                username=name,
                password=generate_password_hash('test-only'),
                display_name=name,
                role=role,
                person_id=pid,
                workspace_id=ws,
            )
        )
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


boss, bora, can, derya, loose, other = map(client, ('boss', 'bora', 'can', 'derya', 'loose', 'other'))


def call(c, path, data=None, status=200, method='post'):
    r = getattr(c, method)(path, json=data)
    assert r.status_code == status, (path, r.status_code, r.text[:300])
    return r.json


def doc(c, path):
    r = c.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return BeautifulSoup(r.data, 'html.parser')


made = call(bora, '/hub/api/groups', dict(name='  Spirit  ekibi ', color='#D04A02', description=''))
gid, api = made['id'], f"/hub/api/group/{made['id']}"
page = made['url']
for bad in (
    dict(name=' ', color='#d04a02'),
    dict(name='x' * 81, color='#d04a02'),
    dict(name='A', color='red'),
    dict(name='A', color='#d04a02;x:y'),
    dict(name=5, color='#d04a02'),
    {},
    [],
):
    call(bora, '/hub/api/groups', bad, 400)
assert (
    'bir kişi kaydına bağlı' in call(loose, '/hub/api/groups', dict(name='A', color='#d04a02'), 400)['error']
    and 'bağlı değil' in doc(loose, '/hub/').text
    and not doc(loose, '/hub/').select('#hub-new')
)
assert 'Spirit ekibi' in doc(bora, '/hub/').text and doc(bora, page).select_one(
    '[data-person="2"] [data-role=manager][aria-pressed=true]'
)
print('PASS: anyone linked to a person creates a group and becomes its manager.')

for c in (can, other):
    assert c.get(page).status_code == 404 and 'Spirit' not in c.get('/hub/').text
    call(c, api, dict(name='Hack'), 404)
    call(c, api + '/members', dict(person_ids=[3]), 404)
call(loose, api, dict(name='Hack'), 404)
assert app.test_client().get(page).status_code == 302
call(app.test_client(), api, dict(name='x'), 401)
assert (
    'Diğer gruplar' in doc(boss, '/hub/').text
    and doc(boss, page).select_one('[data-hub-head]')
    and 'sistem adminleri görebilir' in doc(bora, page).text
)
assert call(bora, api + '/members', dict(person_ids=[3, 3]))['added'] == 1
assert call(bora, api + '/members', dict(unit='TR'))['added'] == 1
for bad in (
    dict(person_ids=[3]),
    dict(person_ids=[90]),
    dict(person_ids=[5]),
    dict(person_ids=[]),
    dict(person_ids='3'),
    dict(person_ids=['1']),
    dict(unit='NO'),
    {},
):
    call(bora, api + '/members', bad, 400)
view = doc(can, page)
assert (
    'Spirit' in doc(can, '/hub/').text
    and not view.select('[data-hub-list], [data-hub-head], #hub-delete, [data-remove-member], #hub-person')
    and view.select_one('#hub-leave')
)
for path, data in (
    ('', dict(name='X')),
    ('/list/statuses', dict(items=[])),
    ('/members', dict(person_ids=[1])),
    ('/member/2', dict(role='manager', on=False)),
    ('/engagements', dict(engagement_id=1)),
):
    call(can, api + path, data, 403)
for path in ('', '/member/2', '/engagement/1'):
    call(can, api + path, status=403, method='delete')
print(
    'PASS: groups are invisible to outsiders and other workspaces, members only look, managers and system admins change.'
)

save = lambda items, status=200, kind='statuses', c=bora: call(c, f'{api}/list/{kind}', dict(items=items), status)
ids = save(
    [
        dict(name='Hazırlanıyor', color='#145ba1'),
        dict(name='Completed', color='#2e7d4f', outcome='done'),
        dict(name='Reviewed', color='#70438f', outcome='done'),
    ]
)['ids']
again = save(
    [
        dict(id=ids[2], name='İncelendi', color='#70438f', outcome='done'),
        dict(id=ids[0], name='Hazırlanıyor', color='#e0a100', outcome=None),
        dict(name='Yeni', color='#5c5c5c'),
    ]
)['ids']
assert again[:2] == [ids[2], ids[0]] and again[2] not in ids
with app.app_context():
    assert [(s.name, s.color, s.outcome) for s in db.session.get(HubGroup, gid).statuses] == [
        ('İncelendi', '#70438f', 'done'),
        ('Hazırlanıyor', '#e0a100', ''),
        ('Yeni', '#5c5c5c', ''),
    ] and HubStatus.query.count() == 3
one = dict(name='A', color='#5c5c5c')
for bad in (
    [one, dict(one, name=' a ')],
    [dict(one, name='')],
    [dict(one, color='x')],
    [dict(one, outcome='open')],
    [dict(one, outcome=True)],
    [dict(one, id=999)],
    [dict(one, id=again[0]), dict(one, name='B', id=again[0])],
    [dict(one, name=str(i)) for i in range(21)],
    'x',
    [1],
):
    save(bad, 400)
save([dict(name='Acil', color='#a32020')], kind='tags')
call(bora, api + '/list/other', dict(items=[]), 404)
second = call(can, '/hub/api/groups', dict(name='kankiler', color='#1f7a8c'))
call(can, f"/hub/api/group/{second['id']}/list/statuses", dict(items=[dict(one, id=again[0])]), 400)
with app.app_context():
    assert HubStatus.query.count() == 3 and HubTag.query.count() == 1
call(bora, api, dict(name='Spirit', description=' Bizim  ekip ', color='#2E7D4F', fields=['tags', 'actual']))
call(bora, api, dict(fields=['x']), 400)
call(bora, api, dict(kind='plan'), 400)
call(bora, api, dict(kind='tasks'), 400)
with app.app_context():
    group = db.session.get(HubGroup, gid)
    assert (group.name, group.description, group.color, group.get_fields()) == (
        'Spirit',
        'Bizim ekip',
        '#2e7d4f',
        ['actual', 'tags'],
    )
view = doc(can, page)
assert (
    [x.get_text(strip=True) for x in view.select('#hub-statuses .hub-chip')]
    == ['İncelendiBitti', 'Hazırlanıyor', 'Yeni']
    and 'Actual time' in view.select_one('#hub-fields').text
    and 'Öncelik' not in view.select_one('#hub-fields .hub-chips').text
)
planlike = call(can, '/hub/api/groups', dict(name='tablo', color='#1f7a8c', kind='plan'))
assert (
    'Durumları yaz' not in doc(can, f"/g/{planlike['id']}/setup").select_one('#hub-steps').text
    and can.get(f"/hub/group/{planlike['id']}/settings").headers['Location'] == f"/g/{planlike['id']}/setup"
)
view = doc(can, f"/g/{planlike['id']}/setup")
assert view.select('[data-hub-list=statuses], #hub-months') and not view.select(
    '[name=kind], [data-outcome], #hub-tags, #hub-fields'
)
call(can, f"/hub/api/group/{planlike['id']}", method='delete')
call(can, '/hub/api/groups', dict(name='x', color='#1f7a8c', kind='y'), 400)
print('PASS: a group works with tasks or like the plan, which is chosen once.')
print(
    'PASS: statuses and tags keep their identity when renamed or reordered; bad lists change nothing; names, colour and fields are checked.'
)

call(bora, api + '/member/2', dict(role='manager', on=False), 400)
call(bora, api + '/member/2', status=400, method='delete')
call(bora, api + '/member/3', dict(role='manager', on='x'), 400)
call(bora, api + '/member/1', dict(role='manager', on=True), 404)
call(bora, api + '/member/3', dict(role='manager', on=True))
call(can, api + '/member/2', dict(role='manager', on=False))
call(bora, api, dict(name='X'), 403)
assert call(derya, api + '/member/4', method='delete')['url'] == '/hub/' and derya.get(page).status_code == 404
call(can, api + '/member/2', dict(role='manager', on=True))
assert {x['name'] for x in call(can, '/hub/api/people', method='get')['people']} == {'Ada', 'Bora', 'Can', 'Derya'}
print('PASS: a group keeps at least one manager; managers appoint others and members may leave.')

options = {o['data-id'] for o in doc(bora, page).select('#hub-engagement-options option')}
assert options == {'1'}
call(bora, api + '/engagements', dict(engagement_id=1))
assert 'Audit' in doc(can, page).text and 'GizliIs' not in bora.get(page).text
for bad in (1, 2, 9, 'x', None):
    call(bora, api + '/engagements', dict(engagement_id=bad), 400)
call(boss, api + '/engagements', dict(engagement_id=2))
call(bora, api + '/engagement/2', method='delete')
call(bora, api + '/engagement/2', status=404, method='delete')
print('PASS: managers offer only engagements they may see themselves.')

assert (
    can.get('/').headers['Location'] == '/hub/'
    and can.get('/merge').status_code == 200
    and can.get('/').headers['Location']
    == '/merge'
    == can.get('/login', follow_redirects=False).headers['Location'].replace('/', '/merge')
)
assert (
    can.get('/hub/').status_code == 200
    and can.get('/').headers['Location'] == '/hub/'
    and can.get('/hub/api/people').status_code != 500
    and can.get('/hub/side/plan')
)
assert (
    can.get('/').headers['Location'] == '/merge'
    and can.get('/hub/side/hub').headers['Location'] == '/hub/'
    and can.get('/').headers['Location'] == '/hub/'
)
nav = doc(can, page)
assert (
    nav.select_one('.side-switch [aria-current]').text.strip() == 'Hub'
    and not nav.select('.sidebar-nav a[href="/merge"]')
    and [a.text.strip() for a in nav.select('.sidebar-nav > a')] == ['Gruplarım', 'kankiler', 'Spirit']
)
can.get('/logout')
assert (
    can.post('/login', data={'username': 'can', 'password': 'test-only'}).headers['Location'] == '/'
    and can.get('/').headers['Location'] == '/hub/'
)
can.get('/logout')
can.post('/login', data={'username': 'bora', 'password': 'test-only'})
assert can.get('/').headers['Location'] == '/merge'
can.get('/logout')
can.post('/login', data={'username': 'can', 'password': 'test-only'})
can.get('/hub/side/plan')
assert (
    can.get('/').headers['Location'] == '/merge'
    and can.get('/hub/side/x').status_code == 404
    and doc(can, '/merge').select_one('.side-switch [aria-current]').text.strip() == 'Plan'
)
print('PASS: Plan and Hub have their own menu, and the side used last opens after signing in.')

call(bora, api, dict(layout='split'))
call(bora, api, dict(layout='x'), 400)
assert doc(bora, page).select_one('[name=layout][checked]')['value'] == 'split'
subs = save([dict(name='Denetim', color='#145ba1'), dict(name='Vergi', color='#d04a02')], kind='subs')['ids']
call(bora, api + '/member/3', dict(sub_ids=subs))
call(bora, api + '/member/2', dict(sub_ids=[subs[0]]))
assert call(bora, api + '/members', dict(person_ids=[1, 4], sub_ids=[subs[1]]))['added'] == 2
call(bora, api + '/engagement/1', dict(sub_ids=subs))
call(bora, api + '/engagement/1', dict(planner_ids=[3, 1, 3]), 400)
[call(bora, api + f'/member/{p}', dict(role='planner', on=True)) for p in (1, 3)]
call(bora, api + '/engagement/1', dict(planner_ids=[3, 1, 3]))
for path, bad in (
    ('/member/3', dict(sub_ids=[999])),
    ('/member/3', dict(sub_ids='x')),
    ('/engagement/1', dict(sub_ids=[True])),
    ('/engagement/1', dict(planner_ids=[90])),
    ('/engagement/1', dict(planner_ids=['3'])),
    ('/engagement/1', {}),
):
    call(bora, api + path, bad, 400)
call(bora, api + '/engagement/2', dict(planner_ids=[3]), 404)
call(derya, api + '/engagement/1', dict(planner_ids=[4]), 403)
people = lambda: {(row.sub_id, row.person_id) for row in HubSubPerson.query}
with app.app_context():
    assert (
        people() == {(subs[0], 3), (subs[1], 3), (subs[0], 2), (subs[1], 1), (subs[1], 4)}
        and {row.person_id for row in HubPlanner.query} == {1, 3}
        and HubSubEngagement.query.count() == 2
    )
view = doc(bora, page)
assert (
    [x.get_text(strip=True) for x in view.select('[data-engagement="1"] [data-planner]')] == ['Ada', 'Can']
    and not view.select('.hub-warn')
    and 'Ada' in doc(derya, page).select_one('#hub-engagements').text
    and not doc(derya, page).select('[data-sub-pick], [data-add-planner]')
)
assert {p['id'] for p in call(derya, api + '/people', method='get')['people']} == {1, 2, 3, 4}
assert loose.get(api + '/people').status_code == 404
save([dict(id=subs[1], name='Vergi 2', color='#d04a02')], kind='subs')
call(bora, api + '/member/1', method='delete')
with app.app_context():
    assert (
        people() == {(subs[1], 3), (subs[1], 4)}
        and {row.person_id for row in HubPlanner.query} == {3}
        and HubSubEngagement.query.count() == 1
    )
print(
    'PASS: subhubs hold several members and engagements, planners come from the members, and removing either cleans up after itself.'
)

assert boss.delete('/api/engagement/1').status_code == 200 and boss.delete('/api/person/3').status_code == 200
with app.app_context():
    assert (
        not HubEngagement.query.count()
        and not HubPlanner.query.count()
        and not HubSubEngagement.query.count()
        and not HubMember.query.filter_by(person_id=3).count()
        and people() == {(subs[1], 4)}
    )
assert 'Yöneticisi yok' in doc(boss, '/hub/').text
call(boss, f"/hub/api/group/{second['id']}", method='delete')
call(bora, api, method='delete')
with app.app_context():
    assert (
        not any(
            model.query.count()
            for model in (
                HubGroup,
                HubMember,
                HubStatus,
                HubTag,
                HubEngagement,
                HubSub,
                HubSubPerson,
                HubSubEngagement,
                HubPlanner,
            )
        )
        and Person.query.filter_by(workspace_id=1).count() == 4
    )
print('PASS: deleting people, engagements or groups leaves nothing behind in the Hub and nothing missing in the plan.')
