"""Skills, suggestions, warnings, balancing, scenarios, drafts, supply and reports."""

import io, json
from datetime import date, timedelta
from bs4 import BeautifulSoup
from openpyxl import load_workbook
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
    DailyAllocation,
    AppSettings,
    StaffingDemand,
    BookingAudit,
)
from schema import init_planner_schema
from models import PersonSkill, Skill

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
now = date.today() - timedelta(days=date.today().weekday())
W = [now + timedelta(weeks=i) for i in range(12)]
iso = [w.isoformat() for w in W]
with app.app_context():
    init_planner_schema()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Unit(workspace_id=1, short_name='FS', long_name='F'),
            Unit(workspace_id=1, short_name='TR', long_name='V'),
            Title(workspace_id=1, name='Senior', sort_order=1),
            Title(workspace_id=1, name='Junior', sort_order=2),
            AppSettings(workspace_id=1, key='week_start', value=iso[0]),
            AppSettings(workspace_id=1, key='week_end', value=iso[-1]),
            AppSettings(workspace_id=1, key='weekly_month_limits', value=json.dumps([40] * 12)),
        ]
    )
    for pid, (name, title) in enumerate(
        (('Ada', 'Senior'), ('Bora', 'Senior'), ('Can', 'Senior'), ('Derya', 'Junior'), ('Ece', 'Junior')), 1
    ):
        p = Person(id=pid, workspace_id=1, name=name, title=title)
        p.set_departments(['FS'] if pid != 3 else ['TR'])
        db.session.add(p)
    for eid, name, client in (
        (1, 'Audit 27', 'Bank'),
        (2, 'Audit 26', 'Bank'),
        (3, 'Tax', 'Shop'),
        (4, 'Risk', 'Port'),
        (5, 'Model', 'Port'),
        (6, 'Data', 'Yol'),
    ):
        db.session.add(
            Engagement(id=eid, workspace_id=1, name=name, client=client, category='TR' if eid == 3 else 'FS')
        )
    for uid, (name, role) in enumerate(
        (('boss', 'admin'), ('res', 'resourcer'), ('plan', 'planner'), ('ada', 'user')), 1
    ):
        db.session.add(
            User(
                id=uid,
                username=name,
                password=generate_password_hash('test-only'),
                display_name=name.title(),
                role=role,
                person_id={2: 2, 4: 1}.get(uid),
                workspace_id=1,
            )
        )
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


boss, res, plan, user = map(client, ('boss', 'res', 'plan', 'ada'))


def post(c, path, data, status=200):
    r = c.post(path, json=data)
    assert r.status_code == status, (path, r.status_code, r.text[:300])
    return r.json


def page(c, path, status=200):
    r = c.get(path)
    assert r.status_code == status, (path, r.status_code)
    return BeautifulSoup(r.data, 'html.parser')


def book(pid, eid, i, hours, **kw):
    return post(boss, '/api/booking', dict(person_id=pid, engagement_id=eid, week_start=iso[i], hours=hours, **kw))


def bookings(space=0, **kw):
    with app.app_context():
        return {
            (b.person_id, b.engagement_id, iso.index(b.week_start.isoformat())): b.hours
            for b in Booking.query.execution_options(every_space=True).filter_by(space_id=space, **kw)
            if b.hours
        }


# ---- skills
for name in ('IFRS 16', 'Almanca'):
    post(boss, '/api/skill', dict(name=name))
for bad in ('ifrs 16', ' ', 'a|b', 'x' * 61):
    post(boss, '/api/skill', dict(name=bad), 400)
