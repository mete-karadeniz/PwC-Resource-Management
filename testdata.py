"""Made-up people, engagements and bookings to try a workspace with many records (commands.py).

Every made-up record carries a code that starts with MARK, so that exactly these can be removed again."""

import random
from datetime import date, timedelta

from sqlalchemy import insert, select

from database import db
from hub import forget_hub_links
from models import (
    ENGAGEMENT_ROLES,
    AppSettings,
    Booking,
    DailyAllocation,
    Engagement,
    EngagementUnit,
    Person,
    PersonDepartment,
    Title,
    Unit,
    User,
)

MARK = 'TEST-'
FIRST = (
    'Ada Ahmet Ali Alp Aslı Ayça Ayşe Barış Berk Beste Bora Burak Can Cem Ceren Defne Deniz Derya Ece Efe Elif Emre Eren '
    'Esra Ezgi Fatma Furkan Gizem Gül Hakan Hande Hasan Irmak İpek Kaan Kerem Leyla Mehmet Melis Mert Mina Murat Naz '
    'Nil Okan Onur Ozan Pelin Pınar Selin Sena Serkan Sinem Tolga Tuna Umut Yasemin Yiğit Zehra Zeynep'
).split()
LAST = (
    'Acar Akın Aksoy Aktaş Arslan Aslan Avcı Aydın Bulut Çelik Çetin Demir Doğan Duman Erdem Güler Güneş Işık Kaplan '
    'Kara Kaya Keskin Kılıç Koç Korkmaz Kurt Öz Özdemir Özkan Polat Şahin Şen Şimşek Tekin Toprak Tunç Turan Uçar Ünal '
    'Uysal Yalçın Yavuz Yıldırım Yıldız Yılmaz Yüksel'
).split()
PLACES = (
    'Akdeniz Anadolu Ardıç Boğaziçi Çınar Doruk Ege Erciyes Fırat Güney Kaçkar Karadeniz Kuzey Lale Marmara Meriç Nehir '
    'Pınar Sakarya Toros Uludağ Vadi Yakamoz Zirve'
).split()
TRADES = (
    'Bankası,Enerji,Gıda,Holding,İnşaat,Lojistik,Madencilik,Perakende,Sağlık,Sigorta,Teknoloji,Tekstil,Turizm,Yapı'
).split(',')
WORK = 'Denetim,Vergi İncelemesi,Dönüşüm,Raporlama,Uyum,Değerleme,Veri Platformu,İç Kontrol,Teşvik,Birleşme'.split(',')
CITIES = ('İstanbul', 'İstanbul', 'İstanbul', 'Ankara', 'İzmir', 'Bursa', 'Adana', 'Antalya')


def marked(model, column, wid):
    return model.query.filter(model.workspace_id == wid, column.startswith(MARK))


def plan_weeks(wid):
    start, end = (AppSettings.get(wid, key, '') for key in ('week_start', 'week_end'))
    first = date.fromisoformat(start) if start else date.today()
    first -= timedelta(days=first.weekday())
    last = date.fromisoformat(end) if end else first + timedelta(weeks=52)
    return [first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1)]


