"""Hub tasks: the table of a group, its hours per week or day, and how busy its members are.

Managers and the planners of an engagement write its tasks and budget hours. A preparer or reviewer changes the status of the
task and writes their own actual hours. Everyone in the group sees the table. Nothing here changes bookings of the plan.
"""
from datetime import date, timedelta

from flask import jsonify, request
from flask_login import current_user, login_required

from access import month_limits, turkish_sort_key, ws_id
from database import db
from hub import can_manage, group_or_404, hub, hub_api, one_of, short_text
from models import (HUB_PRIORITIES, HUB_ROLES, Booking, DailyAllocation, HubGroup, HubHours, HubStatus, HubTask, HubTaskTag)

WINDOW = {'week': 13, 'day': 15}
MONTHS = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
WEEKDAYS = ('Pzt', 'Sal', 'Çar', 'Per', 'Cum')


def monday(day):
    return day - timedelta(days=day.weekday())


def workdays(first, last):
    return [first + timedelta(days=i) for i in range((last - first).days + 1) if (first + timedelta(days=i)).weekday() < 5]


def split_cents(hours, parts):
    cents = round(hours * 100)
    return [(cents // parts + (i < cents % parts)) / 100 for i in range(parts)]


def table_columns(scale, first):
    """Columns as (first day, last day): weeks, or the working days of whole weeks."""
    if scale == 'week':
        return [(first + timedelta(weeks=i), first + timedelta(weeks=i, days=6)) for i in range(WINDOW['week'])]
    return [(day, day) for day in workdays(first, first + timedelta(days=WINDOW['day'] // 5 * 7 - 1))]


def plans_engagement(group, eid):
    return can_manage(group) or any(row.engagement_id == eid and row.person_id == current_user.person_id for row in group.planners)


def member_load(group, columns):
    """Hours per member and column: in this group, in other groups, and booked in the plan. Cancelled tasks do not count."""
    people = {m.person_id for m in group.members}
    first, last = columns[0][0], columns[-1][1]
    place = {}
    for i, (start, end) in enumerate(columns):
        for offset in range((end - start).days + 1):
            place[start + timedelta(days=offset)] = i
    load = {pid: [[0, 0, 0] for _ in columns] for pid in people}
    if not people:
        return load, {}
    for role in HUB_ROLES:
        person = getattr(HubTask, f'{role}_id')
        rows = db.session.query(person, HubTask.group_id, HubHours.day, HubHours.budget).join(HubHours, HubHours.task_id == HubTask.id).join(
            HubGroup, HubGroup.id == HubTask.group_id).outerjoin(HubStatus, HubStatus.id == HubTask.status_id).filter(
            HubGroup.workspace_id == ws_id(), HubHours.role == role, HubHours.day.between(first, last), HubHours.budget > 0,
            person.in_(people), db.or_(HubStatus.id.is_(None), HubStatus.outcome != 'cancelled'))
        for pid, gid, day, hours in rows:
            if day in place:
                load[pid][place[day]][0 if gid == group.id else 1] += hours
    booked, linked = {}, {link.engagement_id for link in group.engagements}
    # Groups that work like the plan keep their own bookings; those count as another group.
    spaces = [0] + [gid for (gid,) in db.session.query(HubGroup.id).filter(HubGroup.workspace_id == ws_id(), HubGroup.kind == 'plan', HubGroup.id != group.id)]
    bookings = Booking.query.execution_options(every_space=True).filter(Booking.space_id.in_(spaces)).options(db.selectinload(Booking.daily_allocations)).filter(
        Booking.person_id.in_(people), Booking.week_start.between(monday(first), last), Booking.hours > 0)
    for booking in bookings:
        # Hours that are not on a day yet are taken as spread evenly over the week.
        days = {row.day: row.hours for row in booking.daily_allocations}
        rest = max(0, booking.hours - sum(days.values())) / 5
        for i in range(5):
            day = booking.week_start + timedelta(days=i)
            if day in place and (hours := days.get(day, 0) + rest):
                load[booking.person_id][place[day]][1 if booking.space_id else 2] += hours
                if booking.engagement_id in linked and not booking.space_id:
                    booked.setdefault(f'{booking.person_id}:{booking.engagement_id}', [0] * len(columns))[place[day]] += hours
    tidy = lambda values: [round(v, 2) for v in values]
    return {pid: [tidy(cell) for cell in cells] for pid, cells in load.items()}, {key: tidy(cells) for key, cells in booked.items()}


def capacity(columns):
    limits = month_limits()
    return [round(sum(limits[day.month - 1] / 5 for day in workdays(start, end)), 2) for start, end in columns]


def parse_day(value, label='Tarih', required=False):
    if value in (None, '') and not required:
        return None
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f'{label} geçerli değil.') from None
    if not 2000 <= day.year <= 2200:
        raise ValueError(f'{label} geçerli değil.')
    return day


def parse_hours(value, limit):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= limit:
        raise ValueError(f'Saat 0 ile {limit:g} arasında olmalı.')
    return round(value, 2)


# ============ TABLE ============

@hub.get('/api/group/<int:gid>/table')
@login_required
def task_table(gid):
    group = group_or_404(gid)
    scale = 'day' if request.args.get('scale') == 'day' else 'week'
    try:
        first = monday(parse_day(request.args.get('start')) or date.today())
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    columns, today = table_columns(scale, first), date.today()
    place = {}
    for i, (start, end) in enumerate(columns):
        for offset in range((end - start).days + 1):
            place[start + timedelta(days=offset)] = i
    manage, me = can_manage(group), current_user.person_id
    tasks = HubTask.query.options(db.selectinload(HubTask.hours), db.selectinload(HubTask.tags)).filter_by(group_id=gid).all()
    rows = []
    for task in sorted(tasks, key=lambda t: (t.start or date.max, t.end or date.max, t.id)):
        hours = {role: dict(budget=[0] * len(columns), actual=[0] * len(columns), sum=[0, 0]) for role in HUB_ROLES}
        for row in task.hours:
            cell = hours[row.role]
            cell['sum'][0] += row.budget
            cell['sum'][1] += row.actual
            if row.day in place:
                cell['budget'][place[row.day]] += row.budget
                cell['actual'][place[row.day]] += row.actual
        for cell in hours.values():
            for key in cell:
                cell[key] = [round(v, 2) for v in cell[key]]
        plan = plans_engagement(group, task.engagement_id)
        rows.append(dict(id=task.id, engagement=task.engagement_id, name=task.name, status=task.status_id, preparer=task.preparer_id, reviewer=task.reviewer_id,
                         preparer_budget=task.preparer_budget, reviewer_budget=task.reviewer_budget, priority=task.priority, note=task.note,
                         start=task.start.isoformat() if task.start else '', end=task.end.isoformat() if task.end else '', tags=[t.tag_id for t in task.tags], hours=hours,
                         can=dict(plan=plan, status=plan or bool(me and me in (task.preparer_id, task.reviewer_id)),
                                  actual=[role for role in HUB_ROLES if manage or me and me == getattr(task, f'{role}_id')])))
    engagements = sorted((link.engagement for link in group.engagements), key=lambda e: (turkish_sort_key(e.name), e.id))
    names = {m.person_id: m.person for m in group.members}
    load, booked = member_load(group, columns)
    step = timedelta(weeks=WINDOW['week'] - 1 if scale == 'week' else WINDOW['day'] // 5)
    return jsonify(
        success=True, scale=scale, layout=group.layout, fields=group.get_fields(), manage=manage, me=me, today=today.isoformat(),
        start=first.isoformat(), previous=(first - step).isoformat(), next=(first + step).isoformat(),
        columns=[dict(start=a.isoformat(), end=b.isoformat(), label=f'{a.day:02d}/{a.month:02d}', top=f'{MONTHS[a.month - 1]} {a.year}' if scale == 'week' else f'{monday(a):%d/%m} haftası',
                      sub='' if scale == 'week' else WEEKDAYS[a.weekday()], now=a <= today <= b) for a, b in columns],
        capacity=capacity(columns), load=load, booked=booked, tasks=rows,
        engagements=[dict(id=e.id, name=e.name, client=e.client or '', plan=plans_engagement(group, e.id),
                          planners=sorted((names[p.person_id].name for p in group.planners if p.engagement_id == e.id and p.person_id in names), key=turkish_sort_key),
                          subs=[sub.id for sub in group.subs if any(link.engagement_id == e.id for link in sub.engagements)]) for e in engagements],
        statuses=[dict(id=s.id, name=s.name, color=s.color, outcome=s.outcome) for s in group.statuses], tags=[dict(id=t.id, name=t.name, color=t.color) for t in group.tags],
        subs=[dict(id=s.id, name=s.name, color=s.color) for s in group.subs],
        members=[dict(id=p.id, name=p.name, title=p.title, active=p.is_active, subs=[sub.id for sub in group.subs if any(link.person_id == p.id for link in sub.people)])
                 for p in sorted(names.values(), key=lambda p: (turkish_sort_key(p.name), p.id))])


@hub.get('/api/group/<int:gid>/load')
@login_required
def period_load(gid):
    """How busy every member is in one period, for choosing a preparer or reviewer."""
    group = group_or_404(gid)
    try:
        first, last = (parse_day(request.args.get(key), required=True) for key in ('from', 'to'))
        if not 0 <= (last - first).days <= 400:
            raise ValueError('Bitiş, başlangıçtan sonra ve en fazla 400 gün içinde olmalı.')
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    load, _ = member_load(group, [(first, last)])
    return jsonify(success=True, capacity=capacity([(first, last)])[0], load={pid: cells[0] for pid, cells in load.items()})


# ============ CHANGES ============

def task_or_404(gid, tid):
    group = group_or_404(gid)
    return group, HubTask.query.filter_by(id=tid, group_id=gid).first_or_404()


def need_planner(group, eid):
    if not plans_engagement(group, eid):
        raise ValueError('Bu engagement’ın görevlerini planner’ları ve grup yöneticileri düzenler.')


def fill_task(group, task, data):
    if 'name' in data:
        task.name = short_text(data['name'], 'Görev adı', 200)
    if 'note' in data:
        if not isinstance(data['note'], str) or len(data['note'].strip()) > 1000:
            raise ValueError('Not en fazla 1000 karakter olabilir.')
        task.note = data['note'].strip()
    if 'priority' in data:
        task.priority = one_of(HUB_PRIORITIES, data['priority'], 'Öncelik geçerli değil.')
    members = {m.person_id for m in group.members}
    for role, label in HUB_ROLES.items():
        if f'{role}_id' in data:
            pid = data[f'{role}_id']
            if pid is not None and (type(pid) is not int or pid not in members):
                raise ValueError(f'{label} grubun üyelerinden olmalı.')
            setattr(task, f'{role}_id', pid)
        if f'{role}_budget' in data:
            setattr(task, f'{role}_budget', parse_hours(data[f'{role}_budget'], 10000))
    if 'start' in data or 'end' in data:
        start = parse_day(data['start'], 'Başlangıç') if 'start' in data else task.start
        end = parse_day(data['end'], 'Bitiş') if 'end' in data else task.end
        if start and end and end < start:
            raise ValueError('Bitiş, başlangıçtan önce olamaz.')
        task.start, task.end = start, end
    if 'tags' in data:
        if not isinstance(data['tags'], list) or any(type(i) is not int for i in data['tags']) or not set(data['tags']) <= {t.id for t in group.tags}:
            raise ValueError('Etiket listesi değişmiş. Sayfayı yenile.')
        kept = [row for row in task.tags if row.tag_id in data['tags']]
        task.tags = kept + [HubTaskTag(tag_id=i) for i in dict.fromkeys(data['tags']) if i not in {row.tag_id for row in kept}]


def set_status(group, task, value):
    if value is not None and (type(value) is not int or value not in {s.id for s in group.statuses}):
        raise ValueError('Durum listesi değişmiş. Sayfayı yenile.')
    task.status_id = value


def write_day(task, rows, role, day, measure, hours):
    row = rows.get((role, day))
    if row is None:
        if not hours:
            return
        row = rows[(role, day)] = HubHours(role=role, day=day, budget=0, actual=0)
        task.hours.append(row)
    setattr(row, measure, hours)
    if not row.budget and not row.actual:
        task.hours.remove(row)
        del rows[(role, day)]


def spread_budget(task):
    """Writes the planned totals evenly on the working days between start and end; actual hours stay."""
    if not task.start or not task.end:
        raise ValueError('Dağıtmak için başlangıç ve bitiş tarihi gerekli.')
    days = workdays(task.start, task.end) or [task.start]
    if len(days) > 800:
        raise ValueError('Dönem dağıtmak için çok uzun.')
    rows = {(row.role, row.day): row for row in task.hours}
    for role in HUB_ROLES:
        total = getattr(task, f'{role}_budget')
        if total / len(days) > 24:
            raise ValueError('Bu saat, seçilen tarihlere sığmıyor (günde 24 saati aşıyor).')
        for (kind, day) in list(rows):
            if kind == role and day not in days:
                write_day(task, rows, role, day, 'budget', 0)
        for day, hours in zip(days, split_cents(total, len(days))):
            write_day(task, rows, role, day, 'budget', hours)


@hub.post('/api/group/<int:gid>/tasks')
@hub_api
def add_task(data, gid):
    group = group_or_404(gid)
    eid = data['engagement_id']
    if type(eid) is not int or not any(link.engagement_id == eid for link in group.engagements):
        raise ValueError('Grubun listesinden bir engagement seç.')
    need_planner(group, eid)
    if len(group.tasks) >= 5000:
        raise ValueError('Bir grupta en fazla 5.000 görev olabilir.')
    task = HubTask(engagement_id=eid, name=short_text(data['name'], 'Görev adı', 200), created_by=current_user.display_name, preparer_budget=0, reviewer_budget=0)
    fill_task(group, task, data)
    if 'status_id' in data:
        set_status(group, task, data['status_id'])
    elif group.statuses:
        task.status_id = next((s.id for s in group.statuses if not s.outcome), None)
    group.tasks.append(task)
    if data.get('spread') is True:
        spread_budget(task)
    db.session.flush()
    return dict(id=task.id)


@hub.post('/api/group/<int:gid>/task/<int:tid>')
@hub_api
def change_task(data, gid, tid):
    group, task = task_or_404(gid, tid)
    if 'status_id' in data:
        if not plans_engagement(group, task.engagement_id) and (not current_user.person_id or current_user.person_id not in (task.preparer_id, task.reviewer_id)):
            raise ValueError('Durumu görevin kişileri, planner’ları ve grup yöneticileri değiştirir.')
        set_status(group, task, data['status_id'])
    if set(data) - {'status_id'}:
        need_planner(group, task.engagement_id)
        fill_task(group, task, data)
        if data.get('spread') is True:
            spread_budget(task)


@hub.delete('/api/group/<int:gid>/task/<int:tid>')
@hub_api
def delete_task(data, gid, tid):
    group, task = task_or_404(gid, tid)
    need_planner(group, task.engagement_id)
    group.tasks.remove(task)


@hub.post('/api/group/<int:gid>/task/<int:tid>/hours')
@hub_api
def write_hours(data, gid, tid):
    """Writes budget or actual hours of one role. A week is spread over its working days inside the task's dates."""
    group, task = task_or_404(gid, tid)
    role, measure = one_of(HUB_ROLES, data['role'], 'Geçersiz istek.'), one_of(('budget', 'actual'), data['measure'], 'Geçersiz istek.')
    scale, cells = one_of(WINDOW, data['scale'], 'Geçersiz istek.'), data['cells']
    if measure == 'budget':
        need_planner(group, task.engagement_id)
    elif 'actual' not in group.get_fields():
        raise ValueError('Bu grupta actual time kullanılmıyor.')
    elif not can_manage(group) and (not current_user.person_id or current_user.person_id != getattr(task, f'{role}_id')):
        raise ValueError('Actual saati herkes yalnızca kendi satırına yazar.')
    if not isinstance(cells, list) or not 1 <= len(cells) <= 500:
        raise ValueError('Geçersiz istek.')
    rows = {(row.role, row.day): row for row in task.hours}
    before = {day: getattr(row, measure) for (kind, day), row in rows.items() if kind == role}
    for cell in cells:
        day, hours = parse_day(cell['start'], required=True), parse_hours(cell['hours'], 24 if scale == 'day' else 120)
        if scale == 'day':
            write_day(task, rows, role, day, measure, hours)
            continue
        week = workdays(monday(day), monday(day) + timedelta(days=6))
        inside = [d for d in week if (not task.start or d >= task.start) and (not task.end or d <= task.end)] or week
        if hours > 24 * len(inside):
            inside = week
        shares = dict(zip(inside, split_cents(hours, len(inside))))
        for d in [monday(day) + timedelta(days=i) for i in range(7)]:
            write_day(task, rows, role, d, measure, shares.get(d, 0))
    # The old value of every changed day, so the page can undo exactly.
    after = {day: getattr(row, measure) for (kind, day), row in rows.items() if kind == role}
    return dict(before=[dict(start=day.isoformat(), hours=before.get(day, 0)) for day in sorted(before.keys() | after.keys()) if before.get(day, 0) != after.get(day, 0)])