post(res, '/api/skill', dict(name='X'), 403)
post(boss, '/api/skill/2', dict(name='Almanca C1'))
post(boss, '/api/order/skills', dict(ids=[2, 1]))
person = lambda pid, **kw: dict(
    dict(
        name='Ada Bora Can Derya Ece'.split()[pid - 1],
        title='Senior' if pid < 4 else 'Junior',
        units=['TR'] if pid == 3 else ['FS'],
    ),
    **kw,
)
post(boss, '/api/profile/person/1', person(1, skills=['IFRS 16', 'Almanca C1']))
post(boss, '/api/profile/person/2', person(2, skills=['IFRS 16']))
post(boss, '/api/profile/person/2', person(2))
post(boss, '/api/profile/person/2', person(2, skills=['Yok']), 400)
assert [b.text for b in page(boss, '/search/person/1').select('.badge-skill')] == ['Almanca C1', 'IFRS 16'] and len(
    page(boss, '/search/person/1').select('[data-skills] [checked]')
) == 2
names = lambda doc: [a.text for a in doc.select('.staff-table .person-link')]
find = f'/search?tab=find&start={iso[2]}&weeks=2&hours=20'
assert (
    set(names(page(res, find + '&skill=1'))) == {'Ada', 'Bora'}
    and names(page(res, find + '&skill=1&skill=2')) == ['Ada']
    and len(names(page(res, find))) == 5
)
token = page(boss, '/manage/people').select_one('[name=csrf_token]')['value']
upload = lambda text: boss.post(
    '/admin/bulk-import/people', data=dict(csrf_token=token, file=(io.BytesIO(text.encode()), 'k.csv'))
)
filled = load_workbook(io.BytesIO(boss.get('/admin/bulk-import/people/template').data))
assert (
    filled['Kişiler']['I1'].value == 'Skills'
    and filled['Yetkinlikler']['A2'].value
    and upload('Name;Title;Skills\nDerya;Junior;ifrs 16 | almanca c1\n').status_code in (302, 303)
)
with app.app_context():
    assert PersonSkill.query.filter_by(person_id=4).count() == 2
post(boss, '/api/features', dict(on=['warnings', 'drafts', 'task_report']))
assert not page(boss, '/search/person/1').select('.badge-skill') and len(names(page(res, find + '&skill=1'))) == 5
post(boss, '/api/features', dict(on=['x']), 400)
post(res, '/api/features', dict(on=[]), 403)
post(boss, '/api/features', dict(on=['skills', 'warnings', 'drafts', 'task_report']))
assert boss.delete('/api/skill/2').status_code == 200
with app.app_context():
    assert Skill.query.count() == 1 and PersonSkill.query.count() == 3
print('PASS: skills are listed, given, imported and searched, and the feature can be switched off without losing them.')

# ---- suggestions: who knows the work comes first, but only among those who fit equally well
for i in (0, 1):
    book(2, 2, i, 10)
book(3, 1, 0, 8)
book(4, 4, 2, 30)
book(1, 4, 2, 30)
doc = page(boss, find + '&engagement=1')
assert names(doc) == ['Can', 'Bora', 'Ece', 'Ada', 'Derya'], (
    names(doc),
    [td.get_text('|') for td in doc.select('.staff-why')],
)
why = [[s.text for s in td.select('span')] for td in doc.select('.staff-why')]
assert (
    why[0] == ['Bu işte 1 haftası var', 'Dönemde başka işi yok']
    and why[1] == ['Bank için 2 haftası var', 'Aynı ünite', 'Dönemde başka işi yok']
    and 'Dönemde 1 işi daha var' in why[3]
), why
assert len(doc.select('.staff-pick')) == 3 and not page(res, find).select('.staff-why')
print('PASS: suggestions put people who know the job or the client first and say why.')


# ---- warnings
def reset():
    with app.app_context():
        for b in Booking.query:
            db.session.delete(b)
        db.session.commit()


reset()
for i in range(5):
    book(1, 2, i, 40)  # Ada: five full weeks, the second one overbooked.
book(1, 4, 1, 10)
book(2, 2, 0, 38)
book(4, 6, 0, 30)
for eid in (1, 3, 5, 6):
    book(3, eid, 2, 5)  # Can: four jobs in one week.


def warned(tab, query='', c=boss):
    return {
        tr.select_one('.person-link').text: [x.text for x in tr.select('td:nth-of-type(3) > *')]
        for tr in page(c, f'/warnings?tab={tab}{query}').select('.warn-table tbody tr')
    }


