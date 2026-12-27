"""Writing hours: weeks, days, copying, spreading, deleting and undoing."""

import json
from datetime import date, datetime, timedelta

from flask import jsonify, request
from flask_login import current_user, login_required
from itsdangerous import BadSignature, URLSafeTimedSerializer

from access import HIDDEN_WORK, get_ws_weeks, grid_day, person_sorter, visible_engagements, visible_names, ws_id
from bookings import (
    BOOKING_ACTIONS,
    StaleBooking,
    booking_at,
    bookings_for,
    booking_state,
    checked_hours,
    lock_booking_writes,
    plan_booking_types,
    plan_display_bookings,
    plan_editor_required,
    record_audit,
    remember_booking_change,
    restore_booking_state,
    scoped_bookings,
    stale_response,
    state_key,
    time_off,
    totals_and_limits,
    workload_color,
)
from capacity import Capacity
from core import app, get_week_label
from database import db
from models import Booking, BookingUndo, DailyAllocation, Engagement, StaffingDemand
from pages.booking_checks import (
    booking_context,
    booking_metadata,
    check_expected_booking,
    day_limits,
    grid_day_snapshot,
    raise_stale,
    require_visible_booking,
)
from space import space_id


@app.get('/api/booking/workload')
@plan_editor_required
def booking_workload():
    try:
        weeks = sorted(set(date.fromisoformat(v) for v in request.args.getlist('week')))
        if not 1 <= len(weeks) <= 100 or any(w.weekday() != 0 or not 1900 <= w.year <= 2200 for w in weeks):
            raise ValueError('Geçersiz hafta seçimi.')
        p, e, _ = booking_context(dict(request.args, week_start=weeks[0].isoformat()))
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=str(exc)), 400
    result = {w: [] for w in weeks}
    own = {w: 0 for w in weeks}
    hidden, named = set(), visible_names()
    for b in (
        scoped_bookings()
        .options(db.joinedload(Booking.engagement))
        .filter(Booking.person_id == p.id, Booking.week_start.in_(weeks), Booking.hours > 0)
    ):
        if b.engagement_id != e.id:
            result[b.week_start].append(
                dict(name=b.engagement.name if b.engagement_id in named else HIDDEN_WORK, hours=b.hours)
            )
        else:
            own[b.week_start] = b.hours
            if b.booking_type not in plan_booking_types():
                hidden.add(b.week_start)
    caps = Capacity(weeks)
    return jsonify(
        success=True,
        person=p.name,
        engagement=e.name,
        weeks=[
            dict(
                week=w.isoformat(),
                label=get_week_label(w),
                capacity=caps.week(p.id, w),
                off=time_off(caps, p.id, w),
                own=own[w],
                hidden=w in hidden,
                others=result[w],
                total=round(sum(b['hours'] for b in result[w]), 2),
            )
            for w in weeks
        ],
    )


@app.get('/api/booking/day-workload')
@plan_editor_required
def day_workload():
    try:
        p, e, w = booking_context(request.args)
        day_index = int(request.args.get('day', ''))
        if not 0 <= day_index < 5 or not 1900 <= w.year <= 2200:
            raise ValueError('Geçersiz iş günü.')
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify(success=False, error='Kişi, engagement veya iş günü geçersiz.'), 400
    day = w + timedelta(days=day_index)
    records = (
        scoped_bookings()
        .options(db.selectinload(Booking.daily_allocations), db.joinedload(Booking.engagement))
        .filter(Booking.person_id == p.id, Booking.week_start == w, Booking.hours > 0)
        .all()
    )
    entries, named = [], visible_names()
    for booking in records:
        entries.append(
            dict(
                id=booking.engagement_id,
                name=booking.engagement.name if booking.engagement_id in named else HIDDEN_WORK,
                hours=next((a.hours for a in booking.daily_allocations if a.day == day), 0),
                unallocated=max(0, round(booking.hours - sum(a.hours for a in booking.daily_allocations), 2)),
            )
        )
    pending_ids = {int(v) for v in request.args.getlist('pending')[:100] if v.isascii() and v.isdigit() and len(v) <= 9}
    pending_names = (
        dict(
            visible_engagements()
            .filter(Engagement.id.in_(pending_ids))
            .with_entities(Engagement.id, Engagement.name)
            .all()
        )
        if pending_ids
        else {}
    )
    caps = Capacity([w])
    return jsonify(
        success=True,
        person=p.name,
        engagement=e.name,
        hidden=any(b.engagement_id == e.id and b.booking_type not in plan_booking_types() for b in records),
        entries=entries,
        pending_names=pending_names,
        capacity=caps.days(p.id, w)[day_index],
        free=free_days(caps, p.id, e.id, w),
        off=time_off(caps, p.id, w, day_index),
    )


