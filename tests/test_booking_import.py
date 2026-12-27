"""Bookings from Excel: the template, reading, checking, and writing to the plan or a scenario."""

import io
from datetime import date, datetime

from bs4 import BeautifulSoup
from openpyxl import Workbook, load_workbook
from werkzeug.security import generate_password_hash

from app import app
from database import db
from models import AppSettings, Booking, BookingAudit, DailyAllocation, Engagement, Person, Title, Unit, User, Workspace
from pages.booking_import import shares

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
with app.app_context():
    db.create_all()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Workspace(id=2, name='B', code='B'),
            Unit(id=1, workspace_id=1, short_name='FS', long_name='F'),
            Title(id=1, workspace_id=1, name='Senior'),
        ]
    )
    for i, name, mail, guid, active, ws in (
        (1, 'Ayşe Demir', 'ayse@x.test', 'G1', True, 1),
        (2, 'Bora Su', 'bora@x.test', 'G2', True, 1),
        (3, 'Bora Su', 'bora2@x.test', None, True, 1),
        (4, 'Eski Kişi', None, None, False, 1),
        (5, '=1+1', None, None, True, 1),
        (9, 'Yabancı', 'y@x.test', 'G9', True, 2),
    ):
        db.session.add(
            Person(id=i, workspace_id=ws, name=name, title='Senior', email=mail, guid=guid, is_active=active)
        )
    for i, name, client, code in (
        (1, 'Banka Denetimi', 'ABC', 'P-1'),
        (2, 'Vergi', 'ABC', None),
        (3, 'Vergi', 'XYZ', None),
    ):
        db.session.add(Engagement(id=i, workspace_id=1, name=name, client=client, ipower_code=code, category='FS'))
    for role in ('admin', 'resourcer', 'user'):
        db.session.add(
            User(
                username=role,
                password=generate_password_hash('test-only'),
                display_name=role,
                role=role,
                workspace_id=1,
            )
        )
    db.session.commit()
    AppSettings.set(1, 'week_start', '2027-01-04')
    AppSettings.set(1, 'week_end', '2027-06-28')


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


admin, resourcer = client('admin'), client('resourcer')
HEAD = ['Person', 'Engagement', 'Client', 'Start', 'End', 'Weekly Hours', 'Total Hours', 'Type', 'Note']


def excel(*rows, head=HEAD):
    book = Workbook()
    book.active.append(head)
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def send(content, status=200, filename='plan.xlsx', c=admin, **form):
    r = c.post('/api/booking-import', data=dict(form, file=(io.BytesIO(content), filename)))
    assert r.status_code == status, (r.status_code, r.get_data(as_text=True)[:400])
    return r.json


def load(content, **form):
    return send(content, proof=send(content, **form)['proof'], **form)


def bookings(space=0):
    with app.app_context():
        rows = Booking.query.execution_options(every_space=True).filter_by(space_id=space)
        return {
            (b.person_id, b.engagement_id, b.week_start.isoformat()): (b.hours, b.booking_type, b.note) for b in rows
        }


def row(person='Ayşe Demir', job='Banka Denetimi', start=date(2027, 1, 4), end=date(2027, 1, 15), weekly=40, **more):
    return [person, job, more.get('client'), start, end, weekly, more.get('total'), more.get('type'), more.get('note')]


problems = lambda *rows: [e['text'] for e in send(excel(*rows), 400)['errors']]

# ---- the template
made = admin.get('/admin/booking-import/template')
book = load_workbook(io.BytesIO(made.data))
assert [c.value for c in book['Bookingler'][1]] == HEAD and len(book['Bookingler'].data_validations.dataValidation) == 3
listed = [r[0].value for r in book['Kişiler'].iter_rows(min_row=2)]
assert 'Ayşe Demir' in listed and 'Eski Kişi' not in listed and 'Yabancı' not in listed
assert next(c for c in book['Kişiler']['A'] if c.value == '=1+1').data_type == 's'
assert 'yüklenecek satır yok' in send(made.data, 400)['error']
assert resourcer.get('/admin/booking-import/template').status_code in (302, 403)
assert send(excel(row()), 403, c=resourcer)
assert BeautifulSoup(admin.get('/admin/settings').text, 'html.parser').select_one('#booking-import-form')
print('PASS: the template lists the active people and engagements and is for admins.')

