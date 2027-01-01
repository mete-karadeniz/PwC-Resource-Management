"""The icon of a workspace: who may change it, who sees it, and what happens to bad files."""

import io
import os
import struct
import zlib

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from PIL import Image, PngImagePlugin  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import User, Workspace, WorkspaceIcon  # noqa: E402
from schema import init_planner_schema  # noqa: E402

with app.app_context():
    init_planner_schema()
    db.session.add_all([Workspace(id=1, name='A', code='AAAA1111'), Workspace(id=2, name='B', code='BBBB2222')])
    word = generate_password_hash('deneme-sifre-1')
    for name, role, wid in (('a', 'admin', 1), ('r', 'resourcer', 1), ('u', 'user', 1), ('b', 'admin', 2)):
        db.session.add(User(username=name, password=word, display_name=name, role=role, workspace_id=wid))
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'deneme-sifre-1'}).status_code == 302
    return c


def picture(color, size=(400, 200), kind='PNG', **extra):
    target = io.BytesIO()
    Image.new('RGB' if kind == 'JPEG' else 'RGBA', size, color).save(target, kind, **extra)
    return target.getvalue()


def send(c, theme, data, name='ikon.png'):
    return c.post(f'/api/settings/icon/{theme}', data={'file': (io.BytesIO(data), name)})


a, r, u, b = (client(name) for name in 'arub')
red, blue = picture('red'), picture('blue')

page = a.get('/admin/settings').text
assert 'img/app-icon-light.svg' in page and 'img/app-icon-dark.svg' in page and '/workspace-icon/' not in page
assert a.get('/workspace-icon/light').status_code == 404
print('PASS: without an icon of its own a workspace shows the icon of the app.')

for c in (r, u):
    assert send(c, 'light', red).status_code == 403 and c.delete('/api/settings/icon/light').status_code == 403
nobody = app.test_client()
assert send(nobody, 'light', red).status_code == 401 and nobody.get('/workspace-icon/light').status_code == 302
assert send(a, 'light', red).get_json()['success']
page = u.get('/availability').text
assert page.count('/workspace-icon/light?v=') >= 2 and 'app-icon-dark.svg' not in page
assert send(a, 'dark', blue).get_json()['success'] and '/workspace-icon/dark?v=' in u.get('/availability').text
for theme, color in (('light', (255, 0, 0, 255)), ('dark', (0, 0, 255, 255))):
    with Image.open(io.BytesIO(u.get(f'/workspace-icon/{theme}').data)) as shown:
        assert shown.format == 'PNG' and shown.size == (256, 128) and shown.convert('RGBA').getpixel((9, 9)) == color
print('PASS: only an admin changes the icon; everyone in the workspace sees it, one for each theme.')

assert '/workspace-icon/' not in b.get('/admin/settings').text and b.get('/workspace-icon/light').status_code == 404
assert b.delete('/api/settings/icon/light').get_json()['success'] and u.get('/workspace-icon/light').status_code == 200
assert 'workspace-icon' not in nobody.get('/login').text
print('PASS: another workspace and visitors without an account neither see nor remove it.')

with app.app_context():
    kept = [(i.theme, i.mark) for i in WorkspaceIcon.query]
chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
huge = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 50000, 50000, 8, 6, 0, 0, 0)) + chunk(b'IEND', b'')
svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
bad = (b'', b'x', svg, b'<script>alert(1)</script>', red[:60], picture('red', kind='GIF'), huge, b'\0' * (1024 * 1024 + 1))
for data in bad:
    for name in ('ikon.png', 'ikon.svg'):
        answer = send(a, 'light', data, name)
        assert answer.status_code == 400 and not answer.get_json()['success'], data[:20]
assert a.post('/api/settings/icon/light', data={}).status_code == 400 and send(a, 'x', red).status_code == 404
with app.app_context():
    assert kept == [(i.theme, i.mark) for i in WorkspaceIcon.query]
print('PASS: SVG, GIF, broken, huge and other files are refused, and the old icon stays.')

note = PngImagePlugin.PngInfo()
note.add_text('Comment', 'GIZLI-NOT')
assert send(a, 'light', picture('red', pnginfo=note) + b'<script>GIZLI-EK</script>').get_json()['success']
exif = Image.Exif()
exif[0x010E] = 'GIZLI-EXIF'
assert send(a, 'dark', picture('blue', kind='JPEG', exif=exif), 'ikon.jpg').get_json()['success']
for theme in ('light', 'dark'):
    assert b'GIZLI' not in u.get(f'/workspace-icon/{theme}').data
print('PASS: hidden texts, camera data and anything behind the picture are thrown away.')

mark = u.get('/availability').text.split('/workspace-icon/light?v=')[1][:12]
answer = u.get(f'/workspace-icon/light?v={mark}')
assert answer.headers['Cache-Control'] == 'private, max-age=31536000, immutable' and answer.mimetype == 'image/png'
assert u.get('/workspace-icon/light?v=eski').headers['Cache-Control'] == 'private, no-cache'
for theme in ('light', 'dark'):
    assert a.delete(f'/api/settings/icon/{theme}').get_json()['success']
assert 'app-icon-light.svg' in u.get('/availability').text
print('PASS: browsers keep an icon until it changes, and removing it brings back the icon of the app.')
