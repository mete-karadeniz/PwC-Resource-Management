"""The settings page of admins: accounts, units, titles, plan range, holidays and hours per month."""

import json
from datetime import date

from flask import abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from access import month_limits, ws_id
from activity import forget_activity
from backup import last_copy
from bookings import admin_required, checked_hours, lock_booking_writes
from capacity import RELIGIOUS_HOLIDAYS, RULES, capacity_rules, suggested_holidays
from core import app
from database import db
from features import all_skills
from hub import color_code, icon_class, short_text
from models import (
    AppSettings,
    BookingAudit,
    BookingUndo,
    Holiday,
    HubNote,
    HubTaskLog,
    MonthlyCapacity,
    Person,
    PersonLeave,
    PersonSkill,
    Scenario,
    Skill,
    StaffingDemand,
    Title,
    USER_ROLES,
    Unit,
    User,
)
from notice import forget_notices
from pages.shared import APP_NAME, APP_NAME_LENGTH, clean_text, get_demand_page_name, import_key, next_position
from space_pages import read_month_hours

MAX_PLAN_DAYS = 5 * 366


@app.post('/api/weekly-limits')
@admin_required
def weekly_limits():
    try:
        values = request.get_json()['limits']
        if not isinstance(values, list) or len(values) != 12:
            raise ValueError('12 ay için kapasite girin.')
        AppSettings.set(ws_id(), 'weekly_month_limits', json.dumps([checked_hours(v, 120) for v in values]))
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True)


@app.route('/admin/settings')
@login_required
def admin_settings():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    wid = ws_id()
    capacity_year = request.args.get('capacity_year', date.today().year, type=int)
    if not 1900 <= capacity_year <= 2200:
        capacity_year = date.today().year
    month_capacities = {
        c.month: c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=wid, year=capacity_year).all()
    }
    matches = account_matches()
    leave_days, leave_people = (
        db.session.query(db.func.count(), db.func.count(db.distinct(PersonLeave.person_id)))
        .join(Person, Person.id == PersonLeave.person_id)
        .filter(Person.workspace_id == wid, PersonLeave.day >= date.today())
        .one()
    )
    return render_template(
        'admin_settings.html',
        backup=last_copy(app),
        holidays=Holiday.query.filter(Holiday.workspace_id == wid, db.extract('year', Holiday.day) == capacity_year)
        .order_by(Holiday.day)
        .all(),
        suggested=[
            dict(day=day.isoformat(), name=name, half=half)
            for day, (name, half) in suggested_holidays(capacity_year).items()
        ],
        skills=all_skills(),
        skill_counts=dict(db.session.query(PersonSkill.skill_id, db.func.count()).group_by(PersonSkill.skill_id).all()),
        no_religious=capacity_year not in RELIGIOUS_HOLIDAYS,
        capacity_rules=capacity_rules(),
        leave_days=leave_days,
        leave_people=leave_people,
        own_hours=Person.query.filter(
            Person.workspace_id == wid, Person.is_active.is_(True), Person.own_limits.isnot(None)
        )
        .order_by(Person.name)
        .all(),
        capacity_year=capacity_year,
        month_capacities=month_capacities,
        today_month=date.today().month,
        this_year=date.today().year,
        units=Unit.query.filter_by(workspace_id=wid).order_by(Unit.sort_order, Unit.short_name).all(),
        titles=Title.query.filter_by(workspace_id=wid).order_by(Title.sort_order, Title.name).all(),
        users=User.query.options(db.joinedload(User.person))
        .filter_by(workspace_id=wid)
        .order_by(User.role.desc(), User.display_name)
        .all(),
        person_matches=matches,
        match_pairs=[[uid, person.id] for uid, person in matches.items()],
        demand_name=get_demand_page_name(),
        default_app_name=APP_NAME,
        app_name_length=APP_NAME_LENGTH,
        workspace=current_user.workspace,
        week_start=AppSettings.get(wid, 'week_start', ''),
        week_end=AppSettings.get(wid, 'week_end', ''),
        monthly_limits=month_limits(),
    )