assert (
    warned('over') == {'Ada': ['1 haftada toplam 10 sa fazla', f'En yoğun: {W[1]:%d/%m/%Y} haftası']}
    and warned('long')['Ada'][0] == '5 hafta üst üste'
    and len(warned('long')) == 1
    and warned('split') == {'Can': ['Aynı hafta 4 iş', f'1 haftada · en çok {W[2]:%d/%m/%Y} haftasında']}
)
assert (
    set(warned('free')) == {'Bora', 'Can', 'Derya', 'Ece'}
    and set(warned('free', '&weeks=4')) == {'Bora', 'Can', 'Derya', 'Ece'}
    and set(warned('free', '&unit=TR')) == {'Can'}
    and set(warned('free', c=res)) == {'Bora', 'Derya', 'Ece'}
)
rules = dict(long=6, full=100, jobs=5, free=10)
post(boss, '/api/warning-rules', rules)
assert (
    not warned('long')
    and not warned('split')
    and set(warned('free')) == {'Can', 'Derya', 'Ece'} - ({'Derya'} if 30 / 320 >= 0.1 else set())
)
post(boss, '/api/warning-rules', dict(rules, long=1), 400)
post(boss, '/api/warning-rules', dict(long=3), 400)
post(res, '/api/warning-rules', rules, 403)
post(boss, '/api/warning-rules', dict(long=3, full=100, jobs=4, free=50))
post(boss, '/api/features', dict(on=['skills', 'drafts', 'task_report']))
assert [a.contents[0].strip() for a in page(boss, '/warnings').select('.page-tabs a')] == ['Sürekli yoğun', 'Bölünme']
post(boss, '/api/features', dict(on=['skills', 'warnings', 'drafts', 'task_report']))
assert (
    plan.get('/warnings').status_code == user.get('/warnings').status_code == 302
    and 'Uyarılar' not in user.get('/merge').text
    and 'Uyarılar' in res.get('/merge').text
)
print(
    'PASS: warnings find overload, spare people, long stretches and split weeks, within the units of the account and the chosen limits.'
)

# ---- balancing
offer = boss.get('/api/advice/balance/1').json
best = offer['options'][0]
assert (
    offer['excess'] == 10
    and best['solves']
    and best['target'] == 'Bora'
    and best['engagement'] == 'Audit 26'
    and best['reasons'][0] == 'Bu işte 1 haftası var'
    and {o['target'] for o in offer['options']} == {'Bora', 'Can'}
), offer
post(
    boss,
    '/api/booking/grid-days',
    dict(
        rows=[
            dict(
                person_id=1, engagement_id=2, week_start=iso[1], daily=[8] * 5, original=dict(weekly=40, daily=[0] * 5)
            )
        ]
    ),
)
send = dict(
    person_id=1,
    target_id=best['target_id'],
    engagement_id=best['engagement_id'],
    moves=[dict(week=m['week'], hours=m['hours']) for m in best['moves']],
)
before = bookings()
done = post(boss, '/api/advice/balance', send)
after = bookings()
assert after[(1, 2, 1)] == 30 and after[(2, 2, 1)] == 10 and '10 saat Ada → Bora' in done['text'] and not warned('over')
with app.app_context():
    b = Booking.query.filter_by(person_id=1, engagement_id=2, week_start=W[1]).one()
    assert [a.hours for a in sorted(b.daily_allocations, key=lambda a: a.day)] == [
        8,
        8,
        8,
        6,
    ] and BookingAudit.query.order_by(BookingAudit.id.desc()).first().action == 'Yük dengeleme'
post(boss, '/api/booking/undo', dict(token=done['undo_token']))
assert bookings() == before
book(2, 5, 1, 35)
assert (
    post(boss, '/api/advice/balance', send, 409)['stale']
    and boss.get('/api/advice/balance/1').json['options'][0]['target'] == 'Can'
)
post(boss, '/api/advice/balance', dict(send, target_id=1), 400)
post(boss, '/api/advice/balance', dict(send, moves=[]), 400)
post(user, '/api/advice/balance', send, 403)
whole = post(
    boss, '/api/advice/balance', dict(person_id=1, target_id=3, engagement_id=4, moves=[dict(week=iso[1], hours=10)])
)
assert (
    (1, 4, 1) not in bookings()
    and bookings()[(3, 4, 1)] == 10
    and boss.get('/api/advice/balance/1').json == dict(success=True, excess=0, options=[])
)
print('PASS: balancing offers people with room, the team first, moves hours with their days and can be undone.')

# ---- scenarios: the pages of the plan on a copy, and only what was changed goes back
from models import DemandAssignment, Scenario, ScenarioDemand

reset()
book(1, 2, 1, 20)
book(2, 3, 1, 30)
book(3, 1, 2, 10)
post(
    boss,
    '/api/booking/grid-days',
    dict(
        rows=[
            dict(
                person_id=1,
                engagement_id=2,
                week_start=iso[2],
                daily=[4, 4, 0, 0, 0],
                original=dict(weekly=0, daily=[0] * 5),
            )
        ]
    ),
)
made = post(boss, '/api/scenarios', dict(name='Mart denemesi'))
sid = made['id']
S = f'/s/{sid}'
real = bookings()
assert made['url'] == S + '/availability' and bookings(-sid) == real
days = lambda space: sorted(
    (a.day.isoformat(), a.hours)
    for b in Booking.query.execution_options(every_space=True).filter_by(space_id=space, person_id=1)
    for a in b.daily_allocations
)
with app.app_context():
    assert days(-sid) == days(0) != []
