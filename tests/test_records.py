import io, re
from bs4 import BeautifulSoup
from sqlalchemy import inspect, text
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
    EngagementUnit,
    AppSettings,
)
from schema import init_planner_schema

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
ctx = app.app_context()
ctx.push()
# An older database: no new columns and no engagement_units table.
with db.engine.begin() as con:
    con.execute(
        text(
            'CREATE TABLE workspaces (id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, code VARCHAR(10) NOT NULL, created_at DATETIME)'
        )
    )
    con.execute(
        text(
            'CREATE TABLE persons (id INTEGER PRIMARY KEY, workspace_id INTEGER NOT NULL, name VARCHAR(100) NOT NULL, title VARCHAR(100) NOT NULL, email VARCHAR(150), is_active BOOLEAN NOT NULL, created_at DATETIME)'
        )
    )
    con.execute(
        text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(100) NOT NULL, password VARCHAR(200) NOT NULL, display_name VARCHAR(100) NOT NULL, email VARCHAR(200), role VARCHAR(20), workspace_id INTEGER NOT NULL, last_login DATETIME, created_at DATETIME)"
        )
    )
    con.execute(
        text(
            "CREATE TABLE engagements (id INTEGER PRIMARY KEY, workspace_id INTEGER NOT NULL, name VARCHAR(200) NOT NULL, client VARCHAR(200), category VARCHAR(50) NOT NULL, status VARCHAR(50), start_date DATE, end_date DATE, created_at DATETIME)"
        )
    )
    con.execute(text("INSERT INTO workspaces (id,name,code) VALUES (1,'Test','TEST')"))
    con.execute(
        text(
            "INSERT INTO persons (id,workspace_id,name,title,email,is_active) VALUES (1,1,'Ada Işık','Manager','ada@x.com',1),(2,1,'Cem Ak','Partner','',1)"
        )
    )
    con.execute(
        text(
            "INSERT INTO engagements (id,workspace_id,name,client,category,status) VALUES (1,1,'Audit','Bank','FS','Active'),(2,1,'Tax','Corp','TR','Active')"
        )
    )
init_planner_schema()
init_planner_schema()
assert [(u.engagement_id, u.unit) for u in EngagementUnit.query.order_by(EngagementUnit.engagement_id)] == [
    (1, 'FS'),
    (2, 'TR'),
]
assert 'guid' in {c['name'] for c in inspect(db.engine).get_columns('persons')} and db.session.get(
    Engagement, 1
).get_units() == ['FS']
print('PASS: an older database gets the new fields and keeps its units; running the upgrade twice changes nothing.')

db.session.add_all(
    [
        Unit(workspace_id=1, short_name='FS', long_name='Fin', sort_order=1),
        Unit(workspace_id=1, short_name='TR', long_name='Tax', sort_order=2),
        Unit(workspace_id=1, short_name='OLD', long_name='Old', is_active=False),
        Title(workspace_id=1, name='Manager'),
        Title(workspace_id=1, name='Partner'),
        Workspace(id=2, name='B', code='B'),
        Person(id=9, workspace_id=2, name='Foreign', title='Manager', email='f@x.com'),
        User(
            username='a', password=generate_password_hash('test-only'), display_name='A', role='admin', workspace_id=1
        ),
        User(username='u', password=generate_password_hash('test-only'), display_name='U', role='user', workspace_id=1),
    ]
)
db.session.commit()
AppSettings.set(1, 'week_start', '2027-01-04')
AppSettings.set(1, 'week_end', '2027-01-25')


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


def fresh():
    from flask import g

    g.pop('_login_user', None)


c = client('a')


def post(path, data, status=200):
    fresh()
    r = c.post(path, json=data)
    assert r.status_code == status, (path, r.status_code, r.text[:300])
    return r.json


def doc(path):
    fresh()
    r = c.get(path)
    assert r.status_code == 200, path
    return BeautifulSoup(r.data, 'html.parser')