@app.route('/api/user/<int:uid>/role', methods=['POST'])
@admin_required
def change_user_role(uid):
    u = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    data = request.get_json(silent=True)
    r = data.get('role') if isinstance(data, dict) else None
    if not isinstance(r, str) or r not in USER_ROLES:
        return jsonify({'success': False}), 400
    u.role = r
    db.session.commit()
    return jsonify({'success': True, 'role': u.role})


def account_matches():
    # Accounts without a person whose e-mail belongs to exactly one free, active person.
    users = User.query.filter_by(workspace_id=ws_id()).all()
    taken = {u.person_id for u in users if u.person_id}
    wanted, people = {}, {}
    for user in users:
        if not user.person_id and import_key(user.email):
            wanted.setdefault(import_key(user.email), []).append(user)
    if wanted:
        for person in Person.query.filter(
            Person.workspace_id == ws_id(), Person.is_active.is_(True), Person.email.isnot(None)
        ):
            if import_key(person.email) in wanted and person.id not in taken:
                people.setdefault(import_key(person.email), []).append(person)
    return {
        wanted[mail][0].id: found[0] for mail, found in people.items() if len(found) == 1 and len(wanted[mail]) == 1
    }


@app.post('/api/user/<int:uid>/person')
@admin_required
def link_user_person(uid):
    lock_booking_writes()
    data = request.get_json(silent=True)
    pid = data.get('person_id', False) if isinstance(data, dict) else False
    user = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    error = None
    if user is None or not (pid is None or type(pid) is int):
        error = 'Geçersiz istek.'
    elif pid is not None:
        other = User.query.filter(User.person_id == pid, User.id != uid).first()
        if not Person.query.filter_by(id=pid, workspace_id=ws_id(), is_active=True).first():
            error = 'Aktif bir kişi seç.'
        elif other:
            error = f'Bu kişi zaten @{other.username} hesabına bağlı.'
    if error:
        db.session.rollback()
        return jsonify(success=False, error=error), 400
    user.person_id = pid
    db.session.commit()
    return jsonify(success=True)


@app.post('/api/users/link-matches')
@admin_required
def link_matching_users():
    # The page sends the pairs it showed, so only what the admin saw is linked.
    lock_booking_writes()
    data = request.get_json(silent=True)
    shown = data.get('pairs') if isinstance(data, dict) else None
    current = [[uid, person.id] for uid, person in account_matches().items()]
    if not isinstance(shown, list) or not shown or any(pair not in current for pair in shown):
        db.session.rollback()
        return jsonify(success=False, error='Eşleşmeler değişmiş. Sayfayı yenileyip tekrar dene.'), 409
    for uid, pid in shown:
        db.session.get(User, uid).person_id = pid
    db.session.commit()
    return jsonify(success=True, linked=len(shown))


def forget_account(uid):
    """Takes an account off its requests, notes, scenarios and history; the copied names stay. Numbers of deleted
    accounts are used again, and the next one must not own anything of the previous."""
    for model in (BookingAudit, HubNote, HubTaskLog):
        model.query.filter_by(user_id=uid).update({'user_id': None}, synchronize_session=False)
    StaffingDemand.query.filter_by(requested_by=uid).update({'requested_by': None}, synchronize_session=False)
    Scenario.query.filter_by(user_id=uid).update({'user_id': 0}, synchronize_session=False)  # Admins still see them.
    BookingUndo.query.filter_by(user_id=uid).delete(synchronize_session=False)
    forget_notices(uid)
    forget_activity(uid)


@app.route('/api/user/<int:uid>', methods=['DELETE'])
@admin_required
def delete_user(uid):
    u = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    if u.id == current_user.id:
        return jsonify({'success': False, 'error': 'Kendinizi silemezsiniz'}), 400
    forget_account(u.id)
    db.session.delete(u)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/settings/demand-name', methods=['POST'])