@app.get('/api/booking/grid-days')
@login_required
def grid_days():
    try:
        w = date.fromisoformat(request.args.get('week', ''))
        if w.weekday() or not 1900 <= w.year <= 2200:
            raise ValueError
    except ValueError:
        return jsonify(success=False, error='Geçersiz hafta.'), 400
    days = [w + timedelta(days=i) for i in range(5)]
    grouped = {}
    caps = Capacity([w])
    query = scoped_bookings()
    if request.args.get('display') == '1':
        query = plan_display_bookings(query)
    for b in query.options(db.selectinload(Booking.daily_allocations)).filter(Booking.week_start == w):
        grouped[f'{b.person_id}:{b.engagement_id}'] = grid_day_snapshot(b, days)
    return jsonify(success=True, days=[grid_day(d) for d in days], rows=grouped, **day_limits(caps, w))


@app.post('/api/booking/undo')
@plan_editor_required
def undo_booking_change():
    lock_booking_writes()
    args = request.get_json(silent=True) or {}
    if not isinstance(args, dict) or not isinstance(args.get('token'), str):
        db.session.rollback()
        return jsonify(success=False, error='Geçersiz geri alma isteği.'), 400
    entry = db.session.get(BookingUndo, current_user.id)
    if not entry or entry.token != args['token'] or entry.space_id != space_id() or entry.expires < datetime.utcnow():
        db.session.rollback()
        return jsonify(success=False, error='Geri alma süresi dolmuş veya kayıt sonradan değişmiş.'), 409
    changes = json.loads(entry.payload)
    pending, find, known = [], bookings_for([row['key'] for row in changes]), set()
    for row in changes:
        pid, eid, raw = row['key']
        try:
            w = date.fromisoformat(raw)
            if (pid, eid) not in known:
                booking_context(dict(person_id=pid, engagement_id=eid, week_start=raw))
                known.add((pid, eid))
        except (ValueError, TypeError, OverflowError, KeyError):
            db.session.rollback()
            return jsonify(success=False, error='Kişi veya engagement artık düzenlenemiyor.'), 409
        booking = find(pid, eid, w)
        if row['after'] is not None:
            row['after'].setdefault('booking_type', 'final')
            row['after'].setdefault('block_start', False)
        if json.dumps(booking_state(booking), sort_keys=True) != json.dumps(row['after'], sort_keys=True):
            db.session.rollback()
            return jsonify(success=False, error='Kayıt sonradan değişmiş; üzerine yazılmadı.'), 409
        pending.append((pid, eid, w, booking, row['before']))
    for args in pending:
        restore_booking_state(*args)
    record_audit([dict(key=row['key'], before=row['after'], after=row['before']) for row in changes])
    # Undoing an approval puts the request back in the queue.
    for demand in StaffingDemand.query.filter_by(workspace_id=ws_id(), undo_token=entry.token):
        demand.status, demand.decided_by, demand.decided_at, demand.decision_note, demand.result, demand.undo_token = (
            'pending',
            '',
            None,
            None,
            None,
            None,
        )
    db.session.delete(entry)
    db.session.commit()
    return jsonify(
        success=True,
        people=sorted({row['key'][0] for row in changes}),
        engagements=sorted({row['key'][1] for row in changes}),
    )


