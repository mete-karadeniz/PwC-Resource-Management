"""Requests of planners and what resourcers decide about them."""

import json
from datetime import date, datetime, timedelta

from flask import jsonify, render_template, request
from flask_login import current_user, login_required

from access import get_active_titles, get_ws_weeks, requestable_engagements, visible_engagements, ws_id
from bookings import (
    StaleBooking,
    booking_state,
    checked_hours,
    demand_fill,
    lock_booking_writes,
    plan_editor_required,
    remember_booking_change,
    requester_required,
    restore_booking_state,
    scoped_bookings,
    stale_response,
    state_key,
    totals_and_limits,
)
from core import app
from database import db
from models import Booking, BookingUndo, DemandAssignment, DemandWeek, Engagement, Person, StaffingDemand
from pages.booking_checks import booking_metadata, raise_stale
from pages.shared import FIND_WEEKS_MAX, current_monday, person_weeks, positive_hours, staffing_period, workspace_person


def follow_demands(eid, old_id, new_id):
    # The previous person stays listed but stops counting without hours, so undo needs no extra work.
    for row in DemandAssignment.query.join(StaffingDemand).filter(
        StaffingDemand.engagement_id == eid, DemandAssignment.person_id == old_id
    ):
        if db.session.get(DemandAssignment, (row.demand_id, new_id)) is None:
            db.session.add(DemandAssignment(demand_id=row.demand_id, person_id=new_id))


def demand_weeks(demand):
    return (demand.last_week - demand.first_week).days // 7 + 1


REQUEST_KINDS = {'new': 'Yeni', 'hours': 'Saat değişikliği', 'release': 'Bırakma', 'swap': 'Kişi değişikliği'}


def visible_demands():
    return StaffingDemand.engagement_id.in_(visible_engagements().with_entities(Engagement.id))


def pending_request_count():
    pending = StaffingDemand.query.filter(
        StaffingDemand.workspace_id == ws_id(), StaffingDemand.status == 'pending', visible_demands()
    ).all()
    filled = demand_fill() if any(not d.is_named for d in pending) else {}
    return sum(d.is_named or filled.get(d.id, 0) < d.people_count for d in pending)


def hours_label(values):
    values = [v for v in values if v]
    if not values:
        return '0 sa'
    low, high = min(values), max(values)
    return f'{low:g} sa/hafta' if low == high else f'{low:g}–{high:g} sa/hafta'


def request_rows(demands):
    """Everything the two request lists need to describe a request and its outcome."""
    filled, current, rows = demand_fill(), current_monday(), []
    for d in demands:
        asked = {row.week_start.isoformat(): row.hours for row in d.week_rows}
        weeks = demand_weeks(d)
        got = filled.get(d.id, 0)
        if d.status != 'pending':
            state = d.status
        elif not d.is_named and got >= d.people_count:
            state = 'approved'
        else:
            state = 'late' if d.last_week < current else 'open'
        if not d.is_named:
            what = f"{d.people_count} {d.title or 'kişi'}"
        elif d.kind == 'swap':
            what = f"{d.person_name} → {d.new_person_name or 'resourcer seçsin'}"
        else:
            what = d.person_name
        detail = f'{weeks} hafta' + (
            '' if d.kind in ('release', 'swap') else ' · ' + hours_label(asked.values() if asked else [d.hours])
        )
        given, same = '', False
        if d.result:
            result = json.loads(d.result)
            wanted = d.new_person_name if d.kind == 'swap' else d.person_name
            same = (
                result['person'] == wanted
                and all(result['weeks'].get(k, 0) == asked.get(k, 0) for k in result['weeks'].keys() | asked.keys())
                and (d.kind != 'release' or result['weeks'].keys() == asked.keys())
            )
            count = len(result['weeks']) if d.kind == 'release' else sum(1 for v in result['weeks'].values() if v)
            given = f"{result['person']} · {count} hafta" + (
                '' if d.kind == 'release' else ' · ' + hours_label(result['weeks'].values())
            )
        elif not d.is_named and got:
            given = f'{got} / {d.people_count} kişi atandı: ' + ', '.join(sorted(a.person.name for a in d.assignments))
        rows.append(
            dict(
                demand=d,
                kind=REQUEST_KINDS[d.kind],
                what=what,
                detail=detail,
                weeks=weeks,
                state=state,
                filled=got,
                given=given,
                same=same,
                soon=state == 'open' and d.first_week <= current + timedelta(weeks=2),
            )
        )
    return rows


def load_requests(**filters):
    return StaffingDemand.query.options(
        db.joinedload(StaffingDemand.engagement),
        db.selectinload(StaffingDemand.week_rows),
        db.selectinload(StaffingDemand.assignments).joinedload(DemandAssignment.person),
    ).filter_by(workspace_id=ws_id(), **filters)


