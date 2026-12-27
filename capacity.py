"""Hours a person can work: the weekly hours of the system or of the person, less public holidays and leave.

Every page asks this module, so a holiday or a day of leave changes the colours, free hours and warnings everywhere at
once. Leave is not typed in here. It comes from Workday: whoever fetches it calls replace_leave() or runs `flask --app
app import-leave`.
"""

import csv
import json
from datetime import date, timedelta

from access import SHORT_MONTHS, month_limits, ws_id
from database import db
from models import AppSettings, Holiday, Person, PersonLeave

RULES = ('holidays', 'leave')  # What is taken off the weekly hours; each can be switched off in the settings.

# Holidays with a fixed date; True is a half day, from 13:00.
FIXED_HOLIDAYS = [
    (1, 1, 'Yılbaşı', False),
    (4, 23, 'Ulusal Egemenlik ve Çocuk Bayramı', False),
    (5, 1, 'Emek ve Dayanışma Günü', False),
    (5, 19, 'Atatürk’ü Anma, Gençlik ve Spor Bayramı', False),
    (7, 15, 'Demokrasi ve Millî Birlik Günü', False),
    (8, 30, 'Zafer Bayramı', False),
    (10, 28, 'Cumhuriyet Bayramı arifesi', True),
    (10, 29, 'Cumhuriyet Bayramı', False),
]
# First day of each religious holiday. Add a year when its dates are official.
RELIGIOUS_HOLIDAYS = {
    2026: [('Ramazan Bayramı', date(2026, 3, 20), 3), ('Kurban Bayramı', date(2026, 5, 27), 4)],
    2027: [('Ramazan Bayramı', date(2027, 3, 9), 3), ('Kurban Bayramı', date(2027, 5, 16), 4)],
}


def suggested_holidays(year):
    """Public holidays of Türkiye as {day: (name, half)}. Religious ones only for the years listed above."""
    found = {date(year, month, day): (name, half) for month, day, name, half in FIXED_HOLIDAYS}
    for name, first, count in RELIGIOUS_HOLIDAYS.get(year, ()):
        days = {first - timedelta(days=1): (f'{name} arifesi', True)} | {
            first + timedelta(days=i): (f'{name} {i + 1}. gün', False) for i in range(count)
        }
        found.update({day: value for day, value in days.items() if day not in found or found[day][1]})
    return dict(sorted(found.items()))


def capacity_rules():
    raw = AppSettings.get(ws_id(), 'capacity_rules', '')
    return {key: (json.loads(raw) if raw else {}).get(key, True) for key in RULES}


def limits_text(values):
    """Own weekly hours in words: neighbouring months with the same hours are put together."""
    runs = []
    for i, hours in enumerate(values):
        if runs and runs[-1][2] == hours:
            runs[-1][1] = i
        else:
            runs.append([i, i, hours])
    texts = [
        (
            ''
            if (first, last) == (0, 11)
            else SHORT_MONTHS[first] + (f'–{SHORT_MONTHS[last]}' if last > first else '') + ' '
        )
        + f'{hours:g} sa'.replace('.', ',')
        for first, last, hours in runs
        if hours is not None
    ]
    return ', '.join(texts)


