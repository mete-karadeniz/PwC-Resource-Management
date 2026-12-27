"""Performans denemesi için sentetik veri ekler: 1000 kişi, 100 engagement, rastgele booking.

Proje kökünden:  .venv\\Scripts\\python.exe tools\\seed_load_data.py
Mevcut kayıtlara dokunmaz; yazmadan önce SQLite dosyasını instance/ içine yedekler.
Geri almak için uygulamayı durdurup yedeği resource_planner.db üzerine kopyala.
"""

import random
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, insert, text

from app import app
from access import weekly_limit
from database import db
from schema import get_weeks_static, init_planner_schema
from models import (
    AppSettings,
    Booking,
    DailyAllocation,
    Engagement,
    EngagementUnit,
    Person,
    PersonDepartment,
    Title,
    Unit,
    Workspace,
)

PEOPLE = 1000
ENGAGEMENTS = 100
EMAIL_DOMAIN = '@loadtest.example'
RNG = random.Random(20261224)  # Sabit tohum: her kurulumda aynı veri.
LIMITS = [45] * 4 + [40] * 8  # Uygulamanın varsayılan haftalık kapasitesi.

FIRST = '''Ahmet Mehmet Mustafa Ali Hüseyin Hasan İbrahim Murat Ömer Emre Burak Can Cem Kerem Onur Serkan
Tolga Uğur Volkan Yusuf Barış Çağrı Deniz Efe Furkan Gökhan Halil Kaan Levent Mert Ayşe Fatma Elif Zeynep
Merve Büşra Esra Selin Derya Ebru Gizem Hande İrem Kübra Melis Nazlı Özge Pınar Seda Şeyma Tuğçe Yasemin
Aslı Beren Ceren Defne Ece Gamze Işıl Nil'''.split()
LAST = '''Yılmaz Kaya Demir Çelik Şahin Yıldız Yıldırım Öztürk Aydın Özdemir Arslan Doğan Kılıç Aslan Çetin
Kara Koç Kurt Özkan Şimşek Polat Korkmaz Çakır Erdoğan Acar Güneş Aksoy Bulut Taş Turan Keskin Ünal Gül
Işık Avcı Bozkurt Güler Tekin Uçar Sarı'''.split()
CLIENTS_A = (
    'Anadolu Boğaziçi Ege Marmara Toros Kapadokya Karadeniz Akdeniz Trakya Yıldız Kuzey Güney Atlas Vadi Nova'.split()
)
CLIENTS_B = 'Bankası Sigorta Enerji Holding Lojistik Perakende Gıda Teknoloji Sağlık Otomotiv İnşaat Tekstil'.split()
WORK = {
    'FS': ['Bağımsız Denetim', 'IFRS 17 Uyum', 'Kredi Riski Modeli', 'İç Kontrol', 'Regülasyon Raporlama'],
    'TR': ['Vergi İncelemesi', 'Transfer Fiyatlandırması', 'KDV İadesi', 'Tam Tasdik', 'Teşvik Danışmanlığı'],
    'EoS': ['ERP Dönüşümü', 'Siber Güvenlik', 'Veri Platformu', 'Süreç Tasarımı', 'PMO Desteği'],
}
TITLE_WEIGHTS = {
    'Partner': 3,
    'Director': 5,
    'Senior Manager': 9,
    'Manager': 14,
    'Senior Consultant': 24,
    'Consultant': 25,
    'Analyst': 14,
    'Intern': 6,
}
UNIT_WEIGHTS = {'FS': 45, 'TR': 25, 'EoS': 30}
NOTES = ['Müşteri onayı bekleniyor', 'Sahada çalışma', 'Uzaktan', 'Kapanış dönemi', 'Yedek kaynak planlandı']


def backup_sqlite():
    if db.engine.dialect.name != 'sqlite' or not db.engine.url.database:
        return None
    source = Path(db.engine.url.database)
    target = source.with_name(f'{source.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}.db')
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return target


def next_id(model):
    return (db.session.query(func.max(model.id)).scalar() or 0) + 1


def split_days(week, hours):
    """Haftalık saati günlere böler; bir kısmında bilerek dağıtılmamış saat bırakır."""
    if RNG.random() < 0.25:
        hours = hours // 8 * 8 * RNG.choice([0.5, 1])
    days = [round(hours / 5, 2)] * 5
    days[0] = round(hours - sum(days[1:]), 2)
    return [(week + timedelta(days=i), h) for i, h in enumerate(days) if h > 0]


def build_people(ws, units, titles):
    first_id = next_id(Person)
    names = RNG.sample([f'{f} {l}' for f in FIRST for l in LAST], PEOPLE)
    picked_titles = RNG.choices(titles, [TITLE_WEIGHTS.get(t, 5) for t in titles], k=PEOPLE)
    people, departments = [], []
    for i, (name, title) in enumerate(zip(names, picked_titles)):
        pid = first_id + i
        home = RNG.choices(units, [UNIT_WEIGHTS.get(u, 10) for u in units])[0]
        member_of = {home}
        if len(units) > 1 and RNG.random() < 0.12:
            member_of.add(RNG.choice([u for u in units if u != home]))
        people.append(
            dict(
                id=pid,
                workspace_id=ws.id,
                name=name,
                title=title,
                is_active=True,
                email=f'kisi{i + 1:04d}{EMAIL_DOMAIN}',
            )
        )
        departments += [dict(person_id=pid, department=u) for u in sorted(member_of)]
    return people, departments


