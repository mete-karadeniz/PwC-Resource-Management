"""Who changed which booking, and when."""

import json
from datetime import date, datetime, timedelta, timezone

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from access import visible_engagements, ws_id
from bookings import BOOKING_TYPES
from core import app
from database import db
from models import BookingAudit, Engagement, User
from space import space_id


def audit_summary(before, after):
    """One readable line for a single booking change."""
    if before and 'deleted' in before:
        return f"{before['deleted']} booking · {before['hours']:g} sa ile birlikte silindi"
    if before is None and after is None:
        return 'Saatsiz eklendi'
    old, new = (before or {}).get('hours', 0), (after or {}).get('hours', 0)
    if not old and not new:
        return 'Saatsiz satır değişti'
    if not old:
        parts = [f'{new:g} sa eklendi']
    elif not new:
        parts = [f'{old:g} sa silindi']
    else:
        parts = [f'{old:g} → {new:g} sa'] if old != new else []
        if before.get('booking_type') != after.get('booking_type'):
            parts.append(' → '.join(BOOKING_TYPES.get(s.get('booking_type'), '?') for s in (before, after)))
        if (before.get('note') or '') != (after.get('note') or ''):
            parts.append('not değişti')
        if before.get('daily') != after.get('daily'):
            parts.append('günlük dağılım değişti')
        if before.get('block_start', False) != after.get('block_start', False):
            parts.append('blok sınırı değişti')
    return ' · '.join(parts) or 'değişiklik yok'


@app.route('/history')
@login_required
def booking_history():
    if not current_user.can_edit_plan():
        flash('Bu sayfa için Resourcer veya Admin yetkisi gerekli.', 'error')
        return redirect(url_for('merge'))
    q, user = request.args.get('q', '').strip(), request.args.get('user', type=int)
    page, size = max(1, min(request.args.get('page', 1, type=int), 100000)), 50
    query = BookingAudit.query.filter_by(workspace_id=ws_id())
    if current_user.has_limited_view():
        query = query.filter(BookingAudit.engagement_id.in_(visible_engagements().with_entities(Engagement.id)))
    if q:
        like = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(
            db.or_(
                BookingAudit.person_name.ilike(like, escape='\\'), BookingAudit.engagement_name.ilike(like, escape='\\')
            )
        )
    if user:
        query = query.filter(BookingAudit.user_id == user)
    day = {}
    for name in ('from', 'to'):
        try:
            day[name] = date.fromisoformat(request.args.get(name, ''))
        except ValueError:
            day[name] = None
    # Dates are typed in local time and stored in UTC.
    utc = lambda d: datetime(d.year, d.month, d.day).astimezone(timezone.utc).replace(tzinfo=None)
    if day['from']:
        query = query.filter(BookingAudit.created_at >= utc(day['from']))
    if day['to']:
        query = query.filter(BookingAudit.created_at < utc(day['to'] + timedelta(days=1)))
    batches = [
        batch
        for batch, _ in query.with_entities(BookingAudit.batch, db.func.max(BookingAudit.id))
        .group_by(BookingAudit.batch)
        .order_by(db.func.max(BookingAudit.id).desc())
        .offset((page - 1) * size)
        .limit(size + 1)
    ]
    more, batches = len(batches) > size, batches[:size]
    grouped = {batch: [] for batch in batches}
    if batches:
        for row in query.filter(BookingAudit.batch.in_(batches)).order_by(BookingAudit.id):
            before, after = (json.loads(raw) if raw else None for raw in (row.before, row.after))
            grouped[row.batch].append(dict(row=row, text=audit_summary(before, after)))
    entries = []
    for items in grouped.values():
        first = items[0]['row']
        unique = lambda key: list(dict.fromkeys(getattr(i['row'], key) for i in items if getattr(i['row'], key)))
        entries.append(
            dict(
                first=first,
                when=first.created_at.replace(tzinfo=timezone.utc).astimezone(),
                rows=items,
                people=unique('person_name'),
                engagements=unique('engagement_name'),
                texts=list(dict.fromkeys(i['text'] for i in items)),
            )
        )
    users = User.query.filter_by(workspace_id=ws_id())
    if space_id():
        users = users.filter(User.id.in_([uid for (uid,) in db.session.query(BookingAudit.user_id).distinct()]))
    users = users.order_by(User.display_name).all()
    keep = {key: value for key, value in request.args.items() if key != 'page' and value}
    return render_template(
        'history.html', entries=entries, users=users, q=q, user=user, day=day, page=page, more=more, keep=keep
    )
