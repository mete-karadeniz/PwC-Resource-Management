"""Starts the application behind Cloudflare Tunnel: python production_server.py

Only this computer can reach the port; visitors come in through the tunnel, over HTTPS."""

import os

# These are read while the app is imported, so they come first. A value set on the server wins.
os.environ.setdefault('HTTPS', '1')
os.environ.setdefault('PROXY', '1')
os.environ.setdefault('NEW_WORKSPACES', '0')
os.environ.setdefault('DEMO_NOTICE', '1')

from waitress import serve  # noqa: E402

from app import app  # noqa: E402
from backup import keep_copies  # noqa: E402
from models import User  # noqa: E402
from schema import init_planner_schema  # noqa: E402

HOST, PORT = '127.0.0.1', int(os.environ.get('PORT', 8001))


def main():
    with app.app_context():
        init_planner_schema()
        # The first password is shown once, on a terminal. A service has none, so the first account is not made here.
        if not User.query.first():
            raise SystemExit('Henüz hesap yok. Önce bir kez "python app.py" ile ilk kurulumu yap.')
    keep_copies(app)
    print(f'RP Tool: http://{HOST}:{PORT}', flush=True)
    # ProxyFix in core.py reads the X-Forwarded headers, so waitress must leave them in place.
    serve(app, host=HOST, port=PORT, threads=8, clear_untrusted_proxy_headers=False)


if __name__ == '__main__':
    main()
