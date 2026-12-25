"""Who sees which engagements and units, and Turkish sorting. Shared by the plan (app.py) and the Hub (hub.py)."""
import json
import unicodedata
from datetime import timedelta

from flask_login import current_user

from database import db
from models import ENGAGEMENT_ROLES, AppSettings, Booking, Engagement, EngagementUnit, Unit


def ws_id():
    return current_user.workspace_id


def month_limits():
    raw = AppSettings.get(ws_id(), 'weekly_month_limits', '')
    return json.loads(raw) if raw else [45] * 4 + [40] * 8


def weekly_limit(w, limits):
    return sum(limits[(w + timedelta(days=i)).month - 1] / 5 for i in range(5))


TR_ALPHABET = {c:i for i,c in enumerate('abcçdefgğhıijklmnoöprsştuüvyz')}


def turkish_sort_key(value):
    value = unicodedata.normalize('NFC', value or '').translate(str.maketrans({'I':'ı', 'İ':'i'})).casefold()
    return tuple((0, TR_ALPHABET[c]) if c in TR_ALPHABET else (1, ord(c)) for c in value)


def get_active_units():
    if not current_user.is_authenticated:
        return []
    return Unit.query.filter_by(workspace_id=ws_id(), is_active=True).order_by(Unit.sort_order, Unit.short_name).all()


def in_units(codes):
    # Filter for engagements that belong to at least one of these units.
    return Engagement.id.in_(db.select(EngagementUnit.engagement_id).where(EngagementUnit.unit.in_(codes)))


HIDDEN_WORK = 'Başka iş'


def visible_work():
    """Filter for the engagements this account may see by name. Other people's jobs still count as load, without a name."""
    if not current_user.has_limited_view():
        return db.true()
    if not current_user.person_id:
        return db.false()
    if current_user.can_edit_plan():
        return in_units(current_user.person.get_departments())
    if current_user.role != 'planner':
        return Engagement.id.in_(db.select(Booking.engagement_id).where(Booking.person_id == current_user.person_id, Booking.hours > 0))
    return db.or_(*(getattr(Engagement, column) == current_user.person_id for column in ENGAGEMENT_ROLES))


def visible_engagements():
    return Engagement.query.filter(Engagement.workspace_id == ws_id(), visible_work())


def visible_names():
    # Ids of the engagements that may be shown by name; the rest is HIDDEN_WORK.
    return {eid for (eid,) in visible_engagements().with_entities(Engagement.id)}


def visible_units():
    """Units this account works with: its person's units, plus the units of its own engagements for planners and users."""
    units = get_active_units()
    if not units or not current_user.has_limited_view():
        return units
    if not current_user.person_id:
        return []
    own = set(current_user.person.get_departments())
    if not current_user.can_edit_plan():
        own |= {unit for (unit,) in db.session.query(EngagementUnit.unit).filter(
            EngagementUnit.engagement_id.in_(visible_engagements().with_entities(Engagement.id)))}
    return [u for u in units if u.short_name in own]
