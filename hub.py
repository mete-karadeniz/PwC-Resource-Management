"""Hub: groups of people with their own task settings. Members see their group, its managers set it up, admins see
all."""

import re
from functools import wraps

from flask import Blueprint, abort, jsonify, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from access import get_active_units, turkish_sort_key, visible_engagements, ws_id
from database import db
from models import (
    HUB_FIELDS,
    HUB_KINDS,
    HUB_LAYOUTS,
    HUB_OUTCOMES,
    AppSettings,
    Booking,
    BookingAudit,
    BookingUndo,
    HubEngagement,
    HubGroup,
    HubMember,
    HubPlanner,
    HubStatus,
    HubSub,
    HubSubEngagement,
    HubSubPerson,
    HubTag,
    HubTask,
    HubTaskTag,
    Person,
    PersonDepartment,
    StaffingDemand,
)
from space import group_space, space_id

hub = Blueprint('hub', __name__, url_prefix='/hub')
HUB_COOKIE = 'planner_side'
LISTS = {'statuses': (HubStatus, 'Durum', 20), 'tags': (HubTag, 'Etiket', 40), 'subs': (HubSub, 'Subhub', 30)}


def main_url(endpoint, **values):
    """An address outside the open group, such as the Hub or the sign-in page."""
    url, prefix = url_for(endpoint, **values), f'/{"g" if space_id() > 0 else "s"}/{abs(space_id())}'
    return url[: len(request.script_root) - len(prefix)] + url[len(request.script_root) :] if space_id() else url


def group_url(group):
    return (
        main_url('hub.group_page', gid=group.id)
        if group.kind == 'tasks'
        else f"{main_url('index').rstrip('/')}/g/{group.id}/merge"
    )


def delete_space_rows(only, **where):
    """Deletes bookings, requests and history that groups keep apart from the plan. `only` says which spaces."""
    for model in (Booking, StaffingDemand):
        for row in model.query.execution_options(every_space=True).filter(only(model.space_id)).filter_by(**where):
            db.session.delete(row)


def forget_hub_links(person=None, engagement=None):
    # Called before a person or an engagement is deleted from the plan.
    groups = lambda column: column != 0
    if person is not None:
        for row in Booking.query.execution_options(every_space=True).filter(
            groups(Booking.space_id), Booking.person_id == person.id
        ):
            db.session.delete(row)
        for column in (StaffingDemand.person_id, StaffingDemand.new_person_id):
            StaffingDemand.query.filter(column == person.id).update({column: None}, synchronize_session=False)
        for model in (HubMember, HubSubPerson, HubPlanner):
            model.query.filter_by(person_id=person.id).delete(synchronize_session=False)
        for column in ('preparer_id', 'reviewer_id'):
            HubTask.query.filter(getattr(HubTask, column) == person.id).update(
                {column: None}, synchronize_session=False
            )
    if engagement is not None:
        delete_space_rows(groups, engagement_id=engagement.id)
        for model in (HubEngagement, HubSubEngagement, HubPlanner):
            model.query.filter_by(engagement_id=engagement.id).delete(synchronize_session=False)
        for task in HubTask.query.filter_by(engagement_id=engagement.id):
            db.session.delete(task)


def membership(group):
    return (
        next((m for m in group.members if m.person_id == current_user.person_id), None)
        if current_user.person_id
        else None
    )


def can_manage(group):
    mine = membership(group)
    return current_user.is_admin() or bool(mine and mine.is_manager)


def group_or_404(gid, manage=False):
    """The group, if this account may open it. Groups of others look the same as groups that do not exist."""
    group = HubGroup.query.filter_by(id=gid, workspace_id=ws_id()).first_or_404()
    if not (current_user.is_admin() or membership(group)):
        abort(404)
    if manage and not can_manage(group):
        raise PermissionError
    return group


def by_name(rows):
    return sorted(rows, key=lambda row: (turkish_sort_key(row.name), row.id))


def my_groups():
    if not current_user.person_id:
        return []
    return by_name(
        HubGroup.query.join(HubMember).filter(
            HubGroup.workspace_id == ws_id(), HubMember.person_id == current_user.person_id
        )
    )


@hub.app_context_processor
def hub_menu():
    # The Hub menu is also the menu of a group that works like the plan.
    if request.blueprint != 'hub' and not group_space():
        return dict(in_hub=False)
    return dict(
        in_hub=True,
        my_groups=my_groups() if current_user.is_authenticated else [],
        hub_kinds=HUB_KINDS,
        hub_layouts=HUB_LAYOUTS,
        hub_outcomes=HUB_OUTCOMES,
    )


