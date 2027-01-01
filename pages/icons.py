"""The icon of a workspace, one for the light and one for the dark theme. Without one, the icon of the app is shown.

Uploads are drawn again as a small PNG, so nothing of the sent file itself is kept or handed out. SVG is refused: it can
carry scripts."""

import hashlib
import io
import warnings

from flask import Response, abort, jsonify, request, url_for
from flask_login import current_user, login_required
from PIL import Image, ImageOps

from access import ws_id
from bookings import admin_required
from core import app
from database import db
from hub import main_url
from models import WorkspaceIcon

THEMES = {'light': 'Gündüz', 'dark': 'Gece'}
FILE_LIMIT, MAX_SIDE, KEPT_SIDE = 1024 * 1024, 4096, 256
FORMATS = ('PNG', 'JPEG', 'WEBP')


def redraw(data):
    """The picture as a PNG of at most KEPT_SIDE pixels. ValueError says what is wrong with the file."""
    if len(data) > FILE_LIMIT:
        raise ValueError('İkon en fazla 1 MB olmalı.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            # Only the header is read here; the size is checked before any pixel is.
            with Image.open(io.BytesIO(data), formats=FORMATS) as picture:
                if max(picture.size) > MAX_SIDE:
                    raise ValueError(f'İkonun bir kenarı en fazla {MAX_SIDE} piksel olabilir.')
                picture = ImageOps.exif_transpose(picture).convert('RGBA')
        picture.thumbnail((KEPT_SIDE, KEPT_SIDE), Image.Resampling.LANCZOS)
        clean = Image.new('RGBA', picture.size)  # A new picture carries no place, camera or text of the old one.
        clean.paste(picture)
        target = io.BytesIO()
        clean.save(target, 'PNG', optimize=True)
    except ValueError as exc:
        if str(exc).startswith('İkon'):
            raise
        raise ValueError('Dosya okunamadı. PNG, JPG veya WebP seç.') from exc
    except (OSError, SyntaxError, MemoryError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('Dosya okunamadı. PNG, JPG veya WebP seç.') from exc
    return target.getvalue()


def own_icons():
    """{theme: mark of its content} for the workspace of the account."""
    return dict(
        db.session.query(WorkspaceIcon.theme, WorkspaceIcon.mark).filter(WorkspaceIcon.workspace_id == ws_id()).all()
    )


@app.context_processor
def brand_context():
    """brand: the address of the icon for each theme. With only one icon, both themes use it."""
    own = own_icons() if current_user.is_authenticated else {}
    brand = {}
    for theme, other in (('light', 'dark'), ('dark', 'light')):
        found = theme if theme in own else other if other in own else None
        brand[theme] = (
            main_url('workspace_icon', theme=found, v=own[found])
            if found
            else url_for('static', filename=f'img/app-icon-{theme}.svg')
        )
    return dict(brand=brand, own_icons=own, icon_themes=THEMES)


@app.get('/workspace-icon/<theme>')
@login_required
def workspace_icon(theme):
    icon = db.session.get(WorkspaceIcon, (ws_id(), theme)) if theme in THEMES else None
    if icon is None:
        abort(404)
    response = Response(icon.data, mimetype='image/png')
    # The address changes with the content. Private: another workspace has its own icon at the same address.
    response.headers['Cache-Control'] = (
        'private, max-age=31536000, immutable' if request.args.get('v') == icon.mark else 'private, no-cache'
    )
    return response


@app.post('/api/settings/icon/<theme>')
@admin_required
def save_icon(theme):
    if theme not in THEMES:
        return jsonify(success=False, error='Tema bulunamadı.'), 404
    if request.content_length and request.content_length > FILE_LIMIT + 65536:
        return jsonify(success=False, error='İkon en fazla 1 MB olmalı.'), 400
    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify(success=False, error='Önce bir resim seç.'), 400
    try:
        data = redraw(upload.stream.read(FILE_LIMIT + 1))
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    db.session.merge(
        WorkspaceIcon(workspace_id=ws_id(), theme=theme, data=data, mark=hashlib.sha256(data).hexdigest()[:12])
    )
    db.session.commit()
    return jsonify(success=True)


@app.delete('/api/settings/icon/<theme>')
@admin_required
def remove_icon(theme):
    WorkspaceIcon.query.filter_by(workspace_id=ws_id(), theme=theme).delete()
    db.session.commit()
    return jsonify(success=True)