person = dict(
    name='Ada Işık',
    title='Manager',
    units=['FS', 'TR'],
    email='ada@x.com',
    guid='G-1',
    title_short='M',
    title_2='Lead',
    city='İstanbul',
)
post('/api/profile/person/1', person)
ada = db.session.get(Person, 1)
assert (ada.guid, ada.title_short, ada.title_2, ada.city, sorted(ada.get_departments())) == (
    'G-1',
    'M',
    'Lead',
    'İstanbul',
    ['FS', 'TR'],
)
for bad in (
    dict(guid='g-1'),
    dict(email='ADA@x.com'),
    dict(title=None),
    dict(units=['NO']),
    dict(units='FS'),
    dict(city='x' * 101),
    dict(name=' '),
):
    post('/api/person', dict(dict(name='New', title='Manager', units=['FS']), **bad), 400)
assert (
    post('/api/person', dict(name='New', title='Manager', units=['TR']))['id']
    and Person.query.filter_by(workspace_id=1).count() == 3
)
eng = dict(
    name='Audit',
    client='Bank',
    status='Active',
    units=['FS', 'TR'],
    ipower_code='IP1',
    leader_id='1',
    leader2_id='',
    manager_id='2',
)
post('/api/profile/engagement/1', eng)
db.session.expire_all()
e = db.session.get(Engagement, 1)
assert (e.unit_text, e.category, e.leader.name, e.leader2, e.manager.name, e.manager2, e.ipower_code) == (
    'FS | TR',
    'FS',
    'Ada Işık',
    None,
    'Cem Ak',
    None,
    'IP1',
)
for bad in (dict(units=[]), dict(leader_id='9'), dict(leader_id='x'), dict(ipower_code='ip1'), dict(status='Nope')):
    post('/api/engagement', dict(dict(eng, name='X', ipower_code='IP9'), **bad), 400)
db.session.get(Engagement, 2).set_units(['TR', 'OLD'])
db.session.commit()
post('/api/profile/engagement/2', dict(name='Tax', client='Corp', status='Active', units=['TR']))
db.session.expire_all()
assert db.session.get(Engagement, 2).unit_text == 'TR | OLD'
print(
    'PASS: person and engagement fields are saved and checked; duplicate codes, foreign people and unknown units are refused.'
)

for pid, eid, hours in ((1, 1, 20), (2, 2, 10)):
    post('/api/booking', dict(person_id=pid, engagement_id=eid, week_start='2027-01-04', hours=hours))
num = lambda node: float(node.get_text(strip=True).replace(',', '.') or 0)
page = doc('/merge')
total = {s: num(page.select_one(f'[data-cat="{s}"][data-week="2027-01-04"]')) for s in ('FS', 'TR')}
assert total == {'FS': 20, 'TR': 30}
assert [r['data-plan-key'] for r in page.select('tr[data-plan-id="1"]')] == ['FS:1', 'TR:1'] and [
    x['data-unit'] for x in page.select('[data-plan-engagement="1"]')
] == ['FS', 'TR']
for unit, ids in (('FS', {'1'}), ('TR', {'1', '2'})):
    page = doc('/unit/' + unit)
    assert {r['data-plan-id'] for r in page.select('tr[data-plan-id]')} == ids and page.select_one(
        '[data-hours="20.0"]'
    )
    assert doc('/unit/' + unit + '?scale=day').select_one('#grid-daily-data')
fresh()
book = c.post(
    '/export/planner.xlsx',
    json=dict(
        page='merge',
        mode='plan',
        pairs=[[1, 1], [1, 1], [2, 2]],
        sections=[dict(title='', rows=[[[0, 1, 1, 'x', True, '']]])],
    ),
)
from openpyxl import Workbook, load_workbook

sheet = load_workbook(io.BytesIO(book.data))['Booking verisi']
assert sheet.max_row == 3 and sheet['F2'].value == 'FS | TR'
print('PASS: a job in two units shows its full hours in both, and is exported once.')

