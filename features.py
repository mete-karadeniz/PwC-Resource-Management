"""Parts of the app a workspace can do without. An admin switches them in the settings; everything is on until then."""

import json

from flask import Blueprint, abort, jsonify, request

from access import ws_id
from bookings import admin_required
from database import db
from models import AppSettings, PersonSkill, Skill, next_position

FEATURES = {
    'skills': ('Yetkinlikler', 'Kişilere etiket eklenir, Kişi Bul bu etiketlere göre arar.'),
    'warnings': ('Erken uyarı', 'Uyarılar sayfasında önümüzdeki haftalarda aşırı dolu ve boş kalanlar görünür.'),
    'drafts': ('Otomatik taslak plan', 'Bekleyen talepleri kişilere dağıtan bir senaryo hazırlar.'),
    'task_report': ('Budget / actual raporu', 'Görevli Hub gruplarına saatini aşan işlerin raporu eklenir.'),
}
features = Blueprint('features', __name__)


def feature_on(key):
    raw = AppSettings.get(ws_id(), 'features_off', '')
    return key not in (json.loads(raw) if raw else [])


def need_feature(key):
    if not feature_on(key):
        abort(404)


@features.app_context_processor
def feature_context():
    return dict(feature_on=feature_on, all_features=FEATURES)


@features.post('/api/features')
@admin_required
def save_features():
    data = request.get_json(silent=True)
    chosen = data.get('on') if isinstance(data, dict) else None
    if not isinstance(chosen, list) or not set(map(str, chosen)) <= FEATURES.keys():
        return jsonify(success=False, error='Geçersiz istek.'), 400
    AppSettings.set(ws_id(), 'features_off', json.dumps([key for key in FEATURES if key not in chosen]))
    return jsonify(success=True)


# ============ SKILLS ============


def all_skills():
    return (
        Skill.query.filter_by(workspace_id=ws_id()).order_by(Skill.sort_order, Skill.name).all()
        if feature_on('skills')
        else []
    )


def skill_name(data, current=None):
    name = ' '.join(data['name'].split())
    if not 1 <= len(name) <= 60 or '|' in name:
        raise ValueError('Yetkinlik adı 1–60 karakter olmalı ve | içermemeli.')
    if any(
        s.id != current and s.name.casefold() == name.casefold() for s in Skill.query.filter_by(workspace_id=ws_id())
    ):
        raise ValueError('Bu yetkinlik zaten var.')
    return name


@features.post('/api/skill')
@features.post('/api/skill/<int:sid>')
@admin_required
def save_skill(sid=None):
    try:
        name = skill_name(request.get_json(silent=True), sid)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
    if sid:
        Skill.query.filter_by(id=sid, workspace_id=ws_id()).first_or_404().name = name
    else:
        db.session.add(Skill(workspace_id=ws_id(), name=name, sort_order=next_position(Skill, ws_id())))
    db.session.commit()
    return jsonify(success=True)


@features.delete('/api/skill/<int:sid>')
@admin_required
def delete_skill(sid):
    skill = Skill.query.filter_by(id=sid, workspace_id=ws_id()).first_or_404()
    PersonSkill.query.filter_by(skill_id=sid).delete(synchronize_session=False)
    db.session.delete(skill)
    db.session.commit()
    return jsonify(success=True)


def set_skills(person, names):
    """names: skills of this workspace; anything else is an error, so a typing mistake does not disappear."""
    known = {s.name.casefold(): s for s in Skill.query.filter_by(workspace_id=ws_id())}
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise ValueError('Yetkinlikler geçersiz.')
    if missing := [name for name in names if name.casefold() not in known]:
        raise ValueError(f'"{missing[0]}" Ayarlar’daki yetkinlik listesinde yok.')
    chosen = {known[name.casefold()].id for name in names}
    person.skills = [row for row in person.skills if row.skill_id in chosen] + [
        PersonSkill(skill_id=i) for i in chosen - {row.skill_id for row in person.skills}
    ]
