"""Who signed in and who changed accounts or settings. Booking changes have a history of their own (pages/history.py).

EVENTS says for an address what to write down. That is worked out before the change, while old names and values are
still there, and saved only when the change succeeded. IP addresses are not kept."""

from datetime import datetime, timedelta

from flask import g, request
from flask_login import current_user

from core import app
from database import db
from features import FEATURES
from models import USER_ROLES, Person, Skill, Title, Unit, User

KEPT_DAYS = 180
KINDS = {'giris': 'Giriş', 'hesap': 'Hesap ve rol', 'ayar': 'Ayarlar', 'veri': 'Excel’e aktarma'}


class Activity(db.Model):
    """The name is copied, so an entry survives a deleted account."""

    __tablename__ = 'activity'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    user_id = db.Column(db.Integer, nullable=True)
    user_name = db.Column(db.String(100), nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    text = db.Column(db.String(300), nullable=False)

    __table_args__ = (db.Index('ix_activity_workspace', 'workspace_id', 'id'),)


def note(user, kind, text):
    """Adds an entry; the caller commits."""
    Activity.query.filter(Activity.at < datetime.utcnow() - timedelta(days=KEPT_DAYS)).delete(synchronize_session=False)
    db.session.add(
        Activity(
            workspace_id=user.workspace_id, user_id=user.id, user_name=user.display_name, kind=kind, text=text[:300]
        )
    )


def note_wrong_password(response, uid):
    """Written after the answer was sent: otherwise its time would tell which accounts exist."""

    @response.call_on_close
    def write():
        with app.app_context():
            user = db.session.get(User, uid)
            if user:
                note(user, 'giris', 'Yanlış şifre denemesi')
                db.session.commit()

    return response


def forget_activity(uid):
    Activity.query.filter_by(user_id=uid).update({'user_id': None}, synchronize_session=False)


# ============ WHAT TO WRITE DOWN ============


def record(model, number):
    if type(number) is not int:
        raise ValueError
    return model.query.filter_by(id=number, workspace_id=current_user.workspace_id).first()


def account(number):
    user = record(User, number)
    return f'{user.display_name} (@{user.username})'


def role_change(data, uid):
    old = USER_ROLES.get(record(User, uid).role, '?')
    return f'{account(uid)}: {old} → {USER_ROLES[data["role"]]}'


def person_link(data, uid):
    person = record(Person, data['person_id']) if data['person_id'] else None
    return f'{account(uid)} ' + (f'“{person.name}” kişisine bağlandı' if person else 'hesabının kişi bağı kaldırıldı')


def toggled(model, label, name):
    def text(data, **numbers):
        row = record(model, next(iter(numbers.values())))
        return f'{label} {"kapatıldı" if row.is_active else "açıldı"}: {getattr(row, name)}'

    return text


def removed(model, label, name):
    return lambda data, **numbers: f'{label} silindi: {getattr(record(model, next(iter(numbers.values()))), name)}'


def renamed(label):
    return lambda data: f'{label}: {data["name"].strip() or "varsayılan"}'


def week_range(data):
    return 'Plan aralığı: ' + ' – '.join(data.get(key) or '…' for key in ('week_start', 'week_end'))


def feature_change(data):
    names = [FEATURES[key][0] for key in FEATURES if key not in data['on']]
    return 'Kapalı ek özellikler: ' + (', '.join(names) or 'yok')


LISTS = {'units': 'Ünite', 'titles': 'Unvan', 'skills': 'Yetkinlik'}
THEMES = {'light': 'gündüz', 'dark': 'gece'}
EVENTS = {
    'change_user_role': ('hesap', role_change),
    'delete_user': ('hesap', lambda data, uid: f'Hesap silindi: {account(uid)}'),
    'link_user_person': ('hesap', person_link),
    'link_matching_users': ('hesap', lambda data: f'{len(data["pairs"])} hesap mail ile kişiye bağlandı'),
    'security.change_password': ('hesap', lambda data: 'Kendi şifresini değiştirdi'),
    'update_demand_name': ('ayar', renamed('Ana sayfa başlığı')),
    'update_unit_label': ('ayar', renamed('“Ünite” yerine kullanılan ad')),
    'update_app_name': ('ayar', renamed('Menüdeki ad')),
    'update_week_range': ('ayar', week_range),
    'weekly_limits': ('ayar', lambda data: 'Mevsimsel haftalık kapasite değişti'),
    'save_monthly_work_hours': ('ayar', lambda data: f'{data["year"]} aylık çalışılabilir saatleri değişti'),
    'save_holidays': ('ayar', lambda data: f'{data["year"]} tatilleri değişti ({len(data["days"])} gün)'),
    'save_order': ('ayar', lambda data, kind: f'{LISTS[kind]} sırası değişti'),
    'add_unit': ('ayar', lambda data: f'Ünite eklendi: {data["short_name"]}'),
    'toggle_unit': ('ayar', toggled(Unit, 'Ünite', 'short_name')),
    'delete_unit': ('ayar', removed(Unit, 'Ünite', 'short_name')),
    'add_title': ('ayar', lambda data: f'Unvan eklendi: {data["name"]}'),
    'toggle_title': ('ayar', toggled(Title, 'Unvan', 'name')),
    'delete_title': ('ayar', removed(Title, 'Unvan', 'name')),
    'features.save_features': ('ayar', feature_change),
    'features.save_skill': (
        'ayar',
        lambda data, sid=None: (
            f'Yetkinlik eklendi: {data["name"]}'
            if sid is None
            else f'Yetkinlik adı: {record(Skill, sid).name} → {data["name"]}'
        ),
    ),
    'features.delete_skill': ('ayar', removed(Skill, 'Yetkinlik', 'name')),
    'advice.save_warning_rules': ('ayar', lambda data: 'Uyarı eşikleri değişti'),
    'save_icon': ('ayar', lambda data, theme: f'Workspace ikonu yüklendi ({THEMES[theme]})'),
    'remove_icon': ('ayar', lambda data, theme: f'Workspace ikonu kaldırıldı ({THEMES[theme]})'),
    'export_planner_excel': ('veri', lambda data: 'Plan Excel’e aktarıldı'),
}


@app.before_request
def prepare_entry():
    g.activity = None
    if request.endpoint not in EVENTS or not current_user.is_authenticated:
        return
    kind, text = EVENTS[request.endpoint]
    try:
        # A broken request makes no entry: it is refused anyway.
        g.activity = kind, text(request.get_json(silent=True) or {}, **(request.view_args or {}))
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        pass


@app.after_request
def save_entry(response):
    found = g.pop('activity', None)
    if not found or response.status_code != 200 or not current_user.is_authenticated:
        return response
    if response.is_json and not (response.get_json(silent=True) or {}).get('success'):
        return response
    note(current_user, *found)
    db.session.commit()
    return response