page = doc('/search/engagement/1')
assert (
    'IP1' in page.text
    and [a.text for a in page.select('.detail-facts a')] == ['Ada Işık', 'Cem Ak']
    and page.select_one('[data-name="leader_id"][data-value="1"]')
)
assert (
    len(page.select('#profile-form [name=units][checked]')) == 2
    and 'G-1' in doc('/search/person/1').text
    and len(doc('/manage/engagements').select('[data-eng-item="1"]')) == 2
)
fresh()
u = client('u')
fresh()
assert 'G-1' not in u.get('/search/person/1').text
fresh()
assert u.post('/api/settings/unit-label', json={'name': 'X'}).status_code == 403
fresh()
assert (
    c.get('/api/quick-search?q=ip1').json['engagements'][0]['name'] == 'Audit' and 'Audit' in doc('/search?q=IP1').text
)
post('/api/settings/unit-label', {'name': 'LoS'})
page = doc('/availability')
assert 'LoS' in page.text
for path in (
    '/merge',
    '/unit/FS',
    '/availability',
    '/dashboard',
    '/search?tab=find',
    '/manage/people',
    '/manage/engagements',
    '/admin/settings',
    '/search/engagement/1',
    '/search/person/1',
):
    left = [
        t
        for t in re.findall(r'[^\n]*[üÜ]nite[^\n]*', doc(path).get_text())
        if 'yerine kullanılacak' not in t and 'Boş bırakılırsa' not in t and 'function' not in t and '//' not in t
    ]
    assert not left, (path, left[:3])
post('/api/settings/unit-label', {'name': ''})
assert 'Üniteler' in doc('/merge').select_one('.sidebar-nav').text
post('/api/settings/unit-label', {'name': 'x' * 31}, 400)
print('PASS: detail pages, search and the unit name setting.')


def load(kind, rows, status=303):
    page = doc('/manage/' + kind)
    token = page.select_one('.bulk-import [name=csrf_token]')['value']
    fresh()
    r = c.post(
        '/admin/bulk-import/' + kind,
        data=dict(csrf_token=token, file=(io.BytesIO(rows.encode('utf-8-sig')), 'a.csv')),
        content_type='multipart/form-data',
    )
    assert r.status_code == status, (
        r.status_code,
        BeautifulSoup(r.data, 'html.parser').select_one('.content-area').get_text(' ', strip=True)[:600],
    )
    db.session.expire_all()
    return (doc('/manage/' + kind) if status == 303 else BeautifulSoup(r.data, 'html.parser')).get_text(' ', strip=True)


fresh()
template = lambda kind: load_workbook(io.BytesIO(c.get(f'/admin/bulk-import/{kind}/template').data))
sheet = template('people')
head = ';'.join(cell.value for cell in sheet['Kişiler'][1])
assert {'Partner', 'Manager'} <= {r[0].value for r in sheet['Unvanlar'].iter_rows(min_row=2)}
assert [str(v.sqref) for v in sheet['Kişiler'].data_validations.dataValidation] == ['D2:D2000', 'H2:H2000']
assert head == 'Name;Mail;Guid;Title;Title Short;Title 2;City;Unit'
fresh()
sheet = template('engagements')
ehead = ';'.join(cell.value for cell in sheet['Engagementlar'][1])
assert [str(v.sqref) for v in sheet['Engagementlar'].data_validations.dataValidation][1] == 'I2:I2000'
assert (
    ehead
    == 'Engagement Name;Client Name;Engagement Leader;Engagement Leader 2;Engagement Manager;Engagement Manager 2;iPower Code;Unit;Status'
)
out = load(
    'people',
    head
    + '\nAda Yeni;ada2@x.com;g-1;Partner;;;;TR\nCem Ak;cem@x.com;G-2;Partner;P;;Ankara;FS | TR\nEla Su;ela@x.com;G-3;Manager;M;;İzmir;FS|TR\nEla Su;ela2@x.com;G-4;Manager;;;;\n',
)
assert '2 kişi eklendi, 2 kayıt güncellendi' in out, out[:400]
ada, cem = db.session.get(Person, 1), db.session.get(Person, 2)
assert (ada.name, ada.email, ada.title, ada.city, ada.get_departments()) == (
    'Ada Yeni',
    'ada2@x.com',
    'Partner',
    'İstanbul',
    ['TR'],
) and (cem.guid, cem.city, sorted(cem.get_departments())) == ('G-2', 'Ankara', ['FS', 'TR'])
assert '0 kişi eklendi, 0 kayıt güncellendi, 1 kayıt zaten aynıydı' in load('people', 'mail;name\ncem@x.com;Cem Ak\n')
count = Person.query.count()
out = load(
    'people',
    'Name;Mail;Guid;Title;Unit\nOk Kişi;ok@x.com;G-8;Manager;FS\nA;;;Chief;FS\nB;;;Manager;ZZ\nCem Ak;cem@x.com;G-9;;\nElif;ada2@x.com;G-2;;\nEla Su;;;;\nYeni;;;;\nTekrar;t@x.com;;Manager;\nTekrar;t@x.com;;Manager;\n',
    400,
)
for part in (
    'Satır 3:',
    'Chief',
    'ZZ',
    'Satır 5:',
    'Guid bilgisi farklı',
    'birden fazla kayda ait',
    'birden fazla kayıt var',
    'Title zorunlu',
    'dosyada tekrarlanıyor',
):
    assert part in out, (part, out[:900])