# ============ PAGES ============


def last_side():
    # The cookie names the account too: someone else in the same browser starts on the plan.
    side, _, owner = request.cookies.get(HUB_COOKIE, '').partition('.')
    return 'hub' if side == 'hub' and owner in ('', current_user.get_id()) else 'plan'


def keep_side(response, side):
    value = f'{side}.{current_user.get_id()}'
    if request.cookies.get(HUB_COOKIE) != value:
        response.set_cookie(HUB_COOKIE, value, max_age=365 * 86400, samesite='Lax', httponly=True)
    return response


@hub.after_app_request
def remember_side(response):
    """Every page that opens is the place to come back to, however the person got there."""
    if (
        request.method == 'GET'
        and response.status_code == 200
        and response.mimetype == 'text/html'
        and current_user.is_authenticated
    ):
        keep_side(response, 'hub' if request.blueprint == 'hub' or group_space() else 'plan')
    return response


@hub.get('/side/<side>')
@login_required
def switch_side(side):
    if side not in ('plan', 'hub'):
        abort(404)
    return keep_side(make_response(redirect(url_for('hub.home' if side == 'hub' else 'merge'))), side)


@hub.get('/')
@login_required
def home():
    mine = my_groups()
    known = {group.id for group in mine}
    others = (
        [g for g in by_name(HubGroup.query.filter_by(workspace_id=ws_id())) if g.id not in known]
        if current_user.is_admin()
        else []
    )
    return render_template('hub/home.html', others=others)


@hub.get('/group/<int:gid>')
@login_required
def group_page(gid):
    """The task table. A group that works like the plan has the plan's pages instead."""
    group = group_or_404(gid)
    if group.kind != 'tasks':
        return redirect(group_url(group))
    sub = next((s for s in group.subs if s.id == request.args.get('sub', type=int)), None)
    return render_template('hub/table.html', group=group, manage=can_manage(group), sub=sub, my_page=False)


@hub.get('/group/<int:gid>/mine')
@login_required
def my_tasks(gid):
    """The same data as the task table: only this person's tasks, sorted by when they are due."""
    group = group_or_404(gid)
    if group.kind != 'tasks':
        return redirect(group_url(group))
    return render_template('hub/table.html', group=group, manage=can_manage(group), sub=None, my_page=True)


@hub.get('/group/<int:gid>/settings')
@login_required
def settings(gid):
    group = group_or_404(gid)
    if group.kind == 'plan':
        return redirect(group_url(group).removesuffix('/merge') + '/setup')
    return render_template('hub/group.html', **setup_context(group))


def setup_context(group):
    """Everything the setup page shows, as lists: in a group that works like the plan the page is drawn inside the
    group."""
    manage = can_manage(group)
    members = sorted(group.members, key=lambda m: (not m.is_manager, turkish_sort_key(m.person.name), m.person_id))
    chosen = {link.engagement_id for link in group.engagements}
    options = by_name(visible_engagements()) if manage else []
    linked = by_name(link.engagement for link in group.engagements)
    steps = [
        ('members', 'Üyeleri ekle', len(group.members) > 1),
        ('engagements', 'Engagement ekle', bool(group.engagements)),
        (
            'engagements',
            'Her engagement’a planner ata',
            bool(group.engagements)
            and {link.engagement_id for link in group.engagements} <= {p.engagement_id for p in group.planners},
        ),
    ]
    if group.kind == 'plan':
        steps.append(('statuses', 'Status’ları yaz', bool(group.statuses)))
    if group.kind == 'tasks':
        steps = [
            ('statuses', 'Durumları yaz', bool(group.statuses)),
            ('statuses', 'Hangi durum “Bitti” demek, seç', any(s.outcome == 'done' for s in group.statuses)),
        ] + steps
    subs = {'person': {}, 'engagement': {}}
    for sub in group.subs:
        for link in sub.people:
            subs['person'].setdefault(link.person_id, []).append(sub.id)
        for link in sub.engagements:
            subs['engagement'].setdefault(link.engagement_id, []).append(sub.id)
    planners = {}
    for row in sorted(group.planners, key=lambda row: turkish_sort_key(row.person.name)):
        planners.setdefault(row.engagement_id, []).append(row.person)
    return dict(
        unit_label=AppSettings.get(ws_id(), 'unit_label', '') or 'Ünite',
        subs=subs,
        planners=planners,
        group=group,
        manage=manage,
        mine=membership(group),
        members=members,
        linked=linked,
        steps=steps,
        options=[e for e in options if e.id not in chosen],
        units=get_active_units() if manage else [],
    )


