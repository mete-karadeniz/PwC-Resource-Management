"""A copy of the SQLite database every day, in instance/yedekler. The newest 14 are kept; copies made by hand are never
touched.

Copies are made with SQLite's own backup, which is safe while people work. With another database, backups belong to its
server."""

import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime

KEEP, NAME = 14, re.compile(r'gunluk-\d{4}-\d{2}-\d{2}\.db')
_lock = threading.Lock()


def database_file(app):
    from database import db

    with app.app_context():
        url = db.engine.url
    return url.database if url.get_backend_name() == 'sqlite' and url.database not in (None, '', ':memory:') else None


def folder_of(path):
    return os.path.join(os.path.dirname(os.path.abspath(path)), 'yedekler')


def daily_copies(path):
    folder = folder_of(path)
    return sorted(name for name in os.listdir(folder) if NAME.fullmatch(name)) if os.path.isdir(folder) else []


def copy_database(source, target):
    draft = target + '.yarim'
    try:
        with closing(sqlite3.connect(source, timeout=30)) as old, closing(sqlite3.connect(draft)) as new:
            old.backup(new)
            if new.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Yedek okunamıyor.')
        os.replace(draft, target)
    finally:
        if os.path.exists(draft):
            os.remove(draft)


def back_up(path, today=None, again=False):
    """Makes the copy of today unless there is one, then removes the oldest daily copies. Returns its file name."""
    with _lock:
        folder, name = folder_of(path), f'gunluk-{today or date.today()}.db'
        if again or name not in daily_copies(path):
            os.makedirs(folder, exist_ok=True)
            copy_database(path, os.path.join(folder, name))
            for old in daily_copies(path)[:-KEEP]:
                os.remove(os.path.join(folder, old))
        return name


def last_copy(app):
    """(when, how many) for the settings page; (None, 0) without copies, None when the database is not SQLite."""
    path = database_file(app)
    if path is None:
        return None
    names = daily_copies(path)
    return (
        (datetime.fromtimestamp(os.path.getmtime(os.path.join(folder_of(path), names[-1]))), len(names))
        if names
        else (None, 0)
    )


def keep_copies(app):
    """Looks every hour, also right away: an app that is started each morning gets its copy too."""
    path, stop = database_file(app), threading.Event()
    if path is None:
        return None

    def run():
        while True:
            try:
                back_up(path)
            except Exception as exc:
                app.logger.error('Günlük yedek alınamadı: %s', exc)
            if stop.wait(3600):
                return

    threading.Thread(target=run, daemon=True, name='gunluk-yedek').start()
    return stop