assert 'Satır 2:' not in out and Person.query.count() == count and not Person.query.filter_by(guid='G-8').count()
for text_, message in (('Name;Foo\nA;B\n', 'Foo'), ('Mail\na@x.com\n', 'zorunlu'), ('Name;name\nA;B\n', 'iki kez')):
    assert message in load('people', text_)
out = load(
    'engagements',
    ehead
    + '\nAudit 2027;Bank;ela@x.com;;Cem Ak;G-3;ip1;TR | FS;\nTax;Corp;;;;;IP2;;Pipeline\nBrand New;Zed;Ada Yeni;;;;IP3;FS;\n',
)
assert '1 engagement eklendi, 2 kayıt güncellendi' in out, out[:400]
one, two = db.session.get(Engagement, 1), db.session.get(Engagement, 2)
assert (one.name, one.unit_text, one.leader.name, one.manager.name, one.manager2.guid, one.status) == (
    'Audit 2027',
    'TR | FS',
    'Ela Su',
    'Cem Ak',
    'G-3',
    'Active',
)
assert (two.ipower_code, two.status, two.unit_text) == ('IP2', 'Pipeline', 'TR | OLD') and Engagement.query.filter_by(
    name='Brand New'
).one().leader_id == 1
out = load(
    'engagements',
    'Engagement Name;Engagement Leader;Unit;Status\nP;Ela Su;FS;\nQ;Nobody;FS;\nR;;;\nS;;FS;Bad\nT;f@x.com;FS;\n',
    400,
)
for part in (
    'birden fazla kişi var',
    '"Nobody" kişi listesinde yok',
    'Unit zorunlu',
    'durum Active',
    '"f@x.com" kişi listesinde yok',
):
    assert part in out, (part, out[:900])
assert 'Eski' in load('engagements', 'name;unit;client;status\nEski;FS;C;Active\n')


def load_excel(kind, *rows, status=303, filename='a.xlsx', book=None, sheet=None):
    book = book or Workbook()
    for row in rows:
        (book[sheet] if sheet else book.active).append(row)
    out = io.BytesIO()
    book.save(out)
    token = doc('/manage/' + kind).select_one('.bulk-import [name=csrf_token]')['value']
    fresh()
    r = c.post('/admin/bulk-import/' + kind, data=dict(csrf_token=token, file=(io.BytesIO(out.getvalue()), filename)))
    assert r.status_code == status, r.status_code
    db.session.expire_all()
    return (doc('/manage/' + kind) if status == 303 else BeautifulSoup(r.data, 'html.parser')).get_text(' ', strip=True)


