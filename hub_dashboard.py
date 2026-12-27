"""The dashboard of a Hub group with tasks: budget, deadlines and load, in the look of the plan's dashboard."""

from datetime import date, timedelta

from flask import redirect, render_template, request
from flask_login import login_required

from access import DASHBOARD_RANGES, get_ws_weeks, turkish_sort_key
from capacity import Capacity
from database import db
from hub import can_manage, group_or_404, group_url, hub
from hub_tasks import hub_hours, monday
from models import HUB_ROLES, HubTask

MONTHS = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
CHART_LABELS = {'preparer': 'Preparer', 'reviewer': 'Reviewer'}


def ratio(part, whole):
    return round(100 * part / whole, 1) if whole else 0


def task_sum(task, measure):
    return sum(getattr(row, measure) for row in [*task.hours, *task.loose])


@hub.get('/group/<int:gid>/dashboard')
@login_required
def dashboard(gid):
    group = group_or_404(gid)
    if group.kind != 'tasks':
        return redirect(group_url(group))
    today = date.today()
    period = request.args.get('range', '13')
    period = period if period in DASHBOARD_RANGES else '13'
    sub = next((s for s in group.subs if s.id == request.args.get('sub', type=int)), None)
    plan = get_ws_weeks()
    weeks = (
        (plan if period == 'all' else [w for w in plan if w >= monday(today)][: int(period)])
        or plan[-13:]
        or [monday(today)]
    )
    jobs = {link.engagement_id: link.engagement for link in group.engagements}
    if sub:
        jobs = {eid: job for eid, job in jobs.items() if any(link.engagement_id == eid for link in sub.engagements)}
    outcomes, names = {s.id: s.outcome for s in group.statuses}, {m.person_id: m.person for m in group.members}
    all_tasks = (
        HubTask.query.options(db.selectinload(HubTask.hours), db.selectinload(HubTask.loose))
        .filter_by(group_id=gid)
        .all()
    )
    tasks = [t for t in all_tasks if t.engagement_id in jobs and outcomes.get(t.status_id) != 'cancelled']
    is_open = lambda t: not outcomes.get(t.status_id)
    written, spent = {t.id: task_sum(t, 'budget') for t in tasks}, {t.id: task_sum(t, 'actual') for t in tasks}
    person = lambda pid: names[pid].name if pid in names else ''

    # Hours of this group's tasks per week and role; the capacity line is that of the people shown.
    people = [
        p
        for p in names.values()
        if p.is_active
        and (
            not sub
            or any(link.person_id == p.id for link in sub.people)
            or any(p.id in (t.preparer_id, t.reviewer_id) for t in tasks)
        )
    ]
    caps = Capacity(weeks)
    chart = {w: dict.fromkeys(HUB_ROLES, 0) for w in weeks}
    for task in tasks:
        for row in task.hours:
            if monday(row.day) in chart:
                chart[monday(row.day)][row.role] += row.budget
        for row in task.loose:
            if row.week in chart:
                chart[row.week][row.role] += row.budget
    weekly = [
        dict(
            week=w.isoformat(),
            label=f'{w.day} {MONTHS[w.month - 1]}',
            full=f'{w:%d/%m/%Y} haftası',
            cap=round(sum(caps.week(p.id, w) for p in people)),
            **{role: round(h, 1) for role, h in chart[w].items()},
        )
        for w in weeks
    ]

    # How busy people are counts all their Hub groups, as in the task table.
    load = {}
    for pid, _, day, hours in hub_hours({p.id for p in people}, weeks[0], weeks[-1] + timedelta(days=6)):
        load[(pid, monday(day))] = load.get((pid, monday(day)), 0) + hours
    busy = []
    for p in people:
        values = [(load.get((p.id, w), 0), caps.week(p.id, w)) for w in weeks]
        busy.append(
            dict(
                id=p.id,
                name=p.name,
                title=p.title,
                hours=sum(h for h, _ in values),
                cap=caps.total(p.id),
                over=round(sum(max(0, h - c) for h, c in values)),
                weeks=sum(round(h - c, 2) > 0 for h, c in values),
                free=round(sum(max(0, c - h) for h, c in values)),
            )
        )
    bands = [
        ('Boşta', lambda r: r == 0),
        ('%50’nin altında', lambda r: 0 < r < 0.5),
        ('%50–85', lambda r: 0.5 <= r < 0.85),
        ('%85–100', lambda r: 0.85 <= r <= 1.00001),
        ('%100’ün üstünde', lambda r: r > 1.00001),
    ]
    spread = [
        dict(name=name, value=sum(test(b['hours'] / b['cap'] if b['cap'] else 2 * bool(b['hours'])) for b in busy))
        for name, test in bands
    ]
    by = lambda key: [
        dict(b, value=b[key])
        for b in sorted(busy, key=lambda b: (-b[key], turkish_sort_key(b['name'])))[:6]
        if b[key] > 0
    ]

    statuses = [
        dict(name=s.name, color=s.color, value=sum(t.status_id == s.id for t in tasks))
        for s in group.statuses
        if s.outcome != 'cancelled'
    ]
    if none := sum(t.status_id not in outcomes for t in tasks):
        statuses.append(dict(name='Durum yok', color='#8a8a8a', value=none))
    rows = []
    for eid, job in sorted(jobs.items(), key=lambda item: turkish_sort_key(item[1].name)):
        inside = [t for t in tasks if t.engagement_id == eid]
        if inside:
            budget, used, actual = (
                round(sum(values), 2)
                for values in (
                    (t.budget for t in inside),
                    (written[t.id] for t in inside),
                    (spent[t.id] for t in inside),
                )
            )
            rows.append(
                dict(
                    name=job.name,
                    client=job.client,
                    tasks=len(inside),
                    done=sum(not is_open(t) for t in inside),
                    budget=budget,
                    used=used,
                    actual=actual,
                    share=ratio(used, budget),
                )
            )
    late = sorted((t for t in tasks if is_open(t) and t.end and t.end < today), key=lambda t: t.end)
    sunday = monday(today) + timedelta(days=6)
    due = [t for t in tasks if is_open(t) and t.end and today <= t.end <= sunday]
    listed = lambda items: [
        dict(
            name=t.name,
            job=jobs[t.engagement_id].name,
            who=person(t.preparer_id) or 'Preparer yok',
            end=t.end,
            days=(today - t.end).days,
        )
        for t in items[:8]
    ]
    budget, used, actual = (
        round(sum(t.budget for t in tasks), 2),
        round(sum(written.values()), 2),
        round(sum(spent.values()), 2),
    )
    peak = max(weekly, key=lambda w: ratio(w['preparer'] + w['reviewer'], w['cap']))
    headline = dict(
        budget=budget,
        used=used,
        actual=actual,
        share=ratio(used, budget),
        spent=ratio(actual, budget),
        tasks=len(tasks),
        open=sum(map(is_open, tasks)),
        late=len(late),
        due=len(due),
        over=sum(bool(t.budget) and written[t.id] > t.budget + 0.001 for t in tasks),
        over_hours=round(sum(max(0, written[t.id] - t.budget) for t in tasks if t.budget), 2),
        nobody=sum(is_open(t) and not t.preparer_id for t in tasks),
        people=len(people),
        peak=dict(label=peak['full'], value=ratio(peak['preparer'] + peak['reviewer'], peak['cap'])),
    )
    return render_template(
        'hub/dashboard.html',
        group=group,
        manage=can_manage(group),
        sub=None,
        chosen=sub,
        ranges=DASHBOARD_RANGES,
        period=period,
        period_weeks=weeks,
        h=headline,
        statuses=statuses,
        jobs=rows,
        late=listed(late),
        due=listed(sorted(due, key=lambda t: t.end)),
        most_over=by('over'),
        most_free=by('free'),
        actual_used='actual' in group.get_fields(),
        exec_data=dict(weekly=weekly, spread=spread, types=CHART_LABELS, kinds=list(CHART_LABELS)),
    )
