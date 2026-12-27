"""Uyarılar: who will be too full or too empty, who has been full for weeks on end or is split over many jobs, and who
could take work over."""

import json
from datetime import date, timedelta

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user

from access import get_ws_weeks, person_sorter, visible_engagements, visible_units, ws_id
from bookings import (
    StaleBooking,
    admin_required,
    booking_at,
    booking_state,
    checked_hours,
    lock_booking_writes,
    plan_editor_required,
    rank_people,
    remember_booking_change,
    restore_booking_state,
    scoped_bookings,
    stale_response,
    state_key,
    totals_and_limits,
)
from database import db
from features import feature_on
from models import AppSettings, Booking, Person

advice = Blueprint('advice', __name__)
# What counts as a warning; an admin changes the numbers in the settings.
RULES = {
    'long': (3, 2, 26, 'Sürekli yoğunluk: üst üste kaç hafta'),
    'full': (100, 50, 200, 'Yoğun hafta: kapasitenin en az yüzde kaçı'),
    'jobs': (4, 2, 20, 'Bölünme: aynı hafta en az kaç iş'),
    'free': (50, 5, 95, 'Boş kalan: doluluk yüzde kaçın altında'),
}
HORIZONS = {'4': '4 hafta', '8': '8 hafta', '13': '13 hafta'}
TABS = {'over': 'Aşırı dolu', 'free': 'Boş kalanlar', 'long': 'Sürekli yoğun', 'split': 'Bölünme'}


def warning_rules():
    raw = AppSettings.get(ws_id(), 'warning_rules', '')
    return {key: (json.loads(raw) if raw else {}).get(key, rule[0]) for key, rule in RULES.items()}


@advice.app_context_processor
def advice_context():
    return dict(warning_rules=warning_rules, warning_limits=RULES)


@advice.post('/api/warning-rules')
@admin_required
def save_warning_rules():
    data, values = request.get_json(silent=True), {}
    for key, (_, low, high, label) in RULES.items():
        value = data.get(key) if isinstance(data, dict) else None
        if type(value) is not int or not low <= value <= high:
            return jsonify(success=False, error=f'{label}: {low} ile {high} arasında bir sayı yaz.'), 400
        values[key] = value
    AppSettings.set(ws_id(), 'warning_rules', json.dumps(values))
    return jsonify(success=True)


def upcoming(count):
    today = date.today()
    return [w for w in get_ws_weeks() if w >= today - timedelta(days=today.weekday())][:count]


def runs(weeks, busy):
    """The longest stretch of weeks that follow each other and are all busy."""
    best, current = [], []
    for week in weeks:
        current = current + [week] if week in busy else []
        best = current if len(current) > len(best) else best
    return best


