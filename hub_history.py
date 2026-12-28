"""Who changed what on the tasks of a Hub group, and when. Everyone who may open the group may read it."""

from datetime import date, datetime, timedelta, timezone

from flask import jsonify, redirect, render_template, request
from flask_login import current_user, login_required

from database import db
from hub import can_manage, group_or_404, group_url, hub
from models import HUB_PRIORITIES, HUB_ROLES, Engagement, HubTaskLog, Person

PAGE = 50


def number(hours):
    return f'{hours:g}'.replace('.', ',')


def facts(group, task):
    """Everything about a task that a person can change, in words: {label: text}. Compared before and after a change."""
    people = {
        pid: name
        for pid, name in db.session.query(Person.id, Person.name).filter(
            Person.id.in_([p for p in (task.preparer_id, task.reviewer_id) if p])
        )
    }
    statuses, tags = {s.id: s.name for s in group.statuses}, {t.id: t.name for t in group.tags}
    day = lambda value: f'{value:%d/%m/%Y}' if value else '—'
    return {
        'Ad': task.name,
        'Durum': statuses.get(task.status_id, 'Durum yok'),
        'Preparer': people.get(task.preparer_id, 'Boş'),
        'Reviewer': people.get(task.reviewer_id, 'Boş'),
        'Budget': f'{number(task.budget)} sa',
        'Başlangıç': day(task.start),
        'Bitiş': day(task.end),
        'Öncelik': HUB_PRIORITIES.get(task.priority, 'Normal'),
        'Etiketler': ', '.join(sorted(tags[row.tag_id] for row in task.tags if row.tag_id in tags)) or 'Yok',
    }


def differences(before, after):
    return ' · '.join(f'{label}: {before[label]} → {text}' for label, text in after.items() if before[label] != text)


def hours_text(role, measure, changes):
    """changes: [(kind, day, old, new)]; long lists end in a count."""
    shown = [
        f'{day:%d/%m/%Y}{" haftası" if kind == "week" else ""} {number(old)} → {number(new)} sa'
        for kind, day, old, new in changes
    ]
    return (
        f'{HUB_ROLES[role]} {"budget" if measure == "budget" else "actual"}: '
        + ', '.join(shown[:4])
        + (f' ve {len(shown) - 4} değişiklik daha' if len(shown) > 4 else '')
    )


def log(group, task, action, text=''):
    """Joins the transaction of the change itself, so a change that fails leaves no trace here."""
    group.task_logs.append(
        HubTaskLog(
            task_id=task.id,
            task_name=task.name,
            engagement_id=task.engagement_id,
            user_id=current_user.id,
            user_name=current_user.display_name,
            action=action,
            text=text[:1000],
        )
    )


def row_data(row, names):
    when = row.created_at.replace(tzinfo=timezone.utc).astimezone()
    return dict(
        when=f'{when:%d/%m/%Y %H:%M}',
        user=row.user_name,
        action=row.action,
        text=row.text,
        task=row.task_name,
        engagement=names.get(row.engagement_id, 'Silinmiş engagement'),
    )


def rows_of(query, page=1):
    rows = query.order_by(HubTaskLog.id.desc()).offset((page - 1) * PAGE).limit(PAGE + 1).all()
    names = dict(
        db.session.query(Engagement.id, Engagement.name).filter(Engagement.id.in_({row.engagement_id for row in rows}))
    )
    return [row_data(row, names) for row in rows[:PAGE]], len(rows) > PAGE


@hub.get('/api/group/<int:gid>/task/<int:tid>/history')
@login_required
def task_history(gid, tid):
    group_or_404(gid)
    rows, more = rows_of(HubTaskLog.query.filter_by(group_id=gid, task_id=tid))
    return jsonify(success=True, rows=rows, more=more)


@hub.get('/group/<int:gid>/history')
@login_required
def history_page(gid):
    group = group_or_404(gid)
    if group.kind != 'tasks':
        return redirect(group_url(group))
    query, args = HubTaskLog.query.filter_by(group_id=gid), request.args
    q, user, page = args.get('q', '').strip()[:100], args.get('user', type=int), max(1, args.get('page', 1, type=int))
    if q:
        like = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(
            db.or_(
                HubTaskLog.task_name.ilike(like, escape='\\'),
                HubTaskLog.text.ilike(like, escape='\\'),
                HubTaskLog.engagement_id.in_(db.select(Engagement.id).where(Engagement.name.ilike(like, escape='\\'))),
            )
        )
    if user:
        query = query.filter(HubTaskLog.user_id == user)
    span = {}
    for key in ('from', 'to'):
        try:
            span[key] = date.fromisoformat(args.get(key, ''))
        except ValueError:
            span[key] = None
    # Days are the person's own; the rows are kept in UTC.
    utc = lambda day: (
        datetime.combine(day, datetime.min.time()).astimezone().astimezone(timezone.utc).replace(tzinfo=None)
    )
    if span['from']:
        query = query.filter(HubTaskLog.created_at >= utc(span['from']))
    if span['to']:
        query = query.filter(HubTaskLog.created_at < utc(span['to'] + timedelta(days=1)))
    rows, more = rows_of(query, page)
    users = (
        db.session.query(HubTaskLog.user_id, db.func.max(HubTaskLog.user_name))
        .filter(HubTaskLog.group_id == gid, HubTaskLog.user_id.isnot(None))
        .group_by(HubTaskLog.user_id)
        .order_by(db.func.max(HubTaskLog.user_name))
        .all()
    )
    return render_template(
        'hub/history.html',
        group=group,
        manage=can_manage(group),
        sub=None,
        rows=rows,
        more=more,
        page=page,
        q=q,
        user=user,
        span=span,
        users=users,
        keep={key: value for key, value in args.items() if key != 'page' and value},
    )
