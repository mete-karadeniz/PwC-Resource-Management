"""Hub tasks: the table of a group, its hours per week or day, and how busy its members are.

Managers and the planners of an engagement write its tasks and budget hours. A preparer or reviewer changes the status
of the task and writes their own actual hours. Everyone in the group sees the table and may add notes. Nothing here
changes bookings of the plan.
"""

from datetime import date, timedelta, timezone

from flask import abort, jsonify, request
from flask_login import current_user, login_required

from access import get_ws_weeks, turkish_sort_key, ws_id
from capacity import Capacity
from database import db
from hub import can_manage, group_or_404, hub, hub_api, one_of, short_text
from hub_history import differences, facts, hours_text, log
from models import (
    HUB_PRIORITIES,
    HUB_ROLES,
    Booking,
    HubGroup,
    HubHours,
    HubNote,
    HubStatus,
    HubTask,
    HubTaskTag,
    HubWeekHours,
)

SCALES = ('week', 'day', 'restore')
MAX_WEEKS = 200


def monday(day):
    return day - timedelta(days=day.weekday())


def workdays(first, last):
    return [
        first + timedelta(days=i) for i in range((last - first).days + 1) if (first + timedelta(days=i)).weekday() < 5
    ]


def split_cents(hours, parts):
    cents = round(hours * 100)
    return [(cents // parts + (i < cents % parts)) / 100 for i in range(parts)]


def plans_engagement(group, eid):
    return can_manage(group) or any(
        row.engagement_id == eid and row.person_id == current_user.person_id for row in group.planners
    )


def hub_hours(people, first, last):
    """(person, group, day, hours) of every task the people have between two days, in all groups. Cancelled tasks do not
    count."""
    for role in HUB_ROLES if people else ():
        person = getattr(HubTask, f'{role}_id')
        for model, day in ((HubHours, HubHours.day), (HubWeekHours, HubWeekHours.week)):
            rows = (
                db.session.query(person, HubTask.group_id, day, model.budget)
                .join(model, model.task_id == HubTask.id)
                .join(HubGroup, HubGroup.id == HubTask.group_id)
                .outerjoin(HubStatus, HubStatus.id == HubTask.status_id)
                .filter(
                    HubGroup.workspace_id == ws_id(),
                    model.role == role,
                    day.between(first if model is HubHours else monday(first), last),
                    model.budget > 0,
                    person.in_(people),
                    db.or_(HubStatus.id.is_(None), HubStatus.outcome != 'cancelled'),
                )
            )
            if model is HubHours:
                yield from rows
                continue
            # Hours of a week that are not on a day count as an even part of every working day.
            for pid, gid, week, hours in rows:
                for i in range(5):
                    if first <= week + timedelta(days=i) <= last:
                        yield pid, gid, week + timedelta(days=i), hours / 5


def plan_groups(group):
    return [
        gid
        for (gid,) in db.session.query(HubGroup.id).filter(
            HubGroup.workspace_id == ws_id(), HubGroup.kind == 'plan', HubGroup.id != group.id
        )
    ]


def booked_hours(people, first, last, spaces):
    """(person, space, engagement, day, hours) of bookings in the plan (space 0) and in other groups that work like the
    plan."""
    for booking in (
        Booking.query.execution_options(every_space=True)
        .options(db.selectinload(Booking.daily_allocations))
        .filter(
            Booking.space_id.in_(spaces),
            Booking.person_id.in_(people),
            Booking.week_start.between(monday(first), last),
            Booking.hours > 0,
        )
    ):
        # Hours that are not on a day yet are taken as spread evenly over the week.
        days = {row.day: row.hours for row in booking.daily_allocations}
        rest = max(0, booking.hours - sum(days.values())) / 5
        for i in range(5):
            day = booking.week_start + timedelta(days=i)
            if first <= day <= last and (hours := days.get(day, 0) + rest):
                yield booking.person_id, booking.space_id, booking.engagement_id, day, hours


def tidy(values):
    return {key: round(value, 2) for key, value in values.items()}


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
    """Every task of the group with its hours per day. The page adds them up to weeks, months or years."""
    group = group_or_404(gid)
    today = date.today()
    manage, me = can_manage(group), current_user.person_id
    tasks = (
        HubTask.query.options(
            db.selectinload(HubTask.hours),
            db.selectinload(HubTask.loose),
            db.selectinload(HubTask.tags),
            db.selectinload(HubTask.notes),
        )
        .filter_by(group_id=gid)
        .all()
    )
    rows, used = [], []
    for task in sorted(tasks, key=lambda t: (t.start or date.max, t.end or date.max, t.id)):
        hours = {role: dict(budget={}, actual={}, loose=dict(budget={}, actual={})) for role in HUB_ROLES}
        for row in task.hours:
            used.append(row.day)
            for measure in ('budget', 'actual'):
                if value := getattr(row, measure):
                    hours[row.role][measure][row.day.isoformat()] = value
        for row in task.loose:
            used.append(row.week)
            for measure in ('budget', 'actual'):
                if value := getattr(row, measure):
                    hours[row.role]['loose'][measure][row.week.isoformat()] = value
        used.extend(day for day in (task.start, task.end) if day)
        plan = plans_engagement(group, task.engagement_id)
        rows.append(
            dict(
                id=task.id,
                engagement=task.engagement_id,
                name=task.name,
                status=task.status_id,
                preparer=task.preparer_id,
                reviewer=task.reviewer_id,
                budget=task.budget,
                priority=task.priority,
                notes=[note_row(note, manage) for note in task.notes],
                start=task.start.isoformat() if task.start else '',
                end=task.end.isoformat() if task.end else '',
                tags=[t.tag_id for t in task.tags],
                hours=hours,
                can=dict(
                    plan=plan,
                    status=plan or bool(me and me in (task.preparer_id, task.reviewer_id)),
                    actual=[role for role in HUB_ROLES if manage or me and me == getattr(task, f'{role}_id')],
                ),
            )
        )
    engagements = sorted(
        (link.engagement for link in group.engagements), key=lambda e: (turkish_sort_key(e.name), e.id)
    )
    names, roles = {m.person_id: m.person for m in group.members}, {m.person_id: m.get_roles() for m in group.members}
    # The weeks of the plan, longer when the group has work before or after them.
    weeks = get_ws_weeks() or [monday(today)]
    first, last = min([weeks[0], *map(monday, used)]), max([weeks[-1], *map(monday, used)])
    first = max(first, last - timedelta(weeks=MAX_WEEKS - 1))
    weeks = [first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1)]
    load = {}
    for pid, _, day, hours in hub_hours(set(names), first, last + timedelta(days=6)):
        days = load.setdefault(pid, {})
        days[day.isoformat()] = days.get(day.isoformat(), 0) + hours
    for pid, _, _, day, hours in booked_hours(set(names), first, last + timedelta(days=6), plan_groups(group)):
        days = load.setdefault(pid, {})
        days[day.isoformat()] = days.get(day.isoformat(), 0) + hours
    return jsonify(
        success=True,
        layout=group.layout,
        fields=group.get_fields(),
        manage=manage,
        me=me,
        today=today.isoformat(),
        capacity=Capacity(weeks).script(names),
        weeks=[w.isoformat() for w in weeks],
        load={pid: tidy(days) for pid, days in load.items()},
        tasks=rows,
        engagements=[
            dict(
                id=e.id,
                name=e.name,
                client=e.client or '',
                plan=plans_engagement(group, e.id),
                planners=sorted(
                    (
                        names[p.person_id].name
                        for p in group.planners
                        if p.engagement_id == e.id and p.person_id in names
                    ),
                    key=turkish_sort_key,
                ),
                subs=[sub.id for sub in group.subs if any(link.engagement_id == e.id for link in sub.engagements)],
            )
            for e in engagements
        ],
        statuses=[dict(id=s.id, name=s.name, color=s.color, outcome=s.outcome) for s in group.statuses],
        tags=[dict(id=t.id, name=t.name, color=t.color) for t in group.tags],
        subs=[dict(id=s.id, name=s.name, color=s.color, icon=s.icon) for s in group.subs],
        members=[
            dict(
                id=p.id,
                name=p.name,
                title=p.title,
                active=p.is_active,
                roles=roles[p.id],
                subs=[sub.id for sub in group.subs if any(link.person_id == p.id for link in sub.people)],
            )
            for p in sorted(names.values(), key=lambda p: (turkish_sort_key(p.name), p.id))
        ],
    )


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
    people, booked = {m.person_id for m in group.members}, {}
    load = {pid: [0, 0, 0] for pid in people}  # In this group, in other groups, and in the plan.
    for pid, owner, _, hours in hub_hours(people, first, last):
        load[pid][0 if owner == gid else 1] += hours
    for pid, space, eid, _, hours in booked_hours(people, first, last, [0, *plan_groups(group)]):
        load[pid][1 if space else 2] += hours
        if not space and any(link.engagement_id == eid for link in group.engagements):
            booked[f'{pid}:{eid}'] = booked.get(f'{pid}:{eid}', 0) + hours
    caps, days = (
        Capacity([monday(first) + timedelta(weeks=i) for i in range((monday(last) - monday(first)).days // 7 + 1)]),
        list(workdays(first, last)),
    )
    hours_of = lambda pid: round(sum(caps.days(pid, monday(day))[day.weekday()] for day in days), 2)
    return jsonify(
        success=True,
        capacity=hours_of(None),
        own={pid: hours_of(pid) for pid in caps.special & people},
        booked=tidy(booked),
        load={pid: [round(v, 2) for v in values] for pid, values in load.items()},
    )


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
    if 'priority' in data:
        task.priority = one_of(HUB_PRIORITIES, data['priority'], 'Öncelik geçerli değil.')
    members = {m.person_id: m for m in group.members}
    for role, label in HUB_ROLES.items():
        if f'{role}_id' in data:
            pid = data[f'{role}_id']
            if pid is not None and (type(pid) is not int or pid not in members):
                raise ValueError(f'{label} grubun üyelerinden olmalı.')
            # A person who already has the task keeps it when the role is taken away later.
            if pid is not None and pid != getattr(task, f'{role}_id') and role not in members[pid].get_roles():
                raise ValueError(
                    f'{members[pid].person.name} bu grupta {label} rolünde değil. Rolü Kurulum’da Üyeler bölümünden verilir.'
                )
            setattr(task, f'{role}_id', pid)
    if task.preparer_id and task.preparer_id == task.reviewer_id and ('preparer_id' in data or 'reviewer_id' in data):
        raise ValueError('Preparer ve reviewer aynı kişi olamaz.')
    if 'budget' in data:
        task.budget = parse_hours(data['budget'], 10000)
    if 'start' in data or 'end' in data:
        start = parse_day(data['start'], 'Başlangıç') if 'start' in data else task.start
        end = parse_day(data['end'], 'Bitiş') if 'end' in data else task.end
        if start and end and end < start:
            raise ValueError('Bitiş, başlangıçtan önce olamaz.')
        task.start, task.end = start, end
    if 'tags' in data:
        if (
            not isinstance(data['tags'], list)
            or any(type(i) is not int for i in data['tags'])
            or not set(data['tags']) <= {t.id for t in group.tags}
        ):
            raise ValueError('Etiket listesi değişmiş. Sayfayı yenile.')
        kept = [row for row in task.tags if row.tag_id in data['tags']]
        task.tags = kept + [
            HubTaskTag(tag_id=i) for i in dict.fromkeys(data['tags']) if i not in {row.tag_id for row in kept}
        ]


def note_row(note, manage):
    when = note.created_at.replace(tzinfo=timezone.utc).astimezone()
    return dict(
        id=note.id,
        text=note.text,
        author=note.author,
        when=f'{when:%d/%m/%Y %H:%M}',
        can_delete=manage or note.user_id == current_user.id,
    )


def new_note(task, value):
    text = value.strip() if isinstance(value, str) else ''
    if not 1 <= len(text) <= 1000:
        raise ValueError('Not 1 ile 1000 karakter arasında olmalı.')
    if len(task.notes) >= 200:
        raise ValueError('Bir görevde en fazla 200 not olabilir.')
    task.notes.append(HubNote(text=text, user_id=current_user.id, author=current_user.display_name))


def set_status(group, task, value):
    if value is not None and (type(value) is not int or value not in {s.id for s in group.statuses}):
        raise ValueError('Durum listesi değişmiş. Sayfayı yenile.')
    task.status_id = value


class Hours:
    """The hours of one role on a task: days, and what is written on a week without a day."""

    def __init__(self, task, role):
        self.task, self.role = task, role
        self.rows = {('day', row.day): row for row in task.hours if row.role == role} | {
            ('week', row.week): row for row in task.loose if row.role == role
        }

    def get(self, kind, day, measure):
        row = self.rows.get((kind, day))
        return getattr(row, measure) if row else 0

    def put(self, kind, day, measure, hours):
        """Stores one number as it is."""
        key, owner, row = (kind, day), self.task.hours if kind == 'day' else self.task.loose, self.rows.get((kind, day))
        if row is None:
            if not hours:
                return
            row = self.rows[key] = (
                HubHours(role=self.role, day=day, budget=0, actual=0)
                if kind == 'day'
                else HubWeekHours(role=self.role, week=day, budget=0, actual=0)
            )
            owner.append(row)
        setattr(row, measure, hours)
        if not row.budget and not row.actual:
            owner.remove(row)
            del self.rows[key]

    def write_week(self, week, measure, hours):
        """The total of a week. Days keep their hours while they fit; the rest stays on the week and is not divided."""
        days = [week + timedelta(days=i) for i in range(7)]
        on_days = round(sum(self.get('day', day, measure) for day in days), 2)
        if on_days > hours:
            for day in days:
                self.put('day', day, measure, 0)
            on_days = 0
        self.put('week', week, measure, round(hours - on_days, 2))

    def write_day(self, day, measure, hours):
        """More hours on a day first use up what the week has left, so its total only grows when that runs out."""
        more = hours - self.get('day', day, measure)
        self.put('day', day, measure, hours)
        self.put('week', monday(day), measure, round(max(0, self.get('week', monday(day), measure) - max(0, more)), 2))

    def all(self, measure):
        return {key: value for key, row in self.rows.items() if (value := getattr(row, measure))}


def spread_budget(task):
    """Gives the budget that the reviewer does not use to the preparer: per week, by the working days between start and
    end."""
    if not task.start or not task.end:
        raise ValueError('Dağıtmak için başlangıç ve bitiş tarihi gerekli.')
    days = workdays(task.start, task.end) or [task.start]
    if len(days) > 800:
        raise ValueError('Dönem dağıtmak için çok uzun.')
    total = round(task.budget - sum(Hours(task, 'reviewer').all('budget').values()), 2)
    if total < 0:
        raise ValueError('Reviewer’a yazılan saatler budget’ı zaten aşıyor.')
    if total / len(days) > 24:
        raise ValueError('Bu saat, seçilen tarihlere sığmıyor (günde 24 saati aşıyor).')
    preparer, weeks = Hours(task, 'preparer'), {}
    for kind, day in preparer.all('budget'):
        preparer.put(kind, day, 'budget', 0)
    for day, hours in zip(days, split_cents(total, len(days))):
        weeks[monday(day)] = weeks.get(monday(day), 0) + hours
    for week, hours in weeks.items():
        preparer.put('week', week, 'budget', round(hours, 2))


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
    task = HubTask(
        engagement_id=eid,
        name=short_text(data['name'], 'Görev adı', 200),
        created_by=current_user.display_name,
        budget=0,
    )
    fill_task(group, task, data)
    if 'status_id' in data:
        set_status(group, task, data['status_id'])
    elif group.statuses:
        task.status_id = next((s.id for s in group.statuses if not s.outcome), None)
    group.tasks.append(task)
    if data.get('note'):
        new_note(task, data['note'])
    if data.get('spread') is True:
        spread_budget(task)
    db.session.flush()
    log(
        group,
        task,
        'Görev eklendi',
        ' · '.join(
            f'{label}: {text}'
            for label, text in facts(group, task).items()
            if label != 'Ad' and text not in ('—', 'Boş', 'Yok', '0 sa', 'Durum yok', 'Normal')
        ),
    )
    return dict(id=task.id)


@hub.post('/api/group/<int:gid>/task/<int:tid>')
@hub_api
def change_task(data, gid, tid):
    group, task = task_or_404(gid, tid)
    before = facts(group, task)
    if 'status_id' in data:
        if not plans_engagement(group, task.engagement_id) and (
            not current_user.person_id or current_user.person_id not in (task.preparer_id, task.reviewer_id)
        ):
            raise ValueError('Durumu görevin kişileri, planner’ları ve grup yöneticileri değiştirir.')
        set_status(group, task, data['status_id'])
    if set(data) - {'status_id'}:
        need_planner(group, task.engagement_id)
        fill_task(group, task, data)
        if data.get('spread') is True:
            spread_budget(task)
    text = differences(before, facts(group, task))
    if data.get('spread') is True:
        text = ' · '.join(filter(None, [text, 'Budget haftalara dağıtıldı']))
    if text:
        log(group, task, 'Durum değişti' if set(data) == {'status_id'} else 'Görev düzenlendi', text)


@hub.delete('/api/group/<int:gid>/task/<int:tid>')
@hub_api
def delete_task(data, gid, tid):
    group, task = task_or_404(gid, tid)
    need_planner(group, task.engagement_id)
    log(group, task, 'Görev silindi', f'Budget {task.budget:g} sa')
    group.tasks.remove(task)


@hub.post('/api/group/<int:gid>/task/<int:tid>/notes')
@hub_api
def add_note(data, gid, tid):
    """Everyone in the group may write a note under a task."""
    group, task = task_or_404(gid, tid)
    new_note(task, data['text'])
    log(group, task, 'Not eklendi', task.notes[-1].text[:200])


@hub.delete('/api/group/<int:gid>/task/<int:tid>/note/<int:nid>')
@hub_api
def delete_note(data, gid, tid, nid):
    group, task = task_or_404(gid, tid)
    note = next((n for n in task.notes if n.id == nid), None) or abort(404)
    if note.user_id != current_user.id and not can_manage(group):
        raise ValueError('Bir notu yazan kişi ve grup yöneticileri silebilir.')
    log(group, task, 'Not silindi', note.text[:200])
    task.notes.remove(note)


@hub.post('/api/group/<int:gid>/task/<int:tid>/hours')
@hub_api
def write_hours(data, gid, tid):
    """Writes budget or actual hours of one role, on days or on whole weeks. Hours written on a week are not divided
    over its days."""
    group, task = task_or_404(gid, tid)
    role, measure = (
        one_of(HUB_ROLES, data['role'], 'Geçersiz istek.'),
        one_of(('budget', 'actual'), data['measure'], 'Geçersiz istek.'),
    )
    scale, cells = one_of(SCALES, data['scale'], 'Geçersiz istek.'), data['cells']
    if measure == 'budget':
        need_planner(group, task.engagement_id)
    elif 'actual' not in group.get_fields():
        raise ValueError('Bu grupta actual time kullanılmıyor.')
    elif not can_manage(group) and (
        not current_user.person_id or current_user.person_id != getattr(task, f'{role}_id')
    ):
        raise ValueError('Actual saati herkes yalnızca kendi satırına yazar.')
    if not isinstance(cells, list) or not 1 <= len(cells) <= 500:
        raise ValueError('Geçersiz istek.')
    book = Hours(task, role)
    before = book.all(measure)
    for cell in cells:
        day = parse_day(cell['start'], required=True)
        if scale == 'restore':
            # Undo: the numbers of days and weeks exactly as they were.
            kind = one_of(('day', 'week'), cell['kind'], 'Geçersiz istek.')
            book.put(
                kind,
                day if kind == 'day' else monday(day),
                measure,
                parse_hours(cell['hours'], 24 if kind == 'day' else 120),
            )
        elif scale == 'day':
            book.write_day(day, measure, parse_hours(cell['hours'], 24))
        else:
            book.write_week(monday(day), measure, parse_hours(cell['hours'], 120))
    # The old value of every changed day and week, so the page can undo exactly.
    after = book.all(measure)
    changes = [
        (kind, day, before.get((kind, day), 0), after.get((kind, day), 0))
        for kind, day in sorted(before.keys() | after.keys())
        if before.get((kind, day), 0) != after.get((kind, day), 0)
    ]
    if changes:
        log(
            group,
            task,
            'Saat geri alındı' if scale == 'restore' else 'Saat yazıldı',
            hours_text(role, measure, changes),
        )
    return dict(before=[dict(kind=kind, start=day.isoformat(), hours=old) for kind, day, old, _ in changes])