def copy_preview(eid, source, target):
    weeks = get_ws_weeks()
    if source == target or source not in weeks or target not in weeks:
        raise ValueError('Planlama aralığından iki farklı hafta seç.')
    engagement = visible_engagements().filter_by(id=eid).first()
    if engagement is None:
        raise ValueError('Engagement bulunamadı.')
    sources = (
        scoped_bookings()
        .options(db.selectinload(Booking.daily_allocations), db.joinedload(Booking.person))
        .filter(Booking.engagement_id == eid, Booking.week_start == source, Booking.hours > 0)
        .all()
    )
    sort_person = person_sorter()
    sources = sorted(sources, key=lambda b: sort_person(b.person))
    totals, caps = totals_and_limits([target])
    rows = []
    targets = {
        b.person_id: b
        for b in scoped_bookings()
        .options(db.selectinload(Booking.daily_allocations))
        .filter(Booking.engagement_id == eid, Booking.week_start == target)
        .all()
    }
    for b in sources:
        old = targets.get(b.person_id)
        snapshot = booking_state(b)
        total = round(totals.get((b.person_id, target), 0) + b.hours, 2)
        status = (
            'inactive'
            if not b.person.is_active
            else 'occupied'
            if old and (old.hours or old.daily_allocations)
            else 'copy'
        )
        rows.append(
            dict(
                pid=b.person_id,
                name=b.person.name,
                hours=b.hours,
                state=snapshot,
                target=booking_state(old),
                projected=total,
                capacity=caps.week(b.person_id, target),
                over=status == 'copy' and total > caps.week(b.person_id, target),
                status=status,
            )
        )
    return rows


@app.post('/api/engagement/<int:eid>/copy-week')
@plan_editor_required
def copy_engagement_week(eid):
    args = request.get_json(silent=True)
    try:
        source, target = (date.fromisoformat(args[key]) for key in ('source', 'target'))
        applying = args.get('preview_token') is not None
        if applying:
            lock_booking_writes()
        rows = copy_preview(eid, source, target)
        signer = URLSafeTimedSerializer(app.secret_key, salt='copy-week-v1')
        import hashlib

        proof = [
            current_user.id,
            ws_id(),
            eid,
            source.isoformat(),
            target.isoformat(),
            hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        ]
        if not applying:
            public = [
                {key: row[key] for key in ('name', 'hours', 'projected', 'capacity', 'over', 'status')} for row in rows
            ]
            return jsonify(success=True, rows=public, preview_token=signer.dumps(proof))
        if signer.loads(args['preview_token'], max_age=300) != proof:
            raise BadSignature('Preview changed')
        before = {}
        for row in rows:
            if row['status'] != 'copy':
                continue
            pid = row['pid']
            booking = booking_at(pid, eid, target)
            before[state_key(pid, eid, target)] = booking_state(booking)
            new = dict(row['state'])
            new['daily'] = [((date.fromisoformat(d) + (target - source)).isoformat(), h) for d, h in new['daily']]
            restore_booking_state(pid, eid, target, booking, new)
        token = remember_booking_change(before)
        db.session.commit()
        return jsonify(success=True, copied=len(before), undo_token=token)
    except BadSignature:
        db.session.rollback()
        return jsonify(success=False, error='Plan veya kapasite değişmiş. Önizlemeyi tekrar aç.'), 409
    except (KeyError, TypeError, ValueError, OverflowError):
        db.session.rollback()
        return jsonify(success=False, error='Planlama aralığından iki farklı hafta ve geçerli bir engagement seç.'), 400


