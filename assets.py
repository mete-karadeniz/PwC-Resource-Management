"""Addresses of static files carry a mark of their content. Browsers keep a file for good and still get a new one at
once after an update."""

import gzip
import hashlib
import os
import time

from flask import request

_marks, _version = {}, [0, '']


def mark(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    known = _marks.get(path)
    if known is None or known[0] != (info.st_mtime_ns, info.st_size):
        with open(path, 'rb') as file:
            known = _marks[path] = ((info.st_mtime_ns, info.st_size), hashlib.sha256(file.read()).hexdigest()[:10])
    return known[1]


def version(folder):
    """One mark for all scripts and styles, looked at once every ten seconds. Pages left open notice by it that the app
    was updated."""
    if not _version[1] or time.monotonic() - _version[0] > 10:
        files = sorted(
            entry.path for part in ('js', 'css') for entry in os.scandir(os.path.join(folder, part)) if entry.is_file()
        )
        _version[:] = (
            time.monotonic(),
            hashlib.sha256(''.join(mark(path) or '' for path in files).encode()).hexdigest()[:10],
        )
    return _version[1]


def compress(app):
    """Large pages and answers travel packed: a plan of 1,000 people is 40 MB of very repetitive text."""

    @app.after_request
    def pack(response):
        if (
            response.mimetype in ('text/html', 'application/json')
            and response.status_code == 200
            and not response.direct_passthrough
            and not response.is_streamed
            and 'Content-Encoding' not in response.headers
        ):
            response.vary.add('Accept-Encoding')
            if 'gzip' in request.accept_encodings and len(body := response.get_data()) > 4096:
                response.set_data(gzip.compress(body, 4))
                response.headers['Content-Encoding'] = 'gzip'
        return response


def mark_assets(app):
    @app.url_defaults
    def add_mark(endpoint, values):
        if endpoint == 'static' and values.get('filename') and 'v' not in values:
            found = mark(os.path.join(app.static_folder, values['filename']))
            if found:
                values['v'] = found

    @app.after_request
    def keep(response):
        if request.endpoint == 'static' and request.args.get('v') and response.status_code in (200, 304):
            current = mark(os.path.join(app.static_folder, request.view_args['filename']))
            if current == request.args['v']:
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        elif '/api/' in request.path:
            response.headers['X-App-Version'] = version(app.static_folder)
        return response

    app.jinja_env.globals['app_version'] = lambda: version(app.static_folder)