@admin_required
def update_demand_name():
    data = request.get_json(silent=True)
    name = data.get('name') if isinstance(data, dict) else None
    if not isinstance(name, str) or len(name.strip()) > 60:
        return jsonify(success=False, error='Ad en fazla 60 karakter olabilir.'), 400
    AppSettings.set(ws_id(), 'demand_page_name', name.strip())
    return jsonify({'success': True})


@app.post('/api/settings/unit-label')
@admin_required
def update_unit_label():
    data = request.get_json(silent=True)
    name = data.get('name') if isinstance(data, dict) else None
    if not isinstance(name, str) or len(name.strip()) > 30:
        return jsonify(success=False, error='Ad en fazla 30 karakter olabilir.'), 400
    AppSettings.set(ws_id(), 'unit_label', name.strip())
    return jsonify(success=True)


@app.post('/api/settings/app-name')
@admin_required
def update_app_name():
    data = request.get_json(silent=True)
    name = data.get('name') if isinstance(data, dict) else None
    name = ' '.join(name.split()) if isinstance(name, str) else None
    if name is None or len(name) > APP_NAME_LENGTH or not name.isprintable():
        return jsonify(success=False, error=f'Ad en fazla {APP_NAME_LENGTH} karakter olabilir.'), 400
    AppSettings.set(ws_id(), 'app_name', name)
    return jsonify(success=True)


@app.route('/api/settings/week-range', methods=['POST'])
@admin_required
def update_week_range():
    data, wid = request.get_json(silent=True), ws_id()
    try:
        given = {key: data[key].strip() for key in ('week_start', 'week_end') if data.get(key)}
        first, last = (
            date.fromisoformat(value) if (value := given.get(key) or AppSettings.get(wid, key, '')) else None
            for key in ('week_start', 'week_end')
        )
    except (AttributeError, TypeError, ValueError):
        return jsonify(success=False, error='Geçerli iki tarih seç.'), 400
    if any(day and not 1900 <= day.year <= 2200 for day in (first, last)):
        return jsonify(success=False, error='Geçerli iki tarih seç.'), 400
    if last and not 0 <= (last - (first or date.today())).days <= MAX_PLAN_DAYS:
        return jsonify(success=False, error='Bitiş, başlangıçtan sonra ve en fazla 5 yıl içinde olmalı.'), 400
    for key, value in given.items():
        AppSettings.set(wid, key, value)
    return jsonify({'success': True})


@app.post('/api/order/<kind>')
@admin_required
def save_order(kind):
    model = {'units': Unit, 'titles': Title, 'skills': Skill}.get(kind) or abort(404)
    data = request.get_json(silent=True)
    ids = data.get('ids') if isinstance(data, dict) else None
    rows = {row.id: row for row in model.query.filter_by(workspace_id=ws_id())}
    if not isinstance(ids, list) or any(type(i) is not int for i in ids) or sorted(ids) != sorted(rows):
        return jsonify(success=False, error='Liste bu arada değişmiş. Sayfayı yenile.'), 409
    for position, rid in enumerate(ids, 1):
        rows[rid].sort_order = position
    db.session.commit()
    return jsonify(success=True)


@app.route('/api/unit', methods=['POST'])
@admin_required
def add_unit():
    data = request.get_json(silent=True)
    try:
        s, l = short_text(data.get('short_name'), 'Kısa ad', 20), short_text(data.get('long_name'), 'Uzun ad', 200)
        icon, color = icon_class(data.get('icon', 'fas fa-folder')), color_code(data.get('color', '#6366f1'))
    except (AttributeError, ValueError) as exc:
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
    if Unit.query.filter_by(workspace_id=ws_id(), short_name=s).first():
        return jsonify({'success': False, 'error': 'Zaten var'}), 400
    db.session.add(
        Unit(
            workspace_id=ws_id(),
            short_name=s,
            long_name=l,
            icon=icon,
            color=color,
            sort_order=next_position(Unit),
        )
    )
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/unit/<int:uid>/toggle', methods=['POST'])
@admin_required
def toggle_unit(uid):
    u = Unit.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    u.is_active = not u.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': u.is_active})