# ============ API ============


def hub_api(f):
    """Login, JSON errors and one transaction for every change."""

    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify(success=False, error='Giriş yapın'), 401
        data = request.get_json(silent=True) if request.method == 'POST' else {}
        try:
            if not isinstance(data, dict):
                raise ValueError('Geçersiz istek.')
            result = f(data, *args, **kwargs) or {}
            db.session.commit()
        except PermissionError:
            db.session.rollback()
            return jsonify(success=False, error='Bunu yalnızca grup yöneticileri yapabilir.'), 403
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            db.session.rollback()
            return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
        return jsonify(success=True, **result)

    return decorated


def short_text(value, label, limit, required=True):
    if not isinstance(value, str):
        raise ValueError(f'{label} gerekli.')
    value = ' '.join(value.split())
    if required and not value:
        raise ValueError(f'{label} gerekli.')
    if len(value) > limit:
        raise ValueError(f'{label} en fazla {limit} karakter olabilir.')
    return value


def one_of(options, value, message):
    if not isinstance(value, str) or value not in options:
        raise ValueError(message)
    return value


def group_kind(value):
    return one_of(HUB_KINDS, value, 'Çalışma şeklini seç.')


def set_subs(group, link, column, rid, ids):
    """Puts one person or engagement (rid) in exactly these subhubs of the group."""
    if (
        not isinstance(ids, list)
        or any(type(i) is not int for i in ids)
        or not set(ids) <= {sub.id for sub in group.subs}
    ):
        raise ValueError('Subhub listesi değişmiş. Sayfayı yenile.')
    for sub in group.subs:
        rows = sub.people if link is HubSubPerson else sub.engagements
        row = next((row for row in rows if getattr(row, column) == rid), None)
        if row is None and sub.id in ids:
            rows.append(link(**{column: rid}))
        elif row is not None and sub.id not in ids:
            rows.remove(row)


def icon_class(value):
    if not isinstance(value, str) or not re.fullmatch(r'fas fa-[a-z0-9-]{1,40}', value):
        raise ValueError('Listeden bir ikon seç.')
    return value