@app.post('/api/booking/paste-weeks')
@plan_editor_required
def paste_booking_weeks():
    try:
        data = request.get_json(silent=True)
        lock_booking_writes()
        person, engagement, source = booking_context(data)
        raw = data['targets']
        if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
            raise ValueError('1–100 hedef hafta seç.')
        targets = sorted(set(date.fromisoformat(item) for item in raw))
        weeks = set(get_ws_weeks())
        if source not in weeks or any(w not in weeks for w in targets):
            raise ValueError('Kaynak ve hedefler planlama aralığında olmalı.')
        source_booking = booking_at(person.id, engagement.id, source)
        if not source_booking or source_booking.hours <= 0:
            raise ValueError('Kaynak haftada kopyalanacak saat yok.')
        days = [source + timedelta(days=i) for i in range(5)]
        snapshot = grid_day_snapshot(source_booking, days)
        if data['original'] != snapshot:
            db.session.rollback()
            return jsonify(success=False, error='Kaynak değişmiş. Haftayı yeniden kopyala.'), 409
        totals, caps = totals_and_limits(targets)
        before, skipped, over = {}, [], []
        for target in targets:
            booking = booking_at(person.id, engagement.id, target)
            if target == source or (booking and (booking.hours or booking.daily_allocations)):
                skipped.append(target.isoformat())
                continue
            before[state_key(person.id, engagement.id, target)] = booking_state(booking)
            state = dict(
                hours=snapshot['weekly'],
                color=booking.color if booking else 'green',
                note=source_booking.note,
                booking_type=source_booking.booking_type,
                daily=[
                    ((target + timedelta(days=i)).isoformat(), hours)
                    for i, hours in enumerate(snapshot['daily'])
                    if hours
                ],
            )
            restore_booking_state(person.id, engagement.id, target, booking, state)
            if (
                workload_color(totals.get((person.id, target), 0) + snapshot['weekly'], caps.week(person.id, target))
                == 'red'
            ):
                over.append(target.isoformat())
        undo_token = remember_booking_change(before)
        db.session.commit()
        return jsonify(
            success=True,
            pasted=[key[2] for key in before],
            skipped=skipped,
            over=over,
            undo_token=undo_token,
            snapshot=snapshot,
        )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(
            success=False, error=str(exc) if isinstance(exc, ValueError) else 'Geçersiz kopyalama isteği.'
        ), 400


@app.post('/api/booking/grid-days')
@plan_editor_required
def save_grid_days():
    try:
        lock_booking_writes()
        payload = request.get_json(silent=True)
        rows = payload['rows']
        if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise ValueError('Bir işlemde 1–100 satır kaydedilebilir.')
        seen = set()
        pending = []
        for row in rows:
            p, e, w = booking_context(row)
            if not 1900 <= w.year <= 2200 or (p.id, e.id, w) in seen:
                raise ValueError('Geçersiz veya yinelenen satır.')
            seen.add((p.id, e.id, w))
            values = row['daily']
            if not isinstance(values, list) or len(values) != 5:
                raise ValueError('Beş iş günü için saat girin.')
            hours = [checked_hours(v, 24) for v in values]
            days = [w + timedelta(days=i) for i in range(5)]
            b = (
                scoped_bookings()
                .filter(Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start == w)
                .first()
            )
            require_visible_booking(b, row)
            current = grid_day_snapshot(b, days)
            if row['original'] != current:
                db.session.rollback()
                return jsonify(success=False, error='Bu satır değişmiş. Sayfayı yenileyip tekrar deneyin.'), 409
            # Existing unallocated weekly hours are used before extra booking is added.
            old_assigned = round(sum(current['daily']), 2)
            assigned = round(sum(hours), 2)
            unallocated = max(0, round(current['weekly'] - old_assigned, 2))
            remaining = max(0, round(unallocated - max(0, assigned - old_assigned), 2))
            weekly = checked_hours(round(assigned + remaining, 2))
            meta = booking_metadata(row, b)
            if 'original_meta' in row and row['original_meta'] != booking_metadata({}, b):
                db.session.rollback()
                return jsonify(
                    success=False, error='Booking tipi veya not değişmiş. Sayfayı yenileyip tekrar dene.'
                ), 409
            pending.append((b, p, e, w, days, hours, weekly, meta))
        before = {state_key(p.id, e.id, w): booking_state(b) for b, p, e, w, _, _, _, _ in pending}
        for b, p, e, w, days, hours, weekly, meta in pending:
            if b is None:
                if not weekly:
                    continue
                b = Booking(person_id=p.id, engagement_id=e.id, week_start=w, hours=weekly)
                db.session.add(b)
            else:
                b.hours = weekly
            b.booking_type, b.note = meta['booking_type'], meta['note']
            existing = {a.day: a for a in b.daily_allocations}
            for d, h in zip(days, hours):
                if d in existing and h:
                    existing[d].hours = h
                elif d in existing:
                    b.daily_allocations.remove(existing[d])
                elif h:
                    b.daily_allocations.append(DailyAllocation(day=d, hours=h))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(
        success=True,
        undo_token=undo_token,
        saved=[
            dict(person_id=p.id, engagement_id=e.id, week_start=w.isoformat(), weekly=weekly, daily=hours, **meta)
            for _, p, e, w, _, hours, weekly, meta in pending
        ],
    )


