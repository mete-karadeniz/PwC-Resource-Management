"""Reads and checks the booking a request talks about, before anything is written."""

from datetime import date

from flask_login import current_user

from access import visible_engagements, ws_id
from bookings import BOOKING_TYPES, StaleBooking, checked_hours
from models import BookingAudit, Person


def require_visible_booking(booking, payload):
    kinds = payload.get('visible_types')
    if kinds is None:
        return
    if (
        not isinstance(kinds, list)
        or len(kinds) > 3
        or any(not isinstance(k, str) or k not in BOOKING_TYPES for k in kinds)
    ):
        raise ValueError('Geçersiz görünüm filtresi.')
    if booking and booking.hours > 0 and booking.booking_type not in kinds:
        raise ValueError('Bu hücrede filtreyle gizlenmiş bir booking var. Tipini görünür yapıp tekrar dene.')


def booking_context(data):
    pid, eid = int(data['person_id']), int(data['engagement_id'])
    p = Person.query.filter_by(id=pid, workspace_id=ws_id(), is_active=True).first()
    e = visible_engagements().filter_by(id=eid).first()
    w = date.fromisoformat(data['week_start'])
    if not p or not e:
        raise ValueError('Aktif kişi veya engagement bulunamadı.')
    if w.weekday() != 0:
        raise ValueError('Hafta Pazartesi başlamalı.')
    return p, e, w


def day_limits(caps, week):
    """What an opened week needs to know: everyone's hours per day, the holidays, and the people for whom it is
    different."""
    return dict(
        capacities=caps.days(None, week),
        off=caps.holidays(week),
        own={pid: caps.days(pid, week) for pid in caps.special},
    )


def grid_day_snapshot(b, days):
    by_day = {a.day: a.hours for a in b.daily_allocations} if b else {}
    return dict(weekly=b.hours if b else 0, daily=[by_day.get(d, 0) for d in days])


def booking_metadata(payload, booking):
    kind = payload.get('booking_type', booking.booking_type if booking else 'final')
    note = payload.get('note', booking.note if booking else None)
    if not isinstance(kind, str) or kind not in BOOKING_TYPES:
        raise ValueError('Geçersiz booking tipi.')
    if note is not None and (not isinstance(note, str) or len(note) > 200):
        raise ValueError('Booking notu en fazla 200 karakter olabilir.')
    return dict(booking_type=kind, note=note.strip() or None if note is not None else None)


def raise_stale(p, e, w, old, new):
    last = (
        BookingAudit.query.filter_by(workspace_id=ws_id(), person_id=p.id, engagement_id=e.id, week_start=w)
        .order_by(BookingAudit.id.desc())
        .first()
    )
    who = last.user_name if last and last.user_id != current_user.id else 'Başka bir pencere'
    change = f'saati {old:g} → {new:g} yaptı' if old != new else 'bu booking’i değiştirdi'
    raise StaleBooking(f'{p.name} · {w:%d/%m/%Y}: {who} sen bakarken {change}. Hiçbir şeyin üzerine yazılmadı.')


def check_expected_booking(payload, booking, p, e, w):
    # Optional, so older pages and scripts that do not send it keep working.
    seen = payload.get('expected')
    if seen is None:
        return
    if not isinstance(seen, dict):
        raise ValueError('Geçersiz booking karşılaştırması.')
    old, now = checked_hours(seen.get('hours', 0)), round(booking.hours, 2) if booking else 0
    same = old == now and (
        not now
        or (
            seen.get('booking_type', 'final') == booking.booking_type
            and (seen.get('note') or None) == (booking.note or None)
        )
    )
    if not same:
        raise_stale(p, e, w, old, now)
