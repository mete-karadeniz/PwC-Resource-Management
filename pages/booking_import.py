"""Booking yükleme: reads bookings that a team keeps in Excel, shows what they would change, and writes them to the plan or
to a new scenario."""

import hashlib
import json
from datetime import date, datetime, timedelta
from difflib import get_close_matches

from flask import jsonify, request, url_for

from access import get_ws_weeks, turkish_sort_key, ws_id
from bookings import (
    BOOKING_TYPES,
    admin_required,
    booking_state,
    checked_hours,
    lock_booking_writes,
    remember_booking_change,
    scoped_bookings,
    state_key,
    totals_and_limits,
)
from core import app
from database import db
from models import Booking, Engagement, Person
from pages.shared import import_key
from pages.spreadsheets import FILE_LIMIT, ROW_LIMIT, file_rows, template
from scenarios import new_scenario
from space import inside_space

COLUMNS = {
    'person': ('Person', 'kişi', 'ad', 'name', 'mail', 'guid'),
    'engagement': ('Engagement', 'iş', 'engagement name', 'proje', 'ipower code'),
    'client': ('Client', 'müşteri', 'client name'),
    'start': ('Start', 'başlangıç', 'başlangıç tarihi', 'start date'),
    'end': ('End', 'bitiş', 'bitiş tarihi', 'end date'),
    'weekly': ('Weekly Hours', 'haftalık saat', 'saat', 'hours'),
    'total': ('Total Hours', 'toplam saat', 'toplam'),
    'type': ('Type', 'tip'),
    'note': ('Note', 'not'),
}
MAX_CELLS = 20000  # Weeks of all rows together.
MAX_YEARS = 3
SHEET = 'Bookingler'


# ============ TEMPLATE ============


@app.get('/admin/booking-import/template')
@admin_required
def booking_import_template():
    """An Excel file with the columns, and with the people and engagements of the plan to choose from."""
    by_name = lambda records: sorted(records, key=lambda r: turkish_sort_key(r.name))
    people = by_name(Person.query.filter_by(workspace_id=ws_id(), is_active=True))
    jobs = by_name(Engagement.query.filter_by(workspace_id=ws_id()))
    return template(
        'booking-sablonu',
        SHEET,
        list(zip([names[0] for names in COLUMNS.values()], (28, 38, 26, 13, 13, 14, 13, 10, 36))),
        [
            (
                'Kişiler',
                [('Person', 32), ('Mail', 34), ('Guid', 20), ('Title', 24)],
                [(p.name, p.email, p.guid, p.title) for p in people],
                ['Person'],
            ),
            (
                'Engagementlar',
                [('Engagement', 38), ('iPower Code', 20), ('Client', 32)],
                [(e.name, e.ipower_code, e.client) for e in jobs],
                ['Engagement'],
            ),
            ('Tipler', [('Type', 14)], [(label,) for label in BOOKING_TYPES.values()], ['Type']),
        ],
        [
            ('Person', 'Ad, mail veya Guid. Aynı adda iki kişi varsa mail ya da Guid yaz.'),
            ('Engagement', 'Engagement adı veya iPower Code. Aynı adda iki iş varsa Client sütununu da doldur.'),
            ('Start, End', 'İşin ilk ve son günü. Hafta ortasında başlayan veya biten hafta gün oranında yazılır.'),
            ('Weekly Hours', 'Haftalık saat. Bunun yerine Total Hours yazarsan saat, iş günlerine eşit dağıtılır.'),
            ('Type', 'Final, Ghost veya Stok. Boşsa Final.'),
            ('Note', 'İsteğe bağlı, en fazla 200 karakter.'),
            ('Örnek', 'Ayşe Demir · Banka Denetimi · 04.01.2027 · 26.02.2027 · 32 · Final'),
        ],
        {'Start': 'dd.mm.yyyy', 'End': 'dd.mm.yyyy'},
    )


# ============ READING THE FILE ============


def plain(value):
    return import_key(str(value or '')).replace(' ', '').replace('_', '')