def build_engagements(ws, units, weeks):
    first_id = next_id(Engagement)
    clients = RNG.sample([f'{a} {b}' for a in CLIENTS_A for b in CLIENTS_B], ENGAGEMENTS)
    rows = []
    for i, client in enumerate(clients):
        unit = RNG.choices(units, [UNIT_WEIGHTS.get(u, 10) for u in units])[0]
        work = RNG.choice(WORK.get(unit, ['Danışmanlık']))
        rows.append(
            dict(
                id=first_id + i,
                workspace_id=ws.id,
                name=f'{client} {work}',
                client=client,
                category=unit,
                status='Pipeline' if RNG.random() < 0.15 else 'Active',
                start_date=weeks[0],
                end_date=weeks[-1] + timedelta(days=4),
            )
        )
    return rows


def build_bookings(people, departments, engagements, weeks):
    caps = [weekly_limit(w, LIMITS) for w in weeks]
    member_of = {}
    for row in departments:
        member_of.setdefault(row['person_id'], set()).add(row['department'])
    booking_id = next_id(Booking)
    bookings, daily = [], []

    def add_block(pid, eng, load, used, start, length):
        nonlocal booking_id
        hours = RNG.choice([8, 8, 16, 16, 20, 24, 24, 32, 40])
        kinds = ('ghost', 'final', 'stock'), ((75, 20, 5) if eng['status'] == 'Pipeline' else (8, 85, 7))
        kind = RNG.choices(*kinds)[0]
        note = RNG.choice(NOTES) if RNG.random() < 0.08 else None
        ceiling = 1.3 if RNG.random() < 0.12 else 1  # Bazı bloklar bilerek kapasiteyi aşar.
        distributed = RNG.random() < 0.5
        for i in range(max(start, 0), min(start + length, len(weeks))):
            value = min(hours, (caps[i] * ceiling - load[i]) // 4 * 4)
            if value < 4 or (eng['id'], i) in used:
                continue
            used.add((eng['id'], i))
            load[i] += value
            bookings.append(
                dict(
                    id=booking_id,
                    person_id=pid,
                    engagement_id=eng['id'],
                    week_start=weeks[i],
                    hours=float(value),
                    color='green',
                    note=note,
                    booking_type=kind,
                    block_start=False,
                )
            )
            if distributed:
                daily.extend(dict(booking_id=booking_id, day=d, hours=h) for d, h in split_days(weeks[i], value))
            booking_id += 1

    def start_week():
        # Yakın dönem daha dolu; eksi değer, plan aralığından önce başlamış iş demek.
        return int(RNG.triangular(-12, len(weeks) - 1, 0))

    state = {p['id']: ([0] * len(weeks), set()) for p in people}
    # Her engagement en az üç kişi alsın.
    for eng in engagements:
        team = [p['id'] for p in people if eng['category'] in member_of[p['id']]] or [p['id'] for p in people]
        for pid in RNG.sample(team, min(3, len(team))):
            add_block(pid, eng, *state[pid], max(start_week(), 0), RNG.randint(5, 16))
    for person in people:
        pid = person['id']
        if RNG.random() < 0.04:
            continue  # Küçük bir boşta grubu.
        own = [e for e in engagements if e['category'] in member_of[pid]] or engagements
        pool = engagements if RNG.random() < 0.08 else own
        for eng in RNG.sample(pool, min(RNG.randint(2, 4), len(pool))):
            for _ in range(RNG.randint(1, 3)):
                add_block(pid, eng, *state[pid], start_week(), RNG.randint(5, 16))
    return bookings, daily


def main():
    with app.app_context():
        init_planner_schema()
        if Person.query.filter(Person.email.like(f'%{EMAIL_DOMAIN}')).first():
            sys.exit('Deneme verisi zaten ekli; ikinci kez eklenmedi.')
        ws = Workspace.query.order_by(Workspace.id).first()
        if ws is None:
            sys.exit('Workspace yok. Önce `python app.py` ile uygulamayı bir kez başlat.')
        if any(AppSettings.get(ws.id, key) for key in ('week_start', 'week_end', 'weekly_month_limits')):
            print(
                'Uyarı: planlama aralığı/kapasite özelleştirilmiş; veri varsayılan 53 haftaya ve 45/40 saate göre üretiliyor.'
            )
        db.session.rollback()
        print('Yedek:', backup_sqlite())

        if db.engine.dialect.name == 'sqlite':
            db.session.execute(text('BEGIN IMMEDIATE'))
        ws = Workspace.query.order_by(Workspace.id).first()
        units = [
            u.short_name for u in Unit.query.filter_by(workspace_id=ws.id, is_active=True).order_by(Unit.sort_order)
        ]
        titles = [t.name for t in Title.query.filter_by(workspace_id=ws.id, is_active=True).order_by(Title.sort_order)]
        if not units or not titles:
            sys.exit('Aktif ünite veya unvan yok.')
        weeks = get_weeks_static(num_weeks=53)
        people, departments = build_people(ws, units, titles)
        engagements = build_engagements(ws, units, weeks)
        bookings, daily = build_bookings(people, departments, engagements, weeks)
        for model, rows in (
            (Person, people),
            (PersonDepartment, departments),
            (Engagement, engagements),
            (EngagementUnit, [dict(engagement_id=e['id'], unit=e['category'], position=0) for e in engagements]),
            (Booking, bookings),
            (DailyAllocation, daily),
        ):
            db.session.execute(insert(model), rows)
        db.session.commit()
        print(
            f'Eklendi: {len(people)} kişi, {len(engagements)} engagement, '
            f'{len(bookings)} booking, {len(daily)} günlük dağılım.'
        )


if __name__ == '__main__':
    main()