def find_warnings(horizon, unit=''):
    """{tab: rows}, worst first. Long stretches look at the whole plan ahead, the rest at the chosen weeks."""
    rules, ahead = warning_rules(), upcoming(200)
    weeks = ahead[:horizon]
    units = [u.short_name for u in visible_units() if not unit or u.short_name == unit]
    people = [
        p
        for p in Person.query.options(db.selectinload(Person.departments)).filter_by(
            workspace_id=ws_id(), is_active=True
        )
        if current_user.is_admin() and not unit or set(units) & set(p.get_departments())
    ]
    people.sort(key=person_sorter())
    totals, caps = totals_and_limits(ahead)
    jobs = (
        {
            (pid, w): n
            for pid, w, n in scoped_bookings()
            .filter(Booking.hours > 0, Booking.week_start.in_(weeks))
            .with_entities(Booking.person_id, Booking.week_start, db.func.count(db.distinct(Booking.engagement_id)))
            .group_by(Booking.person_id, Booking.week_start)
        }
        if weeks
        else {}
    )
    found = {key: [] for key in TABS}
    for p in people:
        load = {w: round(totals.get((p.id, w), 0), 2) for w in ahead}
        strip = [dict(week=w, load=load[w], cap=caps.week(p.id, w), jobs=jobs.get((p.id, w), 0)) for w in weeks]
        excess = sum(max(0, s['load'] - s['cap']) for s in strip)
        room, booked = sum(s['cap'] for s in strip), sum(s['load'] for s in strip)
        row = dict(person=p, strip=strip)
        if excess > 0.005:
            over = [s for s in strip if s['load'] - s['cap'] > 0.005]
            found['over'].append(
                dict(
                    row,
                    sort=-excess,
                    text=f'{len(over)} haftada toplam {hours(excess)} sa fazla',
                    detail=f'En yoğun: {max(over, key=lambda s: s["load"] - s["cap"])["week"]:%d/%m/%Y} haftası',
                )
            )
        elif room and booked < room * rules['free'] / 100:
            found['free'].append(
                dict(
                    row,
                    sort=booked - room,
                    text=f'{hours(room - booked)} sa boş',
                    detail=f'Doluluk %{round(100 * booked / room)}',
                )
            )
        # A week without any capacity (leave) breaks a stretch unless work is booked on it.
        busy = {w for w in ahead if load[w] and load[w] >= caps.week(p.id, w) * rules['full'] / 100}
        stretch = runs(ahead, busy)
        if len(stretch) >= rules['long'] and stretch[0] in weeks:
            average = sum(load[w] for w in stretch) / len(stretch)
            found['long'].append(
                dict(
                    row,
                    sort=(-len(stretch), -average),
                    text=f'{len(stretch)} hafta üst üste',
                    detail=f'{stretch[0]:%d/%m/%Y} – {stretch[-1] + timedelta(days=4):%d/%m/%Y} · ortalama {hours(average)} sa',
                )
            )
        most = max(strip, key=lambda s: s['jobs'], default=None)
        if most and most['jobs'] >= rules['jobs']:
            count = sum(s['jobs'] >= rules['jobs'] for s in strip)
            found['split'].append(
                dict(
                    row,
                    sort=(-most['jobs'], -count),
                    text=f'Aynı hafta {most["jobs"]} iş',
                    detail=f'{count} haftada · en çok {most["week"]:%d/%m/%Y} haftasında',
                )
            )
    for rows in found.values():
        rows.sort(key=lambda row: row['sort'])
    return weeks, found


def hours(value):
    return f'{round(value, 1):g}'.replace('.', ',')


@advice.get('/warnings')
@plan_editor_required
def warnings_page():
    horizon = request.args.get('weeks', '8')
    horizon = horizon if horizon in HORIZONS else '8'
    tabs = {key: label for key, label in TABS.items() if key in ('long', 'split') or feature_on('warnings')}
    tab = request.args.get('tab') if request.args.get('tab') in tabs else next(iter(tabs))
    unit = request.args.get('unit', '')
    weeks, found = find_warnings(int(horizon), unit)
    rows = found[tab]
    return render_template(
        'warnings.html',
        weeks=weeks,
        tabs=tabs,
        tab=tab,
        counts={key: len(found[key]) for key in tabs},
        rows=rows if request.args.get('all') else rows[:50],
        total=len(rows),
        horizons=HORIZONS,
        horizon=horizon,
        unit=unit,
        rules=warning_rules(),
    )


# ============ BALANCING ============


def move_options(person, weeks):
    """Ways to take the hours above the capacity off this person: [{engagement, target, moves, reasons, solves}], best
    first."""
    totals, caps = totals_and_limits(weeks)
    excess = {w: round(totals.get((person.id, w), 0) - caps.week(person.id, w), 2) for w in weeks}
    excess = {w: h for w, h in excess.items() if h > 0}
    if not excess:
        return excess, []
    mine, options = {}, []
    seen = {e.id: e for e in visible_engagements()}
    for b in Booking.query.filter(Booking.person_id == person.id, Booking.week_start.in_(excess), Booking.hours > 0):
        if b.engagement_id in seen:
            mine.setdefault(b.engagement_id, {})[b.week_start] = b.hours
    for eid, booked in mine.items():
        moves = {w: min(h, excess[w]) for w, h in booked.items()}
        solved, picked = sum(moves.values()), 0
        ranked = rank_people(sorted(moves), max(moves.values()), person.title, '', eid)
        # Someone who is on the job already needs no introduction, so the team itself comes first.
        for row in sorted(ranked, key=lambda r: not r['assigned']):
            free = {s['week']: s['free'] for s in row['slots']}
            if row['person'].id == person.id or any(free[w] + 0.001 < h for w, h in moves.items()):
                continue
            reasons = ['Zaten bu işin ekibinde'] if row['assigned'] else row['reasons'][:2]
            options.append(
                dict(
                    engagement=seen[eid],
                    target=row['person'],
                    moves=moves,
                    hours=round(solved, 2),
                    reasons=[
                        *reasons,
                        f'Taşıdıktan sonra ortalama {hours(max(0, row["free"] - solved / len(moves)))} sa boş kalır',
                    ],
                    order=(-round(solved, 2), not row['assigned'], -row['score']),
                )
            )
            picked += 1
            if picked == 3:
                break
    options.sort(key=lambda o: o['order'])
    return excess, options[:8]