def read_records(content, name):
    known = {plain(label): key for key, labels in COLUMNS.items() for label in labels}
    empty = lambda value: value is None or (isinstance(value, str) and not value.strip())
    keys, records = None, []
    for number, row in file_rows(content, name, SHEET):
        if all(empty(value) for value in row):
            continue
        if keys is None:
            keys = [None if empty(value) else known.get(plain(value), value) for value in row]
            named = [key for key in keys if key in COLUMNS]
            if len(set(named)) != len(named):
                raise ValueError('Aynı sütun iki kez yazılmış.')
            missing = [COLUMNS[key][0] for key in ('person', 'engagement', 'start', 'end') if key not in named]
            if missing or not {'weekly', 'total'} & set(named):
                raise ValueError(
                    'Eksik sütun: ' + ', '.join(missing or ['Weekly Hours']) + '. İlk satır sütun adları olmalı.'
                )
            continue
        if len(records) >= ROW_LIMIT:
            raise ValueError(f'Bir dosyada en fazla {ROW_LIMIT:,} satır yüklenebilir.'.replace(',', '.'))
        records.append((number, {key: None if empty(v) else v for key, v in zip(keys, row) if key in COLUMNS}))
    if not records:
        raise ValueError('Dosyada yüklenecek satır yok.')
    return records