# The template itself, filled in; Excel keeps codes as numbers and leaves out empty cells at the end.
filled = load_excel(
    'people', ['Excel Kişi', 'excel@x.com', 771234, 'Manager', None, None, None, 'FS | TR'], book=template('people')
)
assert '1 kişi eklendi' in filled, filled[:400]
made = Person.query.filter_by(name='Excel Kişi').one()
assert (made.guid, made.title, sorted(made.get_departments())) == ('771234', 'Manager', ['FS', 'TR'])
assert '1 kayıt güncellendi' in load_excel(
    'people', ['Guid', 'Name', 'City'], [771234.0, 'Excel Kişi', 'Bursa'], [None]
)
assert db.session.get(Person, made.id).city == 'Bursa' and '1 kayıt zaten aynıydı' in load_excel(
    'people', ['Name', 'Guid', 'City'], ['Excel Kişi', '771234']
)
assert '1 engagement eklendi' in load_excel(
    'engagements',
    ['Excel İşi', 'Müşteri', 'excel@x.com', None, None, None, 55001, 'FS'],
    book=template('engagements'),
)
job = Engagement.query.filter_by(name='Excel İşi').one()
assert (job.ipower_code, job.leader.name, job.status) == ('55001', 'Excel Kişi', 'Active')
count = Person.query.count()
assert 'Satır 3:' in load_excel('people', ['Name', 'Title'], ['Yeni Biri', 'Manager'], ['Öteki', 'Yok'], status=400)
assert Person.query.count() == count and 'satır bulunamadı' in load_excel('people', book=template('people'))
assert 'Excel (.xlsx) veya CSV' in load_excel('people', ['Name'], ['A'], filename='a.xls')
assert 'sütunu tanınmadı' in load_excel('people', ['Name', 'Maaş'], ['A', 1])
print('PASS: people and engagements load from the Excel templates, with numbers as codes and lists to choose from.')
print('PASS: CSV upload adds and updates people and engagements; one bad row leaves everything unchanged.')

add = lambda name, mail: User(
    username=name,
    password=generate_password_hash('test-only'),
    display_name=name,
    email=mail,
    role='planner',
    workspace_id=1,
)
db.session.add_all(
    [
        add('ela', 'ELA@x.com'),
        add('cem', 'cem@x.com'),
        add('twin1', 'ela2@x.com'),
        add('twin2', 'ela2@x.com'),
        add('stranger', 'f@x.com'),
    ]
)
db.session.commit()
ids = {x.username: x.id for x in User.query}
ela, cem = Person.query.filter_by(guid='G-3').one().id, 2
page = doc('/admin/settings')
assert {(int(b['data-link']), int(b['data-person'])) for b in page.select('[data-link]')} == {
    (ids['ela'], ela),
    (ids['cem'], cem),
}
pairs = __import__('json').loads(page.select_one('#link-matches')['data-pairs'])
for bad, status in (
    ([], 409),
    ([[ids['twin1'], ela]], 409),
    ([[ids['ela'], cem]], 409),
    ([['x', None]], 409),
    ('x', 409),
):
    post('/api/users/link-matches', {'pairs': bad}, status)
assert not User.query.filter(User.person_id.isnot(None)).count()
assert post('/api/users/link-matches', {'pairs': pairs})['linked'] == 2 and not doc('/admin/settings').select(
    '#link-matches, [data-link]'
)
route = lambda name: f"/api/user/{ids[name]}/person"
for bad in ({'person_id': cem}, {'person_id': 9}, {'person_id': 'x'}, {'person_id': True}, {}):
    post(route('twin1'), bad, 400)
post(route('cem'), {'person_id': None})
post(route('twin1'), {'person_id': cem})
db.session.expire_all()
assert db.session.get(User, ids['twin1']).person_id == cem
fresh()
linked = client('ela')
fresh()
page = BeautifulSoup(linked.get('/merge').data, 'html.parser')
assert page.select_one('a.sidebar-user-name')['href'] == f'/search/person/{ela}'
fresh()
assert linked.post(route('ela'), json={'person_id': cem}).status_code == 403
fresh()
assert linked.post('/api/users/link-matches', json={'pairs': []}).status_code == 403
fresh()
assert '@ela' not in linked.get(f'/search/person/{ela}').text and '@ela' in doc(f'/search/person/{ela}').text
fresh()
assert c.delete(f'/api/person/{ela}').status_code == 200
db.session.expire_all()
assert db.session.get(User, ids['ela']).person_id is None
print(
    'PASS: an admin links accounts to people; matches are only suggested, one person has one account, and deleting a person frees it.'
)

fresh()
assert c.delete('/api/person/1').status_code == 200
db.session.expire_all()
assert Engagement.query.filter_by(name='Brand New').one().leader_id is None
fresh()
assert c.delete('/api/engagement/1').status_code == 200 and not EngagementUnit.query.filter_by(engagement_id=1).count()
print('PASS: deleting a person or an engagement leaves no dangling links.')