@advice.get('/api/advice/balance/<int:pid>')
@plan_editor_required
def balance(pid):
    person = Person.query.filter_by(id=pid, workspace_id=ws_id(), is_active=True).first_or_404()
    horizon = request.args.get('weeks', '8')
    excess, options = move_options(person, upcoming(int(horizon) if horizon in HORIZONS else 8))
    total = round(sum(excess.values()), 2)
    return jsonify(
        success=True,
        excess=total,
        options=[
            dict(
                engagement_id=o['engagement'].id,
                engagement=o['engagement'].name,
                target_id=o['target'].id,
                target=o['target'].name,
                title=o['target'].title,
                hours=o['hours'],
                solves=o['hours'] >= total - 0.005,
                reasons=o['reasons'],
                moves=[dict(week=w.isoformat(), label=f'{w:%d/%m}', hours=h) for w, h in sorted(o['moves'].items())],
            )
            for o in options
        ],
    )


def without(state, hours):
    """A booking with fewer hours. Days are emptied from the end of the week until the rest fits."""
    left, daily = round(state['hours'] - hours, 2), []
    room = left
    for day, amount in sorted(state['daily']):
        kept = round(min(amount, room), 2)
        room = round(room - kept, 2)
        if kept:
            daily.append((day, kept))
    return dict(state, hours=left, daily=daily)


@advice.post('/api/advice/balance')
@plan_editor_required
def apply_balance():
    try:
        lock_booking_writes()
        data = request.get_json(silent=True)
        source, target = (
            Person.query.filter_by(id=int(data[key]), workspace_id=ws_id(), is_active=True).first()
            for key in ('person_id', 'target_id')
        )
        engagement = visible_engagements().filter_by(id=int(data['engagement_id'])).first()
        if not source or not target or not engagement or source.id == target.id:
            raise ValueError('Kişi veya engagement bulunamadı.')
        moves = {date.fromisoformat(row['week']): checked_hours(row['hours']) for row in data['moves']}
        if not 1 <= len(moves) <= 26 or not all(moves.values()) or set(moves) - set(get_ws_weeks()):
            raise ValueError('Taşınacak haftalar geçersiz.')
        totals, caps = totals_and_limits(sorted(moves))
        before = {}
        for w, h in moves.items():
            old, new = booking_at(source.id, engagement.id, w), booking_at(target.id, engagement.id, w)
            if (
                old is None
                or old.hours + 0.001 < h
                or totals.get((target.id, w), 0) + h > caps.week(target.id, w) + 0.005
            ):
                raise StaleBooking('Plan bu arada değişmiş. Önerileri yeniden aç.')
            was, there = booking_state(old), booking_state(new)
            before[state_key(source.id, engagement.id, w)], before[state_key(target.id, engagement.id, w)] = was, there
            whole = round(old.hours - h, 2) <= 0
            # A booking that moves as a whole keeps its days; a part of one is left for the planner to divide.
            restore_booking_state(
                target.id,
                engagement.id,
                w,
                new,
                dict(there, hours=round(there['hours'] + h, 2))
                if there and there['hours']
                else dict(was, id=None, hours=h, daily=was['daily'] if whole else [], block_start=False),
            )
            restore_booking_state(source.id, engagement.id, w, old, without(was, h))
        token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(
            success=False,
            error=str(exc) if type(exc) is ValueError and 'isoformat' not in str(exc) else 'Geçersiz istek.',
        ), 400
    return jsonify(
        success=True, undo_token=token, text=f'{hours(sum(moves.values()))} saat {source.name} → {target.name} taşındı.'
    )