@app.post('/api/booking/daily')
@plan_editor_required
def save_daily_allocation():
    try:
        lock_booking_writes()
        data = request.get_json()
        p, e, w = booking_context(data)
        values = data['hours']
        if not isinstance(values, list) or len(values) != 5:
            raise ValueError('Beş iş günü için saat girin.')
        hours = [checked_hours(v, 24) for v in values]
        b = (
            scoped_bookings()
            .filter(Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start == w)
            .first()
        )
        if not b or b.hours <= 0:
            raise ValueError('Önce haftalık booking girin.')
        seen = data.get('expected')
        if seen is not None:
            now = grid_day_snapshot(b, [w + timedelta(days=i) for i in range(5)])
            if not isinstance(seen, dict) or not isinstance(seen.get('daily'), list) or len(seen['daily']) != 5:
                raise ValueError('Geçersiz booking karşılaştırması.')
            was = checked_hours(seen.get('weekly', 0))
            if was != round(now['weekly'], 2) or [checked_hours(v, 24) for v in seen['daily']] != [
                round(h, 2) for h in now['daily']
            ]:
                raise_stale(p, e, w, was, now['weekly'])
        total = round(sum(hours), 2)
        if total > round(b.hours, 2) and data.get('raise_weekly') is not True:
            raise ValueError('Günlerin toplamı haftalık booking’i aşamaz.')
        days = [w + timedelta(days=i) for i in range(5)]
        before = {state_key(p.id, e.id, w): booking_state(b)}
        # Only after the person agreed to it: the week grows to what its days need.
        b.hours = max(b.hours, checked_hours(total))
        existing = {item.day: item for item in b.daily_allocations}
        for d, h in zip(days, hours):
            if d in existing:
                if h:
                    existing[d].hours = h
                else:
                    b.daily_allocations.remove(existing[d])
            elif h:
                b.daily_allocations.append(DailyAllocation(day=d, hours=h))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


def write_booking_batch(items):
    try:
        lock_booking_writes()
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError('1–100 booking satırı girin.')
        validated = []
        seen = set()
        for data in items:
            p, e, w = booking_context(data)
            key = (p.id, e.id, w)
            if key in seen:
                raise ValueError('Aynı booking iki kez gönderilemez.')
            seen.add(key)
            hours = checked_hours(data['hours'])
            b = Booking.query.filter_by(person_id=p.id, engagement_id=e.id, week_start=w).first()
            require_visible_booking(b, data)
            check_expected_booking(data, b, p, e, w)
            if b and round(sum(a.hours for a in b.daily_allocations) - hours, 2) > 0:
                raise ValueError(f'{w:%d/%m/%Y}: Önce Ekip Planı ekranından günlük dağılımı azaltın.')
            validated.append((b, p, e, w, hours, booking_metadata(data, b)))
        before = {state_key(p.id, e.id, w): booking_state(b) for b, p, e, w, _, _ in validated}
        for b, p, e, w, hours, meta in validated:
            if b:
                b.hours = hours  # Keep zero-hour rows so the person stays in the engagement grid.
                b.booking_type, b.note = meta['booking_type'], meta['note']
            elif hours:
                db.session.add(Booking(person_id=p.id, engagement_id=e.id, week_start=w, hours=hours, **meta))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


@app.post('/api/booking')
@plan_editor_required
def save_booking():
    return write_booking_batch([request.get_json(silent=True)])


@app.post('/api/booking/bulk')
@plan_editor_required
def bulk_save_booking():
    data = request.get_json(silent=True)
    return write_booking_batch(data.get('bookings') if isinstance(data, dict) else None)