@app.route('/api/unit/<int:uid>', methods=['DELETE'])
@admin_required
def delete_unit(uid):
    u = Unit.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    db.session.delete(u)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/title', methods=['POST'])
@admin_required
def add_title():
    data = request.get_json(silent=True)
    try:
        name = short_text(data.get('name'), 'Unvan', 100)
    except (AttributeError, ValueError) as exc:
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
    if Title.query.filter_by(workspace_id=ws_id(), name=name).first():
        return jsonify({'success': False, 'error': 'Zaten var'}), 400
    db.session.add(Title(workspace_id=ws_id(), name=name, sort_order=next_position(Title)))
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/title/<int:tid>/toggle', methods=['POST'])
@admin_required
def toggle_title(tid):
    t = Title.query.filter_by(id=tid, workspace_id=ws_id()).first()
    if not t:
        return jsonify({'success': False}), 404
    t.is_active = not t.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': t.is_active})


@app.route('/api/title/<int:tid>', methods=['DELETE'])
@admin_required
def delete_title(tid):
    t = Title.query.filter_by(id=tid, workspace_id=ws_id()).first()
    if not t:
        return jsonify({'success': False}), 404
    db.session.delete(t)
    db.session.commit()
    return jsonify({'success': True})


@app.post('/api/holidays')
@admin_required
def save_holidays():
    """Saves the holidays of one year and what is taken off the weekly hours."""
    data = request.get_json(silent=True)
    try:
        year, rules, days = int(data['year']), {key: data['rules'][key] for key in RULES}, {}
        if (
            not 1900 <= year <= 2200
            or not all(type(value) is bool for value in rules.values())
            or not isinstance(data['days'], list)
            or len(data['days']) > 100
        ):
            raise ValueError('Geçersiz istek.')
        for item in data['days']:
            day, name = date.fromisoformat(item['day']), clean_text(item, 'name', 'Tatil adı', 80)
            if day.year != year:
                raise ValueError(f'{day:%d/%m/%Y} {year} yılında değil.')
            if day in days:
                raise ValueError(f'{day:%d/%m/%Y} iki kez yazılmış.')
            if not name:
                raise ValueError(f'{day:%d/%m/%Y} için bir ad yaz.')
            days[day] = (name, item.get('half') is True)
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError) as exc:
        message = str(exc)
        return jsonify(
            success=False,
            error=message
            if type(exc) is ValueError and 'isoformat' not in message
            else 'Tarihleri ve adları kontrol et.',
        ), 400
    lock_booking_writes()
    Holiday.query.filter(
        Holiday.workspace_id == ws_id(), Holiday.day.between(date(year, 1, 1), date(year, 12, 31))
    ).delete(synchronize_session=False)
    db.session.add_all(
        Holiday(workspace_id=ws_id(), day=day, name=name, is_half=half) for day, (name, half) in days.items()
    )
    AppSettings.set(ws_id(), 'capacity_rules', json.dumps(rules))
    db.session.commit()
    return jsonify(success=True)


@app.post('/api/monthly-work-hours')
@admin_required
def save_monthly_work_hours():
    try:
        year, values = read_month_hours(request.get_json(silent=True))
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify(success=False, error='Geçerli bir yıl ve ay başına 0–744 saat gir.'), 400
    lock_booking_writes()
    current = {c.month: c for c in MonthlyCapacity.query.filter_by(workspace_id=ws_id(), year=year).all()}
    for month, hours in enumerate(values, 1):
        row = current.get(month)
        if hours is None:
            if row:
                db.session.delete(row)
        elif row:
            row.hours = hours
        else:
            db.session.add(MonthlyCapacity(workspace_id=ws_id(), year=year, month=month, hours=hours))
    db.session.commit()
    return jsonify(success=True)