# ---- how a period becomes weeks
part = lambda *a: {k.isoformat(): v[0] for k, v in shares(*a).items()}
assert part(date(2027, 1, 6), date(2027, 1, 19), 40, None) == {'2027-01-04': 24, '2027-01-11': 40, '2027-01-18': 16}
thirds = part(date(2027, 1, 4), date(2027, 1, 22), None, 100)
assert len(thirds) == 3 and round(sum(thirds.values()), 2) == 100
assert part(date(2027, 1, 9), date(2027, 1, 11), 40, None) == {'2027-01-11': 8}
print('PASS: weeks at the edges get their part, and total hours add up exactly.')

# ---- checking writes nothing; every way to name people, dates and hours
rows = [
    row(note='  İlk   faz '),
    row('BORA@x.test', 'p-1', '04.01.2027', '08/01/2027', '37,5', type='ghost'),
    row('G2', 'Vergi', datetime(2027, 1, 4), '2027-01-08', None, total=20, client='xyz', type='Stok'),
]
answer = send(excel(*rows))
assert (answer['weeks'], answer['new'], answer['hours'], answer['people'], answer['engagements']) == (4, 4, 137.5, 2, 2)
assert answer['over'] == 1 and answer['examples'][0]['hours'] == 57.5 and not bookings()
result = load(excel(*rows), target='plan')
assert bookings() == {
    (1, 1, '2027-01-04'): (40, 'final', 'İlk faz'),
    (1, 1, '2027-01-11'): (40, 'final', 'İlk faz'),
    (2, 1, '2027-01-04'): (37.5, 'ghost', None),
    (2, 3, '2027-01-04'): (20, 'stock', None),
}
with app.app_context():
    assert {a.action for a in BookingAudit.query} == {'Booking yükleme'}
assert admin.post('/api/booking/undo', json=dict(token=result['undo_token'])).status_code == 200 and not bookings()
text = 'Kişi;Engagement;Başlangıç;Bitiş;Saat;Tip\r\nAyşe Demir;Banka Denetimi;04.01.2027;15.01.2027;32,5;Final\r\n;;;;;\r\n'
load(text.encode('utf-8-sig'), filename='plan.csv', target='plan')
assert bookings()[1, 1, '2027-01-11'][0] == 32.5
print('PASS: Excel and CSV are read in the ways people write them, history and undo work.')

# ---- bookings that are there already
with app.app_context():
    b = Booking.query.filter_by(person_id=1, week_start=date(2027, 1, 4)).one()
    b.daily_allocations = [DailyAllocation(day=date(2027, 1, 4 + k), hours=6) for k in range(5)]
    db.session.commit()
again = excel(row(weekly=20, end=date(2027, 1, 22)))
kept = send(again)
assert (kept['new'], kept['kept'], kept['changed'], kept['weeks']) == (1, 2, 0, 1)
load(again, target='plan')
assert [v[0] for _, v in sorted(bookings().items())] == [32.5, 32.5, 20]
changed = send(again, existing='overwrite')
assert (changed['new'], changed['changed'], changed['same']) == (0, 2, 1)
load(again, target='plan', existing='overwrite')
assert {v[0] for v in bookings().values()} == {20} and send(again, existing='overwrite')['weeks'] == 0
with app.app_context():
    assert not DailyAllocation.query.count()
print('PASS: existing weeks stay unless the file may replace them, and days never exceed their week.')

