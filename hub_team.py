"""The team table of a Hub group with tasks: the hours of every member from this week on, in one grid.

Hub hours (tasks, and groups that work like the plan) and bookings of the plan are kept apart: a job is often booked in
the plan and divided into tasks in the Hub, so adding the two would count the same hours twice.
"""

from datetime import date, timedelta

from flask import jsonify, redirect, render_template
from flask_login import login_required

from access import get_ws_weeks, turkish_sort_key, ws_id
from capacity import Capacity
from database import db
from hub import can_manage, group_or_404, group_url, hub
from hub_tasks import monday, plan_groups, tidy
from models import HUB_ROLES, Booking, HubGroup, HubHours, HubStatus, HubTask, HubWeekHours


@hub.get('/group/<int:gid>/team')
@login_required
def team_page(gid):
    group = group_or_404(gid)
    if group.kind != 'tasks':
        return redirect(group_url(group))
    return render_template(
        'hub/table.html', group=group, manage=can_manage(group), sub=None, my_page=False, team_page=True
    )


def task_hours(people, first, last):
    """(person, role, task, day, week, hours): hours are on a day or, when not divided yet, on a week. Cancelled tasks
    do not count."""
    for role in HUB_ROLES if people else ():
        person = getattr(HubTask, f'{role}_id')
        for model, start in ((HubHours, HubHours.day), (HubWeekHours, HubWeekHours.week)):
            rows = (
                db.session.query(person, HubTask, start, model.budget)
                .join(model, model.task_id == HubTask.id)
                .join(HubGroup, HubGroup.id == HubTask.group_id)
                .outerjoin(HubStatus, HubStatus.id == HubTask.status_id)
                .filter(
                    HubGroup.workspace_id == ws_id(),
                    model.role == role,
                    start.between(first, last),
                    model.budget > 0,
                    person.in_(people),
                    db.or_(HubStatus.id.is_(None), HubStatus.outcome != 'cancelled'),
                )
            )
            for pid, task, day, hours in rows:
                yield (pid, role, task, day, None, hours) if model is HubHours else (pid, role, task, None, day, hours)


@hub.get('/api/group/<int:gid>/team')
@login_required
def team_table(gid):
    """Every member with one line per task or job. The names of jobs outside the group are not told, only their
    hours."""
    group = group_or_404(gid)
    today = date.today()
    start = monday(today)
    weeks = [w for w in get_ws_weeks() if w >= start] or [start + timedelta(weeks=i) for i in range(13)]
    first, last = weeks[0], weeks[-1] + timedelta(days=6)
    names = {m.person_id: m.person for m in group.members}
    jobs = {link.engagement_id: link.engagement.name for link in group.engagements}
    lines = {pid: {} for pid in names}

    def add(pid, source, key, day, week, hours, **about):
        line = lines[pid].setdefault(
            (source, key), dict(dict(engagement=None, job='', role=''), source=source, days={}, loose={}, **about)
        )
        into, when = (line['days'], day) if day else (line['loose'], week)
        into[when.isoformat()] = into.get(when.isoformat(), 0) + hours

    for pid, role, task, day, week, hours in task_hours(set(names), first, last):
        if task.group_id == gid:
            add(
                pid,
                'hub',
                (task.id, role),
                day,
                week,
                hours,
                name=task.name,
                engagement=task.engagement_id,
                job=jobs.get(task.engagement_id, ''),
                role=HUB_ROLES[role],
            )
        else:
            add(pid, 'hub', 'other', day, week, hours, name='Diğer gruplar')
    bookings = (
        Booking.query.execution_options(every_space=True)
        .options(db.selectinload(Booking.daily_allocations))
        .filter(
            Booking.space_id.in_([0, *plan_groups(group)]),
            Booking.person_id.in_(names),
            Booking.week_start.between(first, last),
            Booking.hours > 0,
        )
    )
    for b in bookings:
        inside = not b.space_id and b.engagement_id in jobs
        source, key = ('hub' if b.space_id else 'plan'), (b.engagement_id if inside else 'other')
        about = (
            dict(name=jobs[key], engagement=key)
            if inside
            else dict(name='Diğer gruplar' if b.space_id else 'Plandaki diğer işler')
        )
        placed = [(row.day, row.hours) for row in b.daily_allocations if row.hours > 0]
        for day, hours in placed:
            add(b.person_id, source, key, day, None, hours, **about)
        if (rest := round(b.hours - sum(hours for _, hours in placed), 2)) > 0:
            add(b.person_id, source, key, None, b.week_start, rest, **about)

    def listed(pid):
        # Named work first, the sum of everything else last.
        rows = sorted(
            lines[pid].items(),
            key=lambda item: (
                item[0][1] == 'other',
                turkish_sort_key(item[1]['job']),
                turkish_sort_key(item[1]['name']),
                item[1]['role'],
            ),
        )
        return [dict(line, days=tidy(line['days']), loose=tidy(line['loose'])) for _, line in rows]

    return jsonify(
        success=True,
        layout='team',
        fields=[],
        manage=can_manage(group),
        today=today.isoformat(),
        capacity=Capacity(weeks).script(names),
        weeks=[w.isoformat() for w in weeks],
        subs=[dict(id=s.id, name=s.name, color=s.color, icon=s.icon) for s in group.subs],
        jobs=[dict(id=eid, name=name) for eid, name in jobs.items()],
        members=[
            dict(
                id=p.id,
                name=p.name,
                title=p.title,
                subs=[sub.id for sub in group.subs if any(link.person_id == p.id for link in sub.people)],
                lines=listed(p.id),
            )
            for p in sorted(names.values(), key=lambda p: (turkish_sort_key(p.name), p.id))
            if p.is_active or lines[p.id]
        ],
    )
