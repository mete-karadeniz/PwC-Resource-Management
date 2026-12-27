"""Budget / actual raporu of a Hub group with tasks, for its managers: what goes over its hours, and which work always
does."""

from flask import redirect, render_template
from flask_login import login_required

from access import turkish_sort_key
from database import db
from features import need_feature
from hub import can_manage, group_or_404, group_url, hub
from models import HUB_ROLES, HubTask


def used(budget, hours):
    return round(100 * hours / budget) if budget else None


@hub.get('/group/<int:gid>/report')
@login_required
def report_page(gid):
    group = group_or_404(gid)
    need_feature('task_report')
    if group.kind != 'tasks':
        return redirect(group_url(group))
    if not can_manage(group):
        return redirect(group_url(group))
    outcomes, names = {s.id: s.outcome for s in group.statuses}, {m.person_id: m.person.name for m in group.members}
    jobs, actual_used = (
        {link.engagement_id: link.engagement for link in group.engagements},
        'actual' in group.get_fields(),
    )
    tasks = []
    for t in HubTask.query.options(db.selectinload(HubTask.hours), db.selectinload(HubTask.loose)).filter_by(
        group_id=gid
    ):
        if outcomes.get(t.status_id) == 'cancelled' or t.engagement_id not in jobs:
            continue
        rows = [*t.hours, *t.loose]
        by_role = {
            role: dict(
                planned=sum(r.budget for r in rows if r.role == role),
                actual=sum(r.actual for r in rows if r.role == role),
            )
            for role in HUB_ROLES
        }
        planned, actual = (round(sum(part[key] for part in by_role.values()), 2) for key in ('planned', 'actual'))
        tasks.append(
            dict(
                task=t,
                name=t.name,
                job=jobs[t.engagement_id].name,
                budget=t.budget,
                planned=planned,
                actual=actual,
                by_role=by_role,
                done=outcomes.get(t.status_id) == 'done',
                # Until hours are written as actual, the plan is what can go over.
                over=round(max(actual, planned) - t.budget, 2) if t.budget else 0,
                by='actual' if actual >= planned else 'plan',
            )
        )

    def summed(rows):
        budget, planned, actual = (round(sum(r[key] for r in rows), 2) for key in ('budget', 'planned', 'actual'))
        return dict(
            count=len(rows),
            budget=budget,
            planned=planned,
            actual=actual,
            left=round(budget - actual, 2),
            share=used(budget, actual),
            plan_share=used(budget, planned),
        )

    by_job = {}
    for row in tasks:
        by_job.setdefault(row['job'], []).append(row)
    people = {}
    for row in tasks:
        for role in HUB_ROLES:
            pid = getattr(row['task'], f'{role}_id')
            if pid and (row['by_role'][role]['planned'] or row['by_role'][role]['actual']):
                mine = people.setdefault(pid, dict(name=names.get(pid, 'Eski üye'), count=0, planned=0, actual=0))
                mine['count'] += 1
                mine['planned'] += row['by_role'][role]['planned']
                mine['actual'] += row['by_role'][role]['actual']
    # The same work done more than once, such as "Banka mutabakatı" for several clients: does it always take longer than
    # its budget?
    repeated = {}
    for row in tasks:
        if row['done'] and row['budget'] and row['actual']:
            repeated.setdefault(turkish_sort_key(' '.join(row['name'].split())), []).append(row)
    always = [
        dict(
            name=rows[0]['name'],
            count=len(rows),
            over=sum(r['actual'] > r['budget'] for r in rows),
            **{key: round(sum(r[key] for r in rows) / len(rows), 1) for key in ('budget', 'actual')},
        )
        for rows in repeated.values()
        if len(rows) > 1
    ]
    always = sorted(
        (dict(row, share=used(row['budget'], row['actual'])) for row in always if row['actual'] > row['budget']),
        key=lambda r: -r['share'],
    )
    return render_template(
        'hub/report.html',
        group=group,
        manage=True,
        sub=None,
        actual_used=actual_used,
        total=summed(tasks),
        over=sorted((r for r in tasks if r['over'] > 0), key=lambda r: -r['over'])[:30],
        always=always,
        jobs=sorted(
            (dict(summed(rows), name=name) for name, rows in by_job.items()),
            key=lambda r: (-(r['share'] or 0), turkish_sort_key(r['name'])),
        ),
        people=sorted(
            (dict(p, share=used(p['planned'], p['actual'])) for p in people.values()),
            key=lambda p: turkish_sort_key(p['name']),
        ),
    )