for path in (
    'merge',
    'availability',
    'unit/FS',
    'dashboard',
    'search/person/1',
    'search/engagement/2',
    'history',
    'warnings',
    'search?tab=find',
    'merge?scale=day',
    'availability?scale=month',
):
    doc = page(boss, f'{S}/{path}')
    assert (
        doc.select_one('.scenario-bar')
        and 'Mart denemesi' in doc.text
        and not doc.select('a[href*="/admin/settings"], #profile-edit')
    ), path
for path in ('admin/settings', 'manage/people', 'requests', 'demands', 'scenarios', 'hub/', 'login'):
    assert boss.get(f'{S}/{path}').status_code == 404, path
for path, data in (
    ('profile/person/1', person(1)),
    ('demand', {}),
    ('weekly-limits', {}),
    ('scenarios', dict(name='x')),
):
    post(boss, f'{S}/api/{path}', data, 404)
assert (
    res.get(S + '/merge').status_code == user.get(S + '/merge').status_code == plan.get(S + '/merge').status_code == 404
    and app.test_client().get(S + '/merge').headers['Location'] == '/login'
    and user.get('/scenarios').status_code == 302
)
inside = lambda pid, eid, i, h, **kw: post(
    boss, S + '/api/booking', dict(person_id=pid, engagement_id=eid, week_start=iso[i], hours=h, **kw)
)
inside(1, 2, 1, 35)
inside(2, 3, 1, 0)
inside(4, 1, 3, 12, booking_type='ghost')
inside(3, 1, 2, 11)
inside(3, 1, 2, 10)
undo = inside(5, 1, 3, 9)['undo_token']
post(boss, '/api/booking/undo', dict(token=undo), 409)
post(boss, S + '/api/booking/undo', dict(token=undo))
assert bookings() == real
rows = lambda sid=sid, c=boss: {
    tr.select_one('[name=row]')['value']: [td.get_text(' ', strip=True) for td in tr.select('td')[4:]]
    + ['checked' in tr.select_one('[name=row]').attrs]
    for tr in page(c, f'/scenarios/{sid}').select('.scenario-diff tbody tr')
}
key = lambda pid, eid, i: f'{pid}|{eid}|{iso[i]}'
assert rows() == {
    key(1, 2, 1): ['20 sa', '35 sa', '20 sa', True],
    key(2, 3, 1): ['30 sa', 'Boş', '30 sa', True],
    key(4, 1, 3): ['Boş', '12 sa Ghost', 'Boş', True],
}, rows()
book(1, 2, 1, 25)
assert (
    rows()[key(1, 2, 1)] == ['20 sa', '35 sa', '25 sa', False] and '1 hücre' in page(boss, f'/scenarios/{sid}').text
)  # The plan moved on: a conflict.
send = lambda chosen, status=200, c=boss, sid=sid: post(c, f'/api/scenario/{sid}/apply', dict(rows=chosen), status)
assert send({key(1, 2, 1): '20 sa'}, 409)['stale'] and send({'9|9|x': 'Boş'}, 409)
send({}, 400)
send([], 400)
send({key(2, 3, 1): '30 sa'}, 404, res)
send({key(2, 3, 1): '30 sa'}, 403, user)
done = send({key(2, 3, 1): '30 sa', key(4, 1, 3): 'Boş'})
assert (
    done['done'] == 2
    and bookings() == {k: v for k, v in {**real, (1, 2, 1): 25, (4, 1, 3): 12}.items() if k != (2, 3, 1)}
    and set(rows()) == {key(1, 2, 1)}
)
with app.app_context():
    assert (
        Booking.query.filter_by(person_id=4, engagement_id=1, space_id=0).one().booking_type == 'ghost'
        and BookingAudit.query.filter_by(space_id=0).order_by(BookingAudit.id.desc()).first().action
        == 'Senaryo uygulama'
        and db.session.get(Scenario, sid).applied_at
    )