# ---- a scenario leaves the plan alone
before, trial = bookings(), excel(row('Bora Su', 'Vergi', client='ABC'), row(weekly=30))
assert problems(row('Bora Su')) == ['“Bora Su” birden fazla kayda uyuyor.']
trial = excel(row('bora@x.test', 'Vergi', client='ABC'), row(weekly=30))
done = load(trial, target='scenario', existing='overwrite', name='Deneme')
number = int(done['url'].rsplit('/', 1)[1])
assert bookings() == before and bookings(-number) == before | {
    (1, 1, '2027-01-04'): (30, 'final', None),
    (1, 1, '2027-01-11'): (30, 'final', None),
    (2, 2, '2027-01-04'): (40, 'final', None),
    (2, 2, '2027-01-11'): (40, 'final', None),
}
page = BeautifulSoup(admin.get(done['url']).text, 'html.parser')
assert len(page.select('.scenario-diff tbody tr')) == 4 and 'Deneme' in page.text
print('PASS: a file can be tried in a scenario, which then shows exactly its changes.')

# ---- a plan that moved on, and files that are wrong
proof = send(trial, existing='overwrite')['proof']
assert (
    admin.post('/api/booking', json=dict(person_id=1, engagement_id=1, week_start='2027-01-04', hours=8)).status_code
    == 200
)
assert send(trial, 409, existing='overwrite', target='plan', proof=proof)['stale']
stable, bad = bookings(), row
assert 'şunu mu demek istedin: Ayşe Demir?' in problems(row('Ayşe Demr'))[0]
assert problems(row('Yabancı'), row('Eski Kişi'), row(job='Yok')) == [
    'Kişi bulunamadı: “Yabancı”',
    'Eski Kişi aktif değil.',
    'Engagement bulunamadı: “Yok”',
]
for wrong, words in (
    (row(start='31.02.2027'), 'Start tarihi okunamadı'),
    (row(end=None), 'End tarihi boş'),
    (row(end=date(2027, 1, 1)), 'önce olamaz'),
    (row(end=date(2047, 1, 1)), 'en fazla 3 yıl'),
    (row(weekly=0), '0’dan büyük'),
    (row(weekly='çok'), '0’dan büyük'),
    (row(weekly=True), '0’dan büyük'),
    (row(weekly=float('nan')), 'yalnızca birini'),
    (row(weekly=None), 'yalnızca birini'),
    (row(total=5), 'yalnızca birini'),
    (row(type='belki'), 'Final, Ghost veya Stok'),
    (row(note='x' * 201), '200 karakter'),
    (row(job='Vergi'), 'birden fazla kayda'),
    (row(start=date(2027, 1, 9), end=date(2027, 1, 10)), 'iş günü yok'),
    (row(None), 'Kişi boş'),
):
    assert words in problems(wrong)[0], (words, problems(wrong))
twice = send(excel(row(), row(start=date(2027, 1, 15), end=date(2027, 1, 20)), row('Yok Biri'), row('Yok Biri')), 400)
assert [(e['lines'], e['count']) for e in twice['errors']] == [([3], 1), ([4, 5], 2)] and '2. satırla' in twice[
    'errors'
][0]['text']
joined = excel(row(end=date(2027, 2, 3)), row(start=date(2027, 2, 4), end=date(2027, 2, 12), weekly=20))
assert send(joined, existing='overwrite')['hours'] == 4 * 40 + 24 + 8 + 20
early = send(excel(row('bora@x.test', start=date(2026, 12, 21), end=date(2027, 1, 8))))
assert (early['outside'], early['new']) == (2, 1)
for content, filename, words in (
    (b'', 'a.xlsx', 'Boş olmayan'),
    (b'PK\x03\x04bozuk', 'a.xlsx', 'açılamadı'),
    (excel(row()), 'a.xls', 'Excel (.xlsx) veya CSV'),
    ('Kişi;İş'.encode('cp1254'), 'a.csv', 'UTF-8'),
    (excel(['Ayşe Demir', 'x'], head=['Person', 'Engagement']), 'a.xlsx', 'Eksik sütun: Start, End'),
    (excel(row(), head=['Person', 'Person', *HEAD[2:]]), 'a.xlsx', 'iki kez'),
):
    assert words in send(content, 400, filename=filename)['error'], (filename, words)
assert bookings() == stable
extra = excel([*row('bora@x.test', end=date(2027, 1, 8)), 'serbest'], head=[*HEAD, 'Bizim sütun'])
assert send(extra)['new'] == 1
print('PASS: wrong rows are named with their line and nothing is written; other columns are ignored.')