def spread_over_week(hours, week, limits, sequential):
    """Splits weekly hours over Monday-Friday in hundredths, or returns None when a day cannot hold its share. Days off
    stay empty."""
    cents = round(hours * 100)
    if sequential:
        parts = []
        for limit in limits:
            part = min(cents, 2400, round(limit * 100))
            parts.append(part)
            cents -= part
        if cents:
            return None
    else:
        parts, used = [0] * 5, [i for i in range(5) if limits[i] > 0] or list(range(5))
        for n, i in enumerate(used):
            parts[i] = cents // len(used) + (n < cents % len(used))
        if max(parts) > 2400:
            return None
    return [((week + timedelta(days=i)).isoformat(), part / 100) for i, part in enumerate(parts) if part]


OVERBOOKED = 'Burada overbooking var: saatler, kişinin o haftaki diğer işleriyle birlikte günlük kapasiteye sığmıyor. Dağılımı elle ayarlaman önerilir.'


def free_days(caps, pid, eid, week, planned=()):
    """Capacity per day that the other bookings of this person leave free. planned replaces the saved days of bookings
    in the same request."""
    planned = dict(planned)
    used = {}
    for other, day, hours in (
        db.session.query(Booking.engagement_id, DailyAllocation.day, DailyAllocation.hours)
        .join(DailyAllocation, DailyAllocation.booking_id == Booking.id)
        .filter(Booking.person_id == pid, Booking.week_start == week, Booking.engagement_id != eid)
    ):
        if other not in planned:
            used[day] = used.get(day, 0) + hours
    for other, daily in planned.items():
        for day, hours in daily if other != eid else ():
            used[date.fromisoformat(day)] = used.get(date.fromisoformat(day), 0) + hours
    return [round(max(0, cap - used.get(week + timedelta(days=i), 0)), 2) for i, cap in enumerate(caps.days(pid, week))]


@app.post('/api/booking/action')
@plan_editor_required
def booking_action():
    """Deletes bookings or spreads their hours over the days; one call is one undo step."""
    try:
        lock_booking_writes()
        data = request.get_json(silent=True)
        action, rows = data['action'], data['bookings']
        if action not in BOOKING_ACTIONS or not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise ValueError('1–100 booking seç.')
        seen, writes, skipped, planned = set(), [], [], {}
        caps = Capacity(sorted({date.fromisoformat(row['week_start']) for row in rows}))
        for row in rows:
            p, e, w = booking_context(row)
            if (p.id, e.id, w) in seen:
                raise ValueError('Aynı booking iki kez gönderilemez.')
            seen.add((p.id, e.id, w))
            b = booking_at(p.id, e.id, w)
            require_visible_booking(b, row)
            check_expected_booking(row, b, p, e, w)
            if b is None or b.hours <= 0:
                raise ValueError(f'{w:%d/%m/%Y} haftasında booking yok.')
            if action == 'delete':
                # The empty row keeps the person in the engagement grid, as clearing the hours does.
                state = dict(booking_state(b), hours=0.0, note=None, booking_type='final', block_start=False, daily=[])
            else:
                hours = checked_hours(row['hours']) if 'hours' in row else b.hours
                days = (
                    free_days(caps, p.id, e.id, w, planned.get((p.id, w), {}).items())
                    if action == 'sequential'
                    else caps.days(p.id, w)
                )
                daily = spread_over_week(hours, w, days, action == 'sequential') if hours else None
                if daily is None:
                    skipped.append(grid_day(w))
                    continue
                planned.setdefault((p.id, w), {})[e.id] = daily
                state = dict(booking_state(b), hours=hours, daily=daily, **booking_metadata(row, b))
            writes.append((p.id, e.id, w, b, state))
        if not writes:
            raise ValueError(
                OVERBOOKED if action == 'sequential' else 'Dağıtılacak saat yok veya günde 24 saati aşıyor.'
            )
        before = {state_key(pid, eid, w): booking_state(b) for pid, eid, w, b, _ in writes}
        for write in writes:
            restore_booking_state(*write)
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
    return jsonify(success=True, undo_token=undo_token, done=len(writes), skipped=skipped)