post(boss, '/api/booking/undo', dict(token=done['undo_token']))
assert len(rows()) == 3
send({key(1, 2, 1): '25 sa'})
assert bookings()[(1, 2, 1)] == 35
mine = post(res, '/api/scenarios', dict(name='Benimki'))['id']
assert (
    res.get(f'/s/{mine}/merge').status_code == 200
    and boss.get(f'/s/{mine}/merge').status_code == 200
    and 'Tax' not in res.get(f'/s/{mine}/merge').text
    and len(page(res, '/scenarios').select('.scenario-card')) == 1
    and len(page(boss, '/scenarios').select('.scenario-card')) == 2
)
post(res, '/api/scenarios', dict(name=' '), 400)
post(user, '/api/scenarios', dict(name='x'), 403)
assert (
    res.delete(f'/api/scenario/{sid}').status_code == 404
    and boss.delete(f'/api/scenario/{sid}').status_code == 200
    and boss.get(S + '/merge').status_code == 404
)
with app.app_context():
    assert (
        not bookings(-sid)
        and Booking.query.count()
        and not BookingAudit.query.execution_options(every_space=True).filter_by(space_id=-sid).count()
        and DailyAllocation.query.count() == len(days(0)) + len(days(-mine))
    )
print(
    'PASS: a scenario opens the pages of the plan on its own copy; only chosen changes go back, conflicts are shown, and deleting leaves nothing.'
)

# ---- drafts: waiting requests are given out in a scenario, the hardest first
reset()
book(1, 2, 4, 30)
book(4, 6, 4, 25)


def ask(eid, title, count, i, weeks, h):
    return post(
        boss,
        '/api/demand',
        dict(
            kind='new',
            engagement_id=eid,
            title=title,
            people_count=count,
            start=iso[i],
            weeks=weeks,
            hours=h,
            booking_type='final',
        ),
    )


ask(1, 'Senior', 2, 4, 2, 20)
ask(3, 'Junior', 2, 4, 1, 20)
ask(6, 'Senior', 1, 4, 2, 35)
assert '3 talep' in page(boss, '/scenarios').select_one('#scenario-draft').text
before = bookings()
draft = post(boss, '/api/scenarios', dict(name='Taslak', draft=True))
did = draft['id']
assert draft['url'] == f'/scenarios/{did}' and bookings() == before
with app.app_context():
    given = {
        (r.demand.engagement_id, r.person.name if r.person else None): (r.missing, r.text)
        for r in ScenarioDemand.query.filter_by(scenario_id=did)
    }
copy = bookings(-did)
assert (
    {k[0] for k in given} == {1, 3, 6}
    and given[(3, None)][0] == 1
    and (3, 'Ece') in given
    and 'en iyisi 0/1 hafta' in given[(3, None)][1]
), given
assert (
    all(sum(h for (p, _, w), h in copy.items() if (p, w) == who) <= 40 for who in {(p, w) for p, _, w in copy})
    and given[(6, None)] == (1, 'Her haftaya sığan kimse yok; en iyisi 1/2 hafta')
    and {(1, 'Bora'), (1, 'Can')} <= set(given)
)
sheet = page(boss, f'/scenarios/{did}')
assert 'kişi bulunamadı' in sheet.text
chosen = {b['value']: b['data-now'] for b in sheet.select('[name=row]')}
send(chosen, sid=did)
assert bookings() == copy
with app.app_context():
    assert {(a.person_id) for a in DemandAssignment.query} == {p for p, e, _ in set(copy) - set(before)}
assert boss.delete('/api/person/5').status_code == 200 and page(boss, f'/scenarios/{did}')
post(boss, '/api/features', dict(on=['skills']))
post(boss, '/api/scenarios', dict(name='y', draft=True), 404)
assert not page(boss, '/scenarios').select('#scenario-draft')
post(boss, '/api/features', dict(on=['skills', 'warnings', 'drafts', 'task_report']))
print('PASS: a draft fills requests with people who fit, says what stays open and reaches the plan only when applied.')

# ---- supply and demand: free hours less open requests and hours above the capacity
reset()
with app.app_context():
    for d in StaffingDemand.query:
        db.session.delete(d)
    db.session.commit()
month = lambda i: (W[i].year, W[i].month)
first = month(4)
inside_ = [i for i in range(12) if month(i) == first]
book(1, 2, inside_[0], 50)
book(2, 2, inside_[0], 30)
ask(1, 'Senior', 2, inside_[0], 1, 25)
ask(1, '', 1, inside_[0], 1, 7)


def grid(path='/supply?months=12', c=boss):
    doc = page(c, path)
    heads = [th.text for th in doc.select('.month-cell')]
    return (
        heads,
        {
            tr.select_one('td').text: [td['title'] for td in tr.select('.gantt-cell')]
            for tr in doc.select('.supply-grid tbody tr')
        },
        doc,
    )