def add_test_data(wid, people, engagements, seed=1):
    """Returns (people, engagements, bookings). ValueError says what is missing."""
    units = [u.short_name for u in Unit.query.filter_by(workspace_id=wid, is_active=True)]
    titles = [t.name for t in Title.query.filter_by(workspace_id=wid, is_active=True).order_by(Title.sort_order)]
    weeks = plan_weeks(wid)
    if not units or not titles:
        raise ValueError('Önce en az bir ünite ve bir unvan ekle.')
    if marked(Person, Person.guid, wid).first() or marked(Engagement, Engagement.ipower_code, wid).first():
        raise ValueError('Bu workspace’te zaten test verisi var. Önce onu kaldır.')
    pick = random.Random(seed)
    codes = [f'{MARK}{wid}-{i:04d}' for i in range(1, max(people, engagements) + 1)]
    rank = [i + 1 for i in range(len(titles))]  # Few partners, many juniors.
    staff = []
    for code in codes[:people]:
        name = f'{pick.choice(FIRST)} {pick.choice(LAST)}'
        staff.append(
            dict(
                workspace_id=wid,
                name=name,
                title=pick.choices(titles, rank)[0],
                guid=code,
                email=f'{code.lower()}@test.example',
                city=pick.choice(CITIES),
                is_active=True,
            )
        )
    db.session.execute(insert(Person), staff)
    ids = [pid for (pid,) in marked(Person, Person.guid, wid).order_by(Person.guid).with_entities(Person.id)]
    unit_of = {pid: pick.choice(units) for pid in ids}
    db.session.execute(insert(PersonDepartment), [dict(person_id=p, department=u) for p, u in unit_of.items()])
    seniors = [pid for pid, row in zip(ids, staff) if row['title'] in titles[: max(1, len(titles) // 2)]] or ids
    jobs = []
    for code in codes[:engagements]:
        client = f'{pick.choice(PLACES)} {pick.choice(TRADES)}'
        jobs.append(
            dict(
                workspace_id=wid,
                name=f'{client} {pick.choice(WORK)}',
                client=client,
                category=pick.choice(units),
                ipower_code=code,
                status=pick.choices(('Active', 'Pipeline', 'Completed'), (8, 2, 1))[0],
                leader_id=pick.choice(seniors),
                manager_id=pick.choice(seniors),
            )
        )
    db.session.execute(insert(Engagement), jobs)
    eids = [
        eid
        for (eid,) in marked(Engagement, Engagement.ipower_code, wid)
        .order_by(Engagement.ipower_code)
        .with_entities(Engagement.id)
    ]
    db.session.execute(
        insert(EngagementUnit),
        [dict(engagement_id=e, unit=job['category'], position=0) for e, job in zip(eids, jobs)],
    )
    # Three jobs for everyone, dealt out so that every engagement gets its share.
    bookings, deck = {}, []
    for pid in ids:
        for _ in range(3):
            if not deck:
                deck = pick.sample(eids, len(eids))
            eid, start = deck.pop(), pick.randrange(len(weeks))
            hours, kind = pick.choice((8, 8, 16, 16, 24, 32, 40)), pick.choices(('final', 'ghost', 'stock'), (8, 2, 1))[0]
            for week in weeks[start : start + pick.randint(4, 14)]:
                bookings[pid, eid, week] = dict(
                    person_id=pid, engagement_id=eid, week_start=week, hours=hours, booking_type=kind, space_id=0
                )
    if bookings:
        db.session.execute(insert(Booking), list(bookings.values()))
        days = [
            dict(booking_id=bid, day=week + timedelta(days=i), hours=hours / 5)
            for bid, week, hours in db.session.query(Booking.id, Booking.week_start, Booking.hours).filter(
                Booking.person_id.in_(select(Person.id).where(Person.workspace_id == wid, Person.guid.startswith(MARK)))
            )
            if bid % 3  # The rest is not spread over the days yet.
            for i in range(5)
        ]
        db.session.execute(insert(DailyAllocation), days)
    db.session.commit()
    return len(ids), len(eids), len(bookings)


def remove_test_data(wid):
    """Returns how many made-up people and engagements were deleted, with everything that was booked for them."""
    people = marked(Person, Person.guid, wid).all()
    jobs = marked(Engagement, Engagement.ipower_code, wid).all()
    pids = select(Person.id).where(Person.workspace_id == wid, Person.guid.startswith(MARK))
    eids = select(Engagement.id).where(Engagement.workspace_id == wid, Engagement.ipower_code.startswith(MARK))
    gone = select(Booking.id).where(Booking.person_id.in_(pids) | Booking.engagement_id.in_(eids))
    gone = gone.execution_options(every_space=True)
    db.session.execute(DailyAllocation.__table__.delete().where(DailyAllocation.booking_id.in_(gone)))
    db.session.execute(
        Booking.__table__.delete().where(Booking.person_id.in_(pids) | Booking.engagement_id.in_(eids))
    )
    User.query.filter(User.person_id.in_(pids)).update({'person_id': None}, synchronize_session=False)
    for column in ENGAGEMENT_ROLES:
        Engagement.query.filter(getattr(Engagement, column).in_(pids)).update({column: None}, synchronize_session=False)
    for person in people:
        forget_hub_links(person=person)
        db.session.delete(person)
    for job in jobs:
        forget_hub_links(engagement=job)
        db.session.delete(job)
    db.session.commit()
    return len(people), len(jobs)