@app.route('/requests')
@login_required
@requester_required
def my_requests():
    plan, current = get_ws_weeks(), current_monday()
    person = (
        Person.query.filter_by(id=request.args.get('person', type=int), workspace_id=ws_id(), is_active=True).first()
        if request.args.get('person')
        else None
    )
    start = min(max(current, plan[0]), plan[-1]) if plan else current
    return render_template(
        'requests.html',
        rows=request_rows(load_requests(requested_by=current_user.id).order_by(StaffingDemand.id.desc()).limit(200)),
        engagements=requestable_engagements().order_by(Engagement.name).all(),
        person=person,
        chosen=request.args.get('engagement', type=int),
        start=request.args.get('start') or start.isoformat(),
        weeks=request.args.get('weeks', 4, type=int),
        hours=request.args.get('hours', 40, type=float),
        max_weeks=FIND_WEEKS_MAX,
    )


@app.route('/demands')
@login_required
@plan_editor_required
def demands():
    rows = request_rows(
        load_requests().filter(visible_demands()).order_by(StaffingDemand.first_week, StaffingDemand.id)
    )
    done = sorted(
        (row for row in rows if row['state'] not in ('open', 'late')), key=lambda row: row['demand'].id, reverse=True
    )
    return render_template(
        'demands.html',
        active=[row for row in rows if row['state'] in ('open', 'late')],
        done=done[:200],
        max_weeks=FIND_WEEKS_MAX,
    )


def request_error(exc):
    text = str(exc) if isinstance(exc, ValueError) else ''
    return text if text and 'invalid' not in text.lower() and 'could not' not in text else 'Alanları kontrol et.'


def requested_hours(items):
    """Validates [{week, hours}] as one unbroken period and returns {week: hours}."""
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= FIND_WEEKS_MAX
        or not all(isinstance(item, dict) for item in items)
    ):
        raise ValueError(f'1–{FIND_WEEKS_MAX} hafta seç.')
    result = {date.fromisoformat(item['week']): checked_hours(item['hours']) for item in items}
    weeks = sorted(result)
    if len(result) != len(items) or staffing_period(weeks[0].isoformat(), len(weeks)) != weeks:
        raise ValueError('Haftalar art arda gelmeli.')
    return {w: result[w] for w in weeks}


@app.post('/api/demand')
@requester_required
def add_demand():
    data = request.get_json(silent=True)
    try:
        kind = data.get('kind', 'new')
        if kind not in REQUEST_KINDS:
            raise ValueError('Geçerli bir talep türü seç.')
        engagement = requestable_engagements().filter_by(id=int(data['engagement_id'] or 0)).first()
        if engagement is None:
            raise ValueError('Engagement seç.')
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        demand = StaffingDemand(
            workspace_id=ws_id(),
            engagement_id=engagement.id,
            kind=kind,
            created_by=current_user.display_name,
            requested_by=current_user.id,
            **meta,
        )
        if kind == 'new' and not data.get('person_id'):
            demand.title = data.get('title') or ''
            if demand.title and demand.title not in {t.name for t in get_active_titles()}:
                raise ValueError('Geçerli bir unvan seç.')
            demand.people_count = int(data['people_count'])
            if not 1 <= demand.people_count <= 50:
                raise ValueError('Kişi sayısı 1 ile 50 arasında olmalı.')
            weeks = staffing_period(data['start'], data['weeks'])
            demand.hours = positive_hours(data['hours'])
        else:
            person = workspace_person(data.get('person_id'), active=kind in ('new', 'hours'))
            hours = requested_hours(data['weeks'])
            weeks = list(hours)
            now = {
                date.fromisoformat(row['week']): row['current'] for row in person_weeks(person, engagement.id, weeks)
            }
            if kind == 'new':
                if not any(hours.values()):
                    raise ValueError('En az bir haftaya saat gir.')
                if any(now[w] and hours[w] for w in weeks):
                    raise ValueError(
                        f'{person.name} bu haftaların bir kısmında zaten bu işte. “Saat veya süre” talebi aç.'
                    )
            elif kind == 'hours':
                if (
                    not scoped_bookings()
                    .filter(Booking.person_id == person.id, Booking.engagement_id == engagement.id, Booking.hours > 0)
                    .first()
                ):
                    raise ValueError(f'{person.name} bu işte değil. “Yeni” talep aç.')
                if hours == now:
                    raise ValueError('Mevcut plandan farklı bir saat gir.')
            else:
                if not any(now.values()):
                    raise ValueError(f'{person.name} seçilen haftalarda bu işte değil.')
                hours = {w: now[w] if kind == 'swap' else 0 for w in weeks}
                if kind == 'swap' and data.get('new_person_id'):
                    target = workspace_person(data['new_person_id'])
                    if target.id == person.id:
                        raise ValueError('Yerine farklı bir kişi seç.')
                    demand.new_person_id, demand.new_person_name = target.id, target.name
            demand.person_id, demand.person_name, demand.hours = person.id, person.name, max(hours.values())
            demand.week_rows = [DemandWeek(week_start=w, hours=h) for w, h in hours.items()]
        demand.first_week, demand.last_week = weeks[0], weeks[-1]
        db.session.add(demand)
        db.session.commit()
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=request_error(exc)), 400
    return jsonify(success=True, id=demand.id)


