"""The basics every request goes through: the signing key, cookies, headers, requests from other sites, and guessing
passwords.

Signing in with a company account and HTTPS come with the server (IT). Set HTTPS=1 there, so that cookies are only sent
encrypted."""

import hashlib
import os
import secrets
import time
from collections import deque
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_required, login_user
from werkzeug.security import check_password_hash, generate_password_hash

from database import db
from models import SignedOut, User

security = Blueprint('security', __name__)
MIN_PASSWORD = 8
MAX_USERNAME, MAX_PASSWORD = 100, 200
SESSION_DAYS = 14  # Nobody stays signed in longer than this, also with a copied cookie.
WINDOW = 15 * 60  # Wrong attempts are counted for this long,
TRIES, TRIES_ALL = 8, 100  # per account and address, and per address. An office may share one address.
# Pages carry small inline scripts, so those stay allowed; nothing is loaded from or sent to another site.
POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
)
_missing = generate_password_hash(secrets.token_hex(8))
_wrong = {}


def signing_key(folder):
    """The key that signs sessions. Kept in the instance folder, which is not in git, so that a restart signs nobody
    out."""
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    path = os.path.join(folder, 'secret_key')
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        draft = f'{path}.{secrets.token_hex(4)}'
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            file.write(secrets.token_hex(32))
        try:
            os.link(draft, path)  # Only the first of two programs that start together wins.
        except FileExistsError:
            pass
        os.remove(draft)
    with open(path) as file:
        key = file.read().strip()
    if len(key) < 32:
        raise RuntimeError('instance/secret_key bozuk. Dosyayı sil; yeni anahtar oluşur, herkes yeniden giriş yapar.')
    return key


def protect(app):
    https = os.environ.get('HTTPS') == '1'
    app.config.update(
        SECRET_KEY=signing_key(app.instance_path),
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=https,
        REMEMBER_COOKIE_SAMESITE='Lax',
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SECURE=https,
        REMEMBER_COOKIE_DURATION=timedelta(days=SESSION_DAYS),
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
    )
    app.register_blueprint(security)


# ============ EVERY REQUEST ============


def from_elsewhere():
    """Whether a page of another site sent this. Browsers say so themselves; programs without a browser carry no cookies
    to abuse."""
    site = request.headers.get('Sec-Fetch-Site')
    if site:
        return site not in ('same-origin', 'none')
    origin = request.headers.get('Origin')
    return bool(origin) and urlsplit(origin).netloc != request.host


@security.before_app_request
def refuse_other_sites():
    if (request.method not in ('GET', 'HEAD', 'OPTIONS') or request.endpoint == 'logout') and from_elsewhere():
        text = 'Bu istek uygulamanın kendi sayfasından gelmedi.'
        return (jsonify(success=False, error=text) if '/api/' in request.path else text), 403


@security.after_app_request
def headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    response.headers.setdefault('Content-Security-Policy', POLICY)
    if current_app.config['SESSION_COOKIE_SECURE']:
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    if request.endpoint != 'static':
        # A cache between browser and server must never give one person's page to another.
        response.vary.add('Cookie')
        if 'Cache-Control' not in response.headers:
            response.headers['Cache-Control'] = 'private'
    return response


# ============ PASSWORDS ============


def _keys(name):
    return [((request.remote_addr, name.casefold()), TRIES), ((request.remote_addr, None), TRIES_ALL)]


def wait_minutes(name):
    """How many minutes this address has to wait before trying again, or 0."""
    now, wait = time.monotonic(), 0
    for key, limit in _keys(name):
        times = _wrong.get(key)
        while times and now - times[0] > WINDOW:
            times.popleft()
        if times and len(times) >= limit:
            wait = max(wait, WINDOW - (now - times[0]))
        elif times is not None and not times:
            del _wrong[key]
    return int(-(-wait // 60))


def wrong_attempt(name):
    if len(_wrong) > 10000:
        now = time.monotonic()
        for key in [key for key, times in _wrong.items() if not times or now - times[-1] > WINDOW]:
            del _wrong[key]
    for key, limit in _keys(name):
        _wrong.setdefault(key, deque(maxlen=limit)).append(time.monotonic())


def right_attempt(name):
    _wrong.pop((request.remote_addr, name.casefold()), None)


def password_fits(user, password):
    """Takes equally long for a name that does not exist, so that nobody can find out which names do."""
    return check_password_hash(user.password if user else _missing, password) and user is not None


def password_problem(password, username=''):
    if len(password) < MIN_PASSWORD:
        return f'Şifre en az {MIN_PASSWORD} karakter olmalı.'
    if len(password) > MAX_PASSWORD:
        return f'Şifre en fazla {MAX_PASSWORD} karakter olabilir.'
    if password.casefold() == username.casefold() or len(set(password)) < 4:
        return 'Bu şifre çok kolay tahmin edilir. Başka bir şifre seç.'
    return None


def session_mark(user):
    """Part of what a session remembers. It follows the password, so changing that signs out every other browser."""
    return hashlib.sha256(user.password.encode()).hexdigest()[:16]


def new_session(user):
    """What the signed cookie says: the account, the mark of its password, and when and which sign-in this is."""
    return f'{user.id}.{session_mark(user)}.{int(time.time()):x}-{secrets.token_hex(8)}'


def session_user(value):
    """The account of a signed cookie, or None when its password changed, it is too old or it was signed out."""
    number, mark, visit = (value.split('.') + ['', ''])[:3]
    if not number.isdigit() or not visit or time.time() - int(visit.partition('-')[0], 16) > SESSION_DAYS * 86400:
        return None
    user = db.session.get(User, int(number))
    if not user or not secrets.compare_digest(mark, session_mark(user)):
        return None
    return None if db.session.get(SignedOut, visit) else user


def end_session():
    """Signs out on the server too, so that a copy of the cookie stops working."""
    visit = session.get('_user_id', '').rpartition('.')[2]
    SignedOut.query.filter(SignedOut.at < datetime.utcnow() - timedelta(days=SESSION_DAYS)).delete()
    if visit and db.session.get(SignedOut, visit) is None:
        db.session.add(SignedOut(visit=visit))
    db.session.commit()


@security.post('/api/password')
@login_required
def change_password():
    data = request.get_json(silent=True)
    old, new = (data.get('old'), data.get('new')) if isinstance(data, dict) else (None, None)
    if not isinstance(old, str) or not isinstance(new, str):
        return jsonify(success=False, error='Geçersiz istek.'), 400
    wait = wait_minutes(current_user.username)
    if wait:
        return jsonify(success=False, error=f'Çok fazla yanlış deneme. {wait} dakika sonra tekrar dene.'), 429
    if not check_password_hash(current_user.password, old):
        wrong_attempt(current_user.username)
        return jsonify(success=False, error='Şu anki şifren yanlış.'), 400
    problem = password_problem(new, current_user.username) or ('Yeni şifre eskisiyle aynı.' if new == old else None)
    if problem:
        return jsonify(success=False, error=problem), 400
    user = current_user._get_current_object()
    user.password = generate_password_hash(new)
    db.session.commit()
    right_attempt(user.username)
    login_user(user, remember=True)
    return jsonify(success=True)