def as_date(value, label):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for form in ('%Y-%m-%d', '%d.%m.%Y', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(str(value or '').strip(), form).date()
        except ValueError:
            pass
    raise ValueError(f'{label} tarihi {"boş" if value is None else "okunamadı"}. Örnek: 04.01.2027')


def as_hours(value, label, most):
    try:
        if isinstance(value, (bool, datetime, date)):
            raise ValueError
        hours = float(str(value).strip().replace(',', '.')) if isinstance(value, str) else float(value)
        if not 0 < hours <= most:
            raise ValueError
    except ValueError:
        raise ValueError(f'{label} 0’dan büyük, en fazla {most} bir sayı olmalı.') from None
    return hours


class Finder:
    """Finds people or engagements by code or name, and suggests a name when there is none."""

    def __init__(self, records, codes, what):
        self.what, self.codes, self.names, self.shown = what, {}, {}, {}
        for record in records:
            self.names.setdefault(import_key(record.name), []).append(record)
            self.shown.setdefault(import_key(record.name), record.name)
            for code in codes:
                if value := import_key(getattr(record, code) or ''):
                    self.codes.setdefault(value, []).append(record)

    def find(self, value, narrow=None):
        if value is None:
            raise ValueError(f'{self.what} boş.')
        text = ' '.join(str(value).split())
        key = import_key(text)
        found = self.codes.get(key) or self.names.get(key) or []
        if len(found) > 1 and narrow:
            found = [record for record in found if narrow(record)] or found
        if len(found) > 1:
            raise ValueError(f'“{text}” birden fazla kayda uyuyor.')
        if not found:
            near = get_close_matches(key, self.shown, 1, 0.8)
            raise ValueError(
                f'{self.what} bulunamadı: “{text}”'
                + (f' · şunu mu demek istedin: {self.shown[near[0]]}?' if near else '')
            )
        return found[0]


def shares(start, end, weekly, total):
    """{Monday: hours} of a row: a week that is only partly in the period gets its part. The sum of the weeks is exact."""
    days = [d for d in (start + timedelta(days=i) for i in range((end - start).days + 1)) if d.weekday() < 5]
    if not days:
        raise ValueError('Bu tarihler arasında iş günü yok.')
    each = total / len(days) if total is not None else weekly / 5
    weeks, passed, given = {}, 0, 0
    for day in days:
        weeks.setdefault(day - timedelta(days=day.weekday()), []).append(day)
    result = {}
    for monday, inside in weeks.items():
        passed += len(inside)
        upto = round(passed * each, 2)
        result[monday] = (round(upto - given, 2), set(inside))
        given = upto
    return result


def collect(records):
    """Reads every row. Returns ({(person, engagement, week): booking}, errors, weeks outside the plan)."""
    people = Finder(Person.query.filter_by(workspace_id=ws_id()), ('guid', 'email'), 'Kişi')
    jobs = Finder(Engagement.query.filter_by(workspace_id=ws_id()), ('ipower_code',), 'Engagement')
    kinds = {plain(label): key for key, label in BOOKING_TYPES.items()} | {plain(key): key for key in BOOKING_TYPES}
    plan, cells, errors, outside = set(get_ws_weeks()), {}, [], 0
    for number, row in records:
        try:
            person = people.find(row.get('person'))
            if not person.is_active:
                raise ValueError(f'{person.name} aktif değil.')
            client = import_key(str(row.get('client') or ''))
            job = jobs.find(row.get('engagement'), client and (lambda e: import_key(e.client or '') == client))
            start, end = as_date(row.get('start'), 'Start'), as_date(row.get('end'), 'End')
            if end < start:
                raise ValueError('End, Start’tan önce olamaz.')
            if (end - start).days > 366 * MAX_YEARS:
                raise ValueError(f'Bir satır en fazla {MAX_YEARS} yıl olabilir.')
            weekly, total = row.get('weekly'), row.get('total')
            if (weekly is None) == (total is None):
                raise ValueError('Weekly Hours veya Total Hours’tan yalnızca birini doldur.')
            weekly = as_hours(weekly, 'Weekly Hours', 168) if weekly is not None else None
            total = as_hours(total, 'Total Hours', 10000) if total is not None else None
            kind = kinds.get(plain(row.get('type') or 'final'))
            if kind is None:
                raise ValueError('Type yalnızca Final, Ghost veya Stok olabilir.')
            note = ' '.join(str(row.get('note') or '').split()) or None
            if note and len(note) > 200:
                raise ValueError('Not en fazla 200 karakter olabilir.')
            for monday, (hours, days) in shares(start, end, weekly, total).items():
                if monday not in plan:
                    outside += 1
                    continue
                key = (person.id, job.id, monday)
                cell = cells.setdefault(key, dict(hours=0, days=set(), kind=kind, note=note, line=number))
                if cell['days'] & days:
                    raise ValueError(f'{cell["line"]}. satırla aynı kişi, iş ve günlere denk geliyor.')
                if cell['kind'] != kind:
                    raise ValueError(f'{cell["line"]}. satırla aynı haftada farklı Type var.')
                cell['days'] |= days
                cell['hours'] = round(cell['hours'] + hours, 2)
                cell['note'] = cell['note'] or note
                checked_hours(cell['hours'])
            if len(cells) > MAX_CELLS:
                raise OverflowError
        except ValueError as exc:
            errors.append((number, str(exc)))
        except OverflowError:
            raise ValueError(f'Dosya {MAX_CELLS:,} haftadan fazlasını kapsıyor. Böl.'.replace(',', '.')) from None
    return cells, errors, outside


# ============ PREVIEW AND WRITING ============


def existing(cells):
    """The bookings that stand in the cells of the file now, without a question to the database for each."""
    people = list({key[0] for key in cells})
    found = {}
    for i in range(0, len(people), 500):
        rows = scoped_bookings().options(db.selectinload(Booking.daily_allocations))
        for b in rows.filter(Booking.person_id.in_(people[i : i + 500])):
            if (key := (b.person_id, b.engagement_id, b.week_start)) in cells:
                found[key] = b
    return found


def plan_changes(cells, overwrite):
    """[(key, cell, booking now)] to write, how many of them are new, and how many weeks stay as they are."""
    now, writes, counts = existing(cells), [], dict(new=0, changed=0, same=0, kept=0)
    for key, cell in sorted(cells.items()):
        b = now.get(key)
        if b is None or not b.hours:
            counts['new'] += 1
        elif (b.hours, b.booking_type, b.note or None) == (cell['hours'], cell['kind'], cell['note'] or b.note or None):
            counts['same'] += 1
            continue
        elif not overwrite:
            counts['kept'] += 1
            continue
        else:
            counts['changed'] += 1
        writes.append((key, cell, b))
    return writes, counts


def overbooked(writes):
    weeks = sorted({key[2] for key, _, _ in writes})
    if not weeks:
        return []
    totals, caps = totals_and_limits(weeks)
    added = {}
    for (pid, _, week), cell, b in writes:
        added[pid, week] = added.get((pid, week), 0) + cell['hours'] - (b.hours if b else 0)
    over = []
    for (pid, week), more in added.items():
        load, cap = round(totals.get((pid, week), 0) + more, 2), caps.week(pid, week)
        if more > 0 and load > cap + 0.005:
            over.append((load - cap, pid, week, load, cap))
    return sorted(over, key=lambda item: (-item[0], item[1], item[2]))


def digest(writes, counts):
    state = [
        (key[0], key[1], key[2].isoformat(), c['hours'], c['kind'], c['note'], booking_state(b)) for key, c, b in writes
    ]
    return hashlib.sha256(json.dumps([state, counts], sort_keys=True).encode()).hexdigest()


def write(writes):
    before = {}
    for (pid, eid, week), cell, b in writes:
        before[state_key(pid, eid, week)] = booking_state(b)
        if b is None:
            b = Booking(person_id=pid, engagement_id=eid, week_start=week)
            db.session.add(b)
        b.hours, b.booking_type, b.note = cell['hours'], cell['kind'], cell['note'] or b.note
        if round(sum(a.hours for a in b.daily_allocations), 2) > cell['hours']:
            b.daily_allocations.clear()  # Days may not hold more than their week.
    return remember_booking_change(before)


def refuse(message, status=400, **more):
    db.session.rollback()
    return jsonify(success=False, error=message, **more), status


@app.post('/api/booking-import')
@admin_required
def booking_import():
    """Without proof: what the file would do. With the proof of that answer: does it, in the plan or in a new scenario."""
    if request.content_length and request.content_length > FILE_LIMIT + 65536:
        return refuse('Dosya en fazla 4 MB olmalı.')
    upload, form = request.files.get('file'), request.form
    overwrite, proof = form.get('existing') == 'overwrite', form.get('proof')
    if not upload or not upload.filename:
        return refuse('Önce dosya seç.')
    try:
        records = read_records(upload.stream.read(FILE_LIMIT + 1), upload.filename)
        if proof:
            lock_booking_writes()
        cells, errors, outside = collect(records)
    except ValueError as exc:
        return refuse(str(exc))
    if errors:
        grouped = {}
        for number, text in errors:
            grouped.setdefault(text, []).append(number)
        shown = [dict(text=text, lines=lines[:12], count=len(lines)) for text, lines in list(grouped.items())[:60]]
        return refuse(
            f'{len(errors)} satırda sorun var. Dosyadan hiçbir şey yüklenmedi.',
            errors=shown,
            more=len(grouped) - len(shown),
        )
    writes, counts = plan_changes(cells, overwrite)
    mark = digest(writes, counts)
    if proof is None:
        over = overbooked(writes)
        names = dict(db.session.query(Person.id, Person.name).filter(Person.id.in_({item[1] for item in over[:10]})))
        return jsonify(
            success=True,
            proof=mark,
            rows=len(records),
            weeks=len(writes),
            hours=round(sum(cell['hours'] for _, cell, _ in writes), 2),
            people=len({key[0] for key, _, _ in writes}),
            engagements=len({key[1] for key, _, _ in writes}),
            outside=outside,
            over=len(over),
            over_people=len({item[1] for item in over}),
            examples=[
                dict(person=names[pid], week=week.isoformat(), hours=load, capacity=cap)
                for _, pid, week, load, cap in over[:10]
            ],
            **counts,
        )
    if proof != mark:
        return refuse('Plan bu arada değişmiş. Yeniden kontrol et.', 409, stale=True)
    if not writes:
        return refuse('Yazılacak yeni bir şey yok.')
    if form.get('target') != 'scenario':
        token = write(writes)
        db.session.commit()
        return jsonify(success=True, weeks=len(writes), undo_token=token, url=url_for('availability'))
    try:
        scenario = new_scenario(form.get('name') or f'Booking yükleme {date.today():%d/%m/%Y}')
    except ValueError as exc:
        return refuse(str(exc))
    with inside_space(-scenario.id):
        write(plan_changes(cells, overwrite)[0])
        db.session.flush()
    db.session.commit()
    return jsonify(success=True, weeks=len(writes), url=url_for('scenarios.scenario_page', sid=scenario.id))