def workspace_request(did):
    # Requesters keep access to what they asked for, even when the engagement is no longer theirs.
    return StaffingDemand.query.filter(
        StaffingDemand.id == did,
        StaffingDemand.workspace_id == ws_id(),
        db.or_(visible_demands(), StaffingDemand.requested_by == current_user.id),
    ).first()


@app.get('/api/demand/<int:did>/review')
@plan_editor_required
def review_request(did):
    """The request next to today's plan, for the person and period the resourcer is considering."""
    d = workspace_request(did)
    if d is None or not d.is_named:
        return jsonify(success=False, error='Talep bulunamadı.'), 404
    try:
        weeks = staffing_period(
            request.args.get('start') or d.first_week.isoformat(), request.args.get('weeks') or demand_weeks(d)
        )
        fixed = d.kind in ('hours', 'release')
        chosen = (
            d.person_id
            if fixed
            else request.args.get('person', type=int) or (d.new_person_id if d.kind == 'swap' else d.person_id)
        )
        target = workspace_person(chosen, active=not fixed) if chosen else None
        rows = (
            person_weeks(target, d.engagement_id, weeks)
            if target
            else [dict(week=w.isoformat(), label=w.strftime('%d/%m/%Y'), cap=0, load=0, current=0) for w in weeks]
        )
        source = person_weeks(d.person, d.engagement_id, weeks) if d.kind == 'swap' and d.person else None
        asked = {row.week_start.isoformat(): row.hours for row in d.week_rows}
        for i, row in enumerate(rows):
            row['asked'] = asked.get(row['week'])
            row['source'] = source[i]['current'] if source else 0
            row['give'] = (
                row['source']
                if d.kind == 'swap'
                else row['asked']
                if row['asked'] is not None
                else d.hours
                if d.kind == 'new'
                else row['current']
            )
        return jsonify(
            success=True,
            rows=rows,
            start=weeks[0].isoformat(),
            weeks=len(weeks),
            person=dict(id=target.id, name=target.name) if target else None,
        )
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=request_error(exc)), 400


def changed_state(state, hours, fallback_type):
    # Zero hours removes the booking. A daily split that no longer fits the week is cleared, not guessed.
    if not hours:
        return None
    state = (
        dict(state)
        if state
        else dict(color='green', note=None, booking_type=fallback_type, block_start=False, daily=[])
    )
    if round(sum(h for _, h in state['daily']) - hours, 2) > 0:
        state['daily'] = []
    return dict(state, hours=hours)