def color_code(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        raise ValueError('Geçerli bir renk seç.')
    return value.lower()


@hub.post('/api/groups')
@hub_api
def create_group(data):
    if not current_user.person_id:
        raise ValueError('Grup kurmak için hesabın bir kişi kaydına bağlı olmalı.')
    group = HubGroup(
        workspace_id=ws_id(),
        name=short_text(data['name'], 'Grup adı', 80),
        color=color_code(data['color']),
        kind=group_kind(data.get('kind', 'tasks')),
        description=short_text(data.get('description', ''), 'Açıklama', 300, required=False),
        created_by=current_user.display_name,
    )
    group.members.append(
        HubMember(
            person_id=current_user.person_id,
            is_manager=True,
            roles='planner,preparer' if group.kind == 'tasks' else 'planner',
        )
    )
    db.session.add(group)
    db.session.flush()
    return dict(id=group.id, url=url_for('hub.settings', gid=group.id))


@hub.post('/api/group/<int:gid>')
@hub_api
def update_group(data, gid):
    group = group_or_404(gid, manage=True)
    if 'name' in data:
        group.name = short_text(data['name'], 'Grup adı', 80)
    if 'description' in data:
        group.description = short_text(data['description'], 'Açıklama', 300, required=False)
    if 'color' in data:
        group.color = color_code(data['color'])
    if 'kind' in data:
        raise ValueError('Çalışma şekli grup kurulurken seçilir, sonradan değiştirilemez.')
    if 'layout' in data:
        group.layout = one_of(HUB_LAYOUTS, data['layout'], 'Tablo görünümünü seç.')
    if 'fields' in data:
        if not isinstance(data['fields'], list) or any(key not in HUB_FIELDS for key in data['fields']):
            raise ValueError('Geçersiz görev alanı.')
        group.fields = ','.join(key for key in group.field_options() if key in data['fields'])


@hub.delete('/api/group/<int:gid>')
@hub_api
def delete_group(data, gid):
    group = group_or_404(gid, manage=True)
    # Ids are used again, so nothing of the group may stay behind.
    delete_space_rows(lambda column: column == gid)
    db.session.flush()
    for model, column in ((BookingAudit, BookingAudit.space_id), (BookingUndo, BookingUndo.space_id)):
        model.query.filter(column == gid).delete(synchronize_session=False)
    db.session.delete(group)
    return dict(url=url_for('hub.home'))


@hub.post('/api/group/<int:gid>/list/<kind>')
@hub_api
def save_list(data, gid, kind):
    """Replaces the statuses or tags with the list on screen, in its order. Rows keep their id, so renaming keeps their
    tasks."""
    if kind not in LISTS:
        abort(404)
    group, (model, label, limit) = group_or_404(gid, manage=True), LISTS[kind]
    rows, removed = read_list(data['items'], getattr(group, kind), model, label, limit)
    for row in removed:
        # Tasks stay when their status or tag is removed from the list.
        if kind == 'statuses':
            for owner in (HubTask, HubEngagement):
                owner.query.filter_by(status_id=row.id).update({'status_id': None}, synchronize_session=False)
        elif kind == 'tags':
            HubTaskTag.query.filter_by(tag_id=row.id).delete(synchronize_session=False)
    setattr(group, kind, rows)
    db.session.flush()
    return dict(ids=[row.id for row in rows])


def read_list(items, current, model, label, limit):
    """Checks a list of {id, name, color} and returns its rows in order, and the current rows that are no longer in
    it."""
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError(f'En fazla {limit} {label.lower()} olabilir.')
    known, rows, names = {row.id: row for row in current}, [], set()
    for position, item in enumerate(items):
        name = short_text(item['name'], f'{label} adı', 40)
        if name.casefold() in names:
            raise ValueError(f'“{name}” iki kez yazılmış.')
        names.add(name.casefold())
        if item.get('id') is None:
            row = model()
        elif (row := known.pop(item['id'], None)) is None:
            raise ValueError('Liste bu arada değişmiş. Sayfayı yenile.')
        row.name, row.color, row.position = name, color_code(item['color']), position
        if model is HubSub:
            row.icon = icon_class(item.get('icon') or row.icon or 'fas fa-sitemap')
        if model is HubStatus:
            row.outcome = item.get('outcome') or ''
            if row.outcome and row.outcome not in HUB_OUTCOMES:
                raise ValueError('Durumun anlamı Bitti veya İptal olabilir.')
        rows.append(row)
    return rows, list(known.values())


@hub.get('/api/people')
@login_required
def people():
    rows = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True)
    return jsonify(
        success=True,
        people=[dict(id=p.id, name=p.name, title=p.title, units=p.get_departments()) for p in by_name(rows)],
    )


@hub.post('/api/group/<int:gid>/members')
@hub_api
def add_members(data, gid):
    group = group_or_404(gid, manage=True)
    query = Person.query.filter_by(workspace_id=ws_id(), is_active=True)
    if 'unit' in data:
        found = query.filter(Person.departments.any(PersonDepartment.department == str(data['unit']))).all()
    else:
        ids = data['person_ids']
        if not isinstance(ids, list) or not 1 <= len(ids) <= 200 or any(type(i) is not int for i in ids):
            raise ValueError('Listeden kişi seç.')
        found = query.filter(Person.id.in_(ids)).all()
        if len(found) != len(set(ids)):
            raise ValueError('Seçilen kişi bulunamadı.')
    roles = data.get('roles', ['preparer'] if group.kind == 'tasks' else [])
    if not isinstance(roles, list) or any(role not in group.role_options() for role in roles):
        raise ValueError('Geçerli roller seç.')
    known = {m.person_id for m in group.members}
    new = [p for p in found if p.id not in known]
    if not new:
        raise ValueError('Eklenecek yeni kişi yok.')
    for person in new:
        member = HubMember(person_id=person.id, roles='')
        for role in roles:
            member.set_role(role, True)
        group.members.append(member)
    for person in new if data.get('sub_ids') else ():
        set_subs(group, HubSubPerson, 'person_id', person.id, data['sub_ids'])
    return dict(added=len(new))


def keep_a_manager(group, member):
    if (
        member.is_manager
        and not current_user.is_admin()
        and not any(m.is_manager for m in group.members if m is not member)
    ):
        raise ValueError('Grubun en az bir yöneticisi olmalı. Önce başka birini yönetici yap.')