heads, cells, doc = grid()
at = heads.index(
    {
        1: 'Ocak',
        2: 'Şubat',
        3: 'Mart',
        4: 'Nisan',
        5: 'Mayıs',
        6: 'Haziran',
        7: 'Temmuz',
        8: 'Ağustos',
        9: 'Eylül',
        10: 'Ekim',
        11: 'Kasım',
        12: 'Aralık',
    }[first[1]]
    + f' {first[0]}'
)
n = len(inside_)
cap = 3 * 40 * n
assert f'planlanan 80, boş {cap - 70}, kapasite üstü 10, bekleyen talep 50 sa' in cells['Senior'][at].replace(
    '.', ''
), cells['Senior'][at]
assert (
    doc.select('.supply-grid tbody tr')[0].select('.gantt-cell')[at].text == str(cap - 130)
    and 'bekleyen talep: 7 sa' in cells['Unvan farketmez'][at]
    and doc.select('.supply-grid tbody tr')[-1].select('.gantt-cell')[at].text == '7 talep'
    and 'Unvan farketmez' not in doc.select_one('.supply-top').text
)
assert (
    'kapasite ' + f'{40 * n:,}'.replace(',', '.') in grid('/supply?months=12&unit=TR')[1]['Senior'][at]
    and 'Junior' in grid(c=res)[1]
    and user.get('/supply').status_code == 302
    and len(grid('/supply?months=3')[0]) == 3
    and 'yer' in page(boss, '/supply?months=x').text
)
post(boss, '/api/scenarios', dict(name='arz'))
sid = max(int(a['data-scenario']) for a in page(boss, '/scenarios').select('[data-scenario]'))
assert page(boss, f'/s/{sid}/supply').select_one('.scenario-bar')
print('PASS: supply and demand counts free hours, open requests and overload per title and month.')

# ---- the budget report of a Hub group
from models import HubEngagement, HubGroup, HubHours, HubMember, HubStatus, HubTask

with app.app_context():
    db.session.add_all(
        [
            HubGroup(id=1, workspace_id=1, name='Spirit', fields='actual,reviewer'),
            HubGroup(id=2, workspace_id=1, name='Planlı', kind='plan', fields=''),
            HubStatus(id=1, group_id=1, name='Bitti', color='#2e7d4f', outcome='done'),
            HubStatus(id=2, group_id=1, name='İptal', color='#a32020', outcome='cancelled'),
            HubEngagement(group_id=1, engagement_id=1),
            HubEngagement(group_id=1, engagement_id=3),
            HubMember(group_id=1, person_id=1, roles='preparer'),
            HubMember(group_id=1, person_id=2, is_manager=True, roles='reviewer'),
        ]
    )
    for eid, name, status, budget, planned, actual in (
        (1, 'Kasa', 1, 10, 10, 14),
        (3, 'kasa', 1, 10, 8, 12),
        (1, 'Stok', None, 20, 25, 4),
        (3, 'Rapor', 1, 5, 5, 5),
        (3, 'Boş iş', 2, 1, 9, 9),
    ):
        t = HubTask(group_id=1, engagement_id=eid, name=name, status_id=status, preparer_id=1, budget=budget)
        t.hours = [HubHours(role='preparer', day=W[0], budget=planned, actual=actual)]
        db.session.add(t)
    db.session.commit()
doc = page(res, '/hub/group/1/report')
tables = [
    [[td.get_text(' ', strip=True) for td in tr.select('td')] for tr in t.select('tbody tr')]
    for t in doc.select('.staff-table')
]
assert (
    [(r[0], r[-1]) for r in tables[0]]
    == [
        ('Stok Audit 27', '+5 sa dağıtılan saatle'),
        ('Kasa Audit 27', '+4 sa actual ile'),
        ('kasa Tax', '+2 sa actual ile'),
    ]
    and tables[1] == [['Kasa', '2', '2', '10', '13', '%130']]
    and ['Tax', '2', '15', '13', '17', '-2', '%113'] in tables[2]
    and tables[3] == [['Ada', '4', '48', '35', '%73']]
), tables
assert (
    user.get('/hub/group/1/report').status_code == 302
    and 'Budget / Actual' not in user.get('/hub/group/1').text
    and 'Budget / Actual' in res.get('/hub/group/1').text
    and boss.get('/hub/group/2/report').status_code == 302
)
post(boss, '/api/features', dict(on=[]))
assert res.get('/hub/group/1/report').status_code == 404 and 'Budget / Actual' not in res.get('/hub/group/1').text
print('PASS: the budget report shows what goes over, what always does, and is for managers.')