@app.post('/api/demand/<int:did>/approve')
@plan_editor_required
def approve_request(did):
    data = request.get_json(silent=True)
    try:
        lock_booking_writes()
        d = workspace_request(did)
        if d is None or not d.is_named:
            raise ValueError('Talep bulunamadı.')
        if d.status != 'pending':
            raise StaleBooking('Bu talep bu arada sonuçlandı.')
        given = requested_hours(data['weeks'])
        seen = {date.fromisoformat(item['week']): item for item in data['weeks']}
        weeks, e = list(given), d.engagement
        swap = d.kind == 'swap'
        fixed = d.kind in ('hours', 'release')
        target = workspace_person(d.person_id if fixed else data.get('person_id'), active=any(given.values()))
        if swap and (d.person is None or target.id == d.person_id):
            raise ValueError('Yerine farklı bir kişi seç.' if d.person else 'Değiştirilecek kişi artık kayıtlı değil.')
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        note = (data.get('decision_note') or '').strip()
        if len(note) > 200:
            raise ValueError('Açıklama en fazla 200 karakter olabilir.')
        find = lambda pid: {
            b.week_start: b
            for b in Booking.query.options(db.selectinload(Booking.daily_allocations)).filter(
                Booking.person_id == pid, Booking.engagement_id == e.id, Booking.week_start.in_(weeks)
            )
        }
        own, source = find(target.id), find(d.person_id) if swap else {}
        hours_of = lambda bookings, w: round(bookings[w].hours, 2) if w in bookings else 0
        for w in weeks:
            for person, bookings, key in [(target, own, 'current')] + ([(d.person, source, 'source')] if swap else []):
                was = checked_hours(seen[w].get(key, 0))
                if was != hours_of(bookings, w):
                    raise_stale(person, e, w, was, hours_of(bookings, w))
        last = (
            Booking.query.filter(Booking.person_id == target.id, Booking.engagement_id == e.id, Booking.hours > 0)
            .order_by(Booking.week_start.desc())
            .first()
        )
        fallback = last.booking_type if fixed and last else meta['booking_type']
        writes = {}
        for w, hours in given.items():
            if fixed:
                if hours != hours_of(own, w):
                    writes[(target.id, w)] = changed_state(booking_state(own.get(w)), hours, fallback)
            elif hours:
                if hours_of(own, w):
                    raise ValueError(
                        f'{target.name} {w:%d/%m/%Y} haftasında zaten bu işte. O haftanın saatini 0 yap veya başka kişi seç.'
                    )
                if swap:
                    if not hours_of(source, w):
                        raise ValueError(
                            f'{d.person_name} {w:%d/%m/%Y} haftasında bu işte değil; o haftanın saatini 0 yap.'
                        )
                    writes[(target.id, w)] = changed_state(booking_state(source[w]), hours, fallback)
                    writes[(d.person_id, w)] = None
                else:
                    writes[(target.id, w)] = dict(changed_state(None, hours, meta['booking_type']), note=meta['note'])
        if not writes:
            raise ValueError('Bu haliyle planda hiçbir şey değişmiyor. Gerek yoksa talebi reddet.')
        totals, caps = totals_and_limits(weeks)
        over = [
            w
            for (pid, w), state in writes.items()
            if pid == target.id
            and state
            and state['hours'] > hours_of(own, w)
            and round(totals.get((pid, w), 0) - hours_of(own, w) + state['hours'] - caps.week(pid, w), 2) > 0
        ]
        if over and data.get('allow_over') is not True:
            db.session.rollback()
            return jsonify(
                success=False, over=len(over), error=f'{target.name} {len(over)} haftada kapasitesini aşacak.'
            ), 409
        found = {(target.id, w): b for w, b in own.items()} | {(d.person_id, w): b for w, b in source.items()}
        before = {state_key(pid, e.id, w): booking_state(found.get((pid, w))) for pid, w in writes}
        for (pid, w), state in writes.items():
            restore_booking_state(pid, e.id, w, found.get((pid, w)), state)
        if swap:
            follow_demands(e.id, d.person_id, target.id)
        token = remember_booking_change(before)
        # Undo needs active people, as with the person replacement screen.
        if not target.is_active or swap and not d.person.is_active:
            db.session.delete(db.session.get(BookingUndo, current_user.id))
            token = None
        d.status, d.decided_by, d.decided_at, d.decision_note, d.undo_token = (
            'approved',
            current_user.display_name,
            datetime.utcnow(),
            note or None,
            token,
        )
        d.result = json.dumps(
            dict(person=target.name, weeks={w.isoformat(): h for w, h in given.items()}), ensure_ascii=False
        )
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=request_error(exc)), 400
    return jsonify(success=True, undo_token=token)


@app.post('/api/demand/<int:did>/<action>')
@requester_required
def change_demand(did, action):
    lock_booking_writes()

    def fail(message, status):
        db.session.rollback()
        return jsonify(success=False, error=message), status

    d = workspace_request(did)
    if d is None or action not in ('reject', 'reopen', 'withdraw', 'delete'):
        return fail('Talep bulunamadı.', 404)
    own = d.requested_by == current_user.id
    if not (
        own if action == 'withdraw' else current_user.is_admin() if action == 'delete' else current_user.can_edit_plan()
    ):
        return fail('Bu talep için yetkin yok.', 403)
    if action == 'delete':
        db.session.delete(d)
    elif action == 'reopen':
        if d.status not in ('rejected', 'withdrawn'):
            return fail('Yalnızca reddedilen veya geri çekilen talep yeniden açılır.', 409)
        d.status, d.decided_by, d.decided_at, d.decision_note = 'pending', '', None, None
    else:
        if d.status != 'pending':
            return fail('Bu talep bu arada sonuçlandı.', 409)
        data = request.get_json(silent=True)
        reason = data.get('reason') if isinstance(data, dict) else None
        reason = reason.strip() if isinstance(reason, str) else ''
        if action == 'reject' and not 3 <= len(reason) <= 200:
            return fail('Kısa bir red nedeni yaz (en fazla 200 karakter).', 400)
        d.status, d.decided_by, d.decided_at = (
            'rejected' if action == 'reject' else 'withdrawn',
            current_user.display_name,
            datetime.utcnow(),
        )
        d.decision_note = reason or None
    db.session.commit()
    return jsonify(success=True)