@hub.post('/api/group/<int:gid>/member/<int:pid>')
@hub_api
def change_member(data, gid, pid):
    group = group_or_404(gid, manage=True)
    member = next((m for m in group.members if m.person_id == pid), None) or abort(404)
    if 'sub_ids' in data:
        set_subs(group, HubSubPerson, 'person_id', pid, data['sub_ids'])
        return
    role, on = one_of(group.role_options(), data['role'], 'Geçerli bir rol seç.'), data['on']
    if type(on) is not bool:
        raise ValueError('Geçersiz istek.')
    if role == 'manager' and not on:
        keep_a_manager(group, member)
    if role == 'planner' and not on and (count := sum(row.person_id == pid for row in group.planners)):
        raise ValueError(
            f'{member.person.name} {count} engagement’ın planner’ı. Önce Engagement’lar bölümünde oradan çıkar.'
        )
    member.set_role(role, on)


@hub.delete('/api/group/<int:gid>/member/<int:pid>')
@hub_api
def remove_member(data, gid, pid):
    """Managers remove anyone; members may only leave."""
    leaving = pid == current_user.person_id
    group = group_or_404(gid, manage=not leaving)
    member = next((m for m in group.members if m.person_id == pid), None) or abort(404)
    keep_a_manager(group, member)
    group.members.remove(member)
    set_subs(group, HubSubPerson, 'person_id', pid, [])
    group.planners = [row for row in group.planners if row.person_id != pid]
    for task in group.tasks:
        if task.preparer_id == pid:
            task.preparer_id = None
        if task.reviewer_id == pid:
            task.reviewer_id = None
    return dict(url=url_for('hub.home')) if leaving and not current_user.is_admin() else {}


@hub.post('/api/group/<int:gid>/engagements')
@hub_api
def add_engagement(data, gid):
    group = group_or_404(gid, manage=True)
    engagement = visible_engagements().filter_by(id=int(data['engagement_id'])).first()
    if engagement is None or any(link.engagement_id == engagement.id for link in group.engagements):
        raise ValueError('Listeden, grupta olmayan bir engagement seç.')
    if len(group.engagements) >= 500:
        raise ValueError('Bir grupta en fazla 500 engagement olabilir.')
    group.engagements.append(HubEngagement(engagement_id=engagement.id))
    return dict(id=engagement.id)


def linked_or_404(group, eid):
    return next((link for link in group.engagements if link.engagement_id == eid), None) or abort(404)


@hub.post('/api/group/<int:gid>/engagement/<int:eid>')
@hub_api
def change_engagement(data, gid, eid):
    """Sets the subhubs or the planners of an engagement; planners are members with the Planner role."""
    group = group_or_404(gid, manage=True)
    linked_or_404(group, eid)
    if 'sub_ids' in data:
        set_subs(group, HubSubEngagement, 'engagement_id', eid, data['sub_ids'])
        return
    ids = data['planner_ids']
    if (
        not isinstance(ids, list)
        or len(ids) > 20
        or any(type(i) is not int for i in ids)
        or not set(ids) <= {m.person_id for m in group.members}
    ):
        raise ValueError('Planner olarak grubun üyelerinden en fazla 20 kişi seç.')
    kept = [row for row in group.planners if row.engagement_id != eid or row.person_id in ids]
    known = {row.person_id for row in kept if row.engagement_id == eid}
    if other := next(
        (
            m
            for m in group.members
            if m.person_id in ids and m.person_id not in known and 'planner' not in m.get_roles()
        ),
        None,
    ):
        raise ValueError(f'{other.person.name} planner olarak seçilmemiş. Önce Üyeler bölümünde Planner rolünü ver.')
    group.planners = kept + [
        HubPlanner(engagement_id=eid, person_id=pid) for pid in dict.fromkeys(ids) if pid not in known
    ]


@hub.get('/api/group/<int:gid>/people')
@login_required
def group_people(gid):
    role = request.args.get('role')
    rows = by_name(m.person for m in group_or_404(gid).members if not role or role in m.get_roles())
    return jsonify(
        success=True, people=[dict(id=p.id, name=p.name, title=p.title, units=p.get_departments()) for p in rows]
    )


@hub.delete('/api/group/<int:gid>/engagement/<int:eid>')
@hub_api
def remove_engagement(data, gid, eid):
    group = group_or_404(gid, manage=True)
    link = linked_or_404(group, eid)
    if count := sum(task.engagement_id == eid for task in group.tasks):
        raise ValueError(f'Bu işte {count} görev var. Önce görevleri sil.')
    group.engagements.remove(link)
    set_subs(group, HubSubEngagement, 'engagement_id', eid, [])
    group.planners = [row for row in group.planners if row.engagement_id != eid]