class Capacity:
    """Capacity in the given weeks (Mondays). capacity[week] is that of someone without own hours or leave."""

    def __init__(self, weeks):
        self.weeks, self.limits, rules = list(weeks), month_limits(), capacity_rules()
        self.off, self.own, self.leave, self._weeks = {}, {}, {}, {}
        if self.weeks:
            first, last = min(self.weeks), max(self.weeks) + timedelta(days=6)
            self.own = {
                pid: json.loads(raw)
                for pid, raw in db.session.query(Person.id, Person.own_limits).filter(
                    Person.workspace_id == ws_id(), Person.own_limits.isnot(None)
                )
            }
            if rules['holidays']:
                self.off = {
                    h.day: (h.name, 0.5 if h.is_half else 1)
                    for h in Holiday.query.filter(Holiday.workspace_id == ws_id(), Holiday.day.between(first, last))
                }
            if rules['leave']:
                for pid, day, hours in (
                    db.session.query(PersonLeave.person_id, PersonLeave.day, PersonLeave.hours)
                    .join(Person, Person.id == PersonLeave.person_id)
                    .filter(Person.workspace_id == ws_id(), PersonLeave.day.between(first, last))
                ):
                    self.leave.setdefault(pid, {})[day] = hours
        self.special = self.own.keys() | self.leave.keys()

    def __contains__(self, week):
        return week in self._standard()

    def __getitem__(self, week):
        return self._standard()[week]

    def _standard(self):
        if None not in self._weeks:
            self._weeks[None] = {w: self._sum(None, w) for w in self.weeks}
        return self._weeks[None]

    def _limit(self, pid, month):
        own = self.own[pid][month - 1] if pid in self.own else None
        return self.limits[month - 1] if own is None else own

    def _day(self, pid, day, leave=True):
        base = self._limit(pid, day.month) / 5
        base *= 1 - self.off.get(day, ('', 0))[1]
        away = self.leave.get(pid, {}) if leave else {}
        return base if day not in away else 0 if away[day] is None else max(0, base - away[day])

    def _sum(self, pid, week, leave=True):
        return round(sum(self._day(pid, week + timedelta(days=i), leave) for i in range(5)), 2)

    def days(self, pid, week):
        """Monday to Friday."""
        return [round(self._day(pid, week + timedelta(days=i)), 2) for i in range(5)]

    def week(self, pid, week):
        if pid not in self.special:
            return self[week]
        key = (pid, week)
        if key not in self._weeks:
            self._weeks[key] = self._sum(pid, week)
        return self._weeks[key]

    def total(self, pid):
        return sum(self.week(pid, w) for w in self.weeks)

    def holidays(self, week):
        """Monday to Friday: the name of the holiday, or ''."""
        found = (self.off.get(week + timedelta(days=i)) for i in range(5))
        return [
            name + (' (yarım gün)' if part < 1 else '') if part else ''
            for name, part in (day or ('', 0) for day in found)
        ]

    def holiday_note(self, week):
        return ' · '.join(dict.fromkeys(filter(None, self.holidays(week))))

    def away(self, pid, week):
        """Monday to Friday: the leave of this person as text, or None for a week without leave."""
        days = self.leave.get(pid)
        texts = (
            [
                ('İzin' if days[day] is None else f'İzin · {days[day]:g} sa'.replace('.', ',')) if day in days else ''
                for day in (week + timedelta(days=i) for i in range(5))
            ]
            if days
            else ()
        )
        return texts if any(texts) else None

    def marks(self, people):
        """{(person, week): (class, text)} for the weeks in which someone is on leave."""
        found = {}
        for pid in self.leave.keys() & set(people):
            for week in {day - timedelta(days=day.weekday()) for day in self.leave[pid]}:
                if texts := self.away(pid, week):
                    count, left = sum(map(bool, texts)), self.week(pid, week)
                    found[(pid, week)] = (
                        'away-full' if not left else 'away-part',
                        f'{count} gün izin · {left:g} sa çalışabilir'.replace('.', ',')
                        if left
                        else 'Bütün hafta izinli',
                    )
        return found

    def month(self, pid, year, month, hours):
        """Monthly hours of the Utilization for one person: scaled to the own weekly hours of that month, less leave.
        Holidays are already left out of the monthly hours."""
        if hours is None or pid not in self.special:
            return hours
        usual = self.limits[month - 1]
        share = self._limit(pid, month) / usual if usual else 1
        lost = (
            sum(self._sum(pid, w, False) - self._sum(pid, w) for w in self.weeks if (w.year, w.month) == (year, month))
            if pid in self.leave
            else 0
        )
        return round(max(0, hours * share - lost), 2)

    def script(self, people):
        """The same rules for a page that works out capacity itself."""
        people = set(people)
        return dict(
            limits=self.limits,
            off={day.isoformat(): [name, part] for day, (name, part) in self.off.items()},
            own={pid: months for pid, months in self.own.items() if pid in people},
            leave={
                pid: {day.isoformat(): hours for day, hours in days.items()}
                for pid, days in self.leave.items()
                if pid in people
            },
        )


def monday(day):
    return day - timedelta(days=day.weekday())


def replace_leave(workspace, rows):
    """Replaces all saved leave, so leave that was cancelled disappears too. rows: (guid or mail, first day, last day,
    hours per day or None). Returns the number of saved days and the people that were not found."""
    known = {}
    for pid, guid, mail in db.session.query(Person.id, Person.guid, Person.email).filter(
        Person.workspace_id == workspace
    ):
        known.update({value.strip().casefold(): pid for value in (guid, mail) if value})
    days, unknown = {}, set()
    for who, first, last, hours in rows:
        if last < first or (last - first).days > 400:
            raise ValueError(f'{who}: {first} – {last} geçerli bir aralık değil.')
        if hours is not None and not 0 < hours <= 24:
            raise ValueError(f'{who}: günlük izin saati 0 ile 24 arasında olmalı.')
        pid = known.get(who.strip().casefold())
        if pid is None:
            unknown.add(who)
            continue
        for day in (first + timedelta(days=i) for i in range((last - first).days + 1)):
            if day.weekday() < 5:
                # Two parts of one day add up; a whole day wins.
                before = days.get((pid, day), 0)
                days[(pid, day)] = None if hours is None or before is None else min(24, before + hours)
    PersonLeave.query.filter(
        PersonLeave.person_id.in_(db.select(Person.id).where(Person.workspace_id == workspace))
    ).delete(synchronize_session=False)
    db.session.add_all(PersonLeave(person_id=pid, day=day, hours=hours) for (pid, day), hours in days.items())
    return len(days), sorted(unknown)


def read_leave_file(path):
    """CSV with the columns Person (guid or mail), Start, End and Hours; dates as 2027-01-31, Hours empty for whole
    days."""
    with open(path, encoding='utf-8-sig', newline='') as file:
        head = file.readline()
        file.seek(0)
        reader = csv.DictReader(file, delimiter=';' if head.count(';') >= head.count(',') else ',')
        columns = {(name or '').strip().casefold(): name for name in reader.fieldnames or ()}
        if missing := {'person', 'start', 'end'} - columns.keys():
            raise ValueError('Eksik sütun: ' + ', '.join(sorted(missing)))
        rows = []
        for line in reader:
            hours = (line[columns['hours']] or '').strip().replace(',', '.') if 'hours' in columns else ''
            try:
                rows.append(
                    (
                        line[columns['person']].strip(),
                        date.fromisoformat(line[columns['start']].strip()),
                        date.fromisoformat(line[columns['end']].strip()),
                        float(hours) if hours else None,
                    )
                )
            except (AttributeError, ValueError):
                raise ValueError(f'Satır {reader.line_num}: tarih veya saat okunamadı.') from None
    if not rows:
        # An empty file is more likely a failed export than a company without any leave.
        raise ValueError('Dosyada izin satırı yok; kayıtlı izinler değiştirilmedi.')
    return rows
