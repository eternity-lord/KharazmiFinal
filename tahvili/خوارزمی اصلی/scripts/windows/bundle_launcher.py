"""Entry point for the Windows bundle; no implicit database or secret defaults."""
import argparse
import json
import os
import sqlite3
import sys
import threading
from contextlib import closing
from pathlib import Path


def binding_for_database(database, requested):
    if requested not in ('127.0.0.1', '0.0.0.0'):
        raise ValueError('Unsupported binding')
    path = Path(database)
    if not path.exists():
        return '127.0.0.1'
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as connection:
        has_admin = connection.execute("""
            SELECT EXISTS(SELECT 1 FROM users
            WHERE lower(trim(coalesce(role, ''))) = 'admin'
               OR lower(trim(coalesce(sub_role, ''))) = 'admin'
               OR (trim(coalesce(role, '')) = '' AND trim(coalesce(sub_role, '')) = ''))
        """).fetchone()[0]
    return requested if has_admin else '127.0.0.1'


def _configure(data_dir):
    from dotenv import load_dotenv
    from sqlalchemy.engine import make_url

    root = Path(data_dir).resolve()
    if not root.is_dir():
        raise ValueError('Data directory does not exist')
    config = root / '.env'
    if config.is_file():
        # Never let inherited machine/service settings silently override the
        # persisted install configuration, including its binding and JWT.
        for name in ('ENV', 'DATABASE_URL', 'JWT_SECRET_KEY', 'PORT', 'KHARAZMI_BIND_ADDRESS'):
            os.environ.pop(name, None)
        load_dotenv(config, override=True)
    if os.environ.get('ENV', '').lower() != 'production' or not os.environ.get('JWT_SECRET_KEY'):
        raise ValueError('Production environment and JWT secret are required')
    url = make_url(os.environ.get('DATABASE_URL', ''))
    if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:' or url.query:
        raise ValueError('A file-based SQLite database is required')
    database = Path(url.database)
    if not database.is_absolute() or database.resolve().parent != root:
        raise ValueError('Database must be directly inside the data directory')
    os.environ['KHARAZMI_UPLOAD_ROOT'] = str(root / 'uploads')
    return database.resolve()


def _create_admin():
    import create_first_admin

    # A redirected pipe is used by the installer/CI. Never use command-line
    # arguments, environment variables or files for interactive credentials.
    if not sys.stdin.isatty():
        def read_hidden(_prompt):
            value = sys.stdin.readline()
            if not value:
                raise EOFError('Incomplete input')
            return value.rstrip('\r\n')
        create_first_admin._hidden = read_hidden
    return create_first_admin.main()



def _reset_password():
    import getpass

    import reset_user_password

    def read_pipe(_prompt):
        value = sys.stdin.readline()
        if not value:
            raise EOFError('Incomplete input')
        return value.rstrip('\r\n')

    mobile = getpass.getpass('Account mobile (hidden): ') if sys.stdin.isatty() else read_pipe('')
    original_argv = sys.argv
    original_hidden = reset_user_password._hidden_password
    had_input = hasattr(reset_user_password, 'input')
    original_input = getattr(reset_user_password, 'input', None)
    try:
        sys.argv = ['reset_user_password', mobile]
        if not sys.stdin.isatty():
            reset_user_password._hidden_password = read_pipe
            reset_user_password.input = read_pipe
        return reset_user_password.main()
    finally:
        sys.argv = original_argv
        reset_user_password._hidden_password = original_hidden
        if had_input:
            reset_user_password.input = original_input
        elif hasattr(reset_user_password, 'input'):
            del reset_user_password.input


def stop_on_service_input(server, stream):
    # Only the service's inherited private stdin pipe controls shutdown.
    for line in stream:
        if line.strip() == 'STOP':
            break
    server.should_exit = True


def main(argv=None):
    # Frozen Python may ignore PYTHONUNBUFFERED and PYTHONUTF8. The service
    # wrapper decodes its pipes as UTF-8; a legacy code page must not let a
    # Persian diagnostic raise UnicodeEncodeError inside an API handler.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace',
                               line_buffering=True, write_through=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--service-stdio', action='store_true')
    parser.add_argument('--update-version')
    parser.add_argument('--rounding-session-id', type=int, help='Internal session ID; omit to preview all sessions')
    parser.add_argument('--confirm-rounding', help='Fingerprint from an unchanged rounding preview')
    parser.add_argument('command', choices=('serve', 'first-admin', 'reset-password', 'check-update',
                                             'download-update', 'round-old-sessions'))
    args = parser.parse_args(argv)
    try:
        if args.command in ('check-update', 'download-update'):
            from services.release_updates import updater_cli

            return updater_cli(args)
        database = _configure(args.data_dir)
        os.environ.setdefault('KHARAZMI_UPDATES_ENABLED', '1')
        os.environ['KHARAZMI_SESSION_ROUNDING'] = 'nearest_1000'
        if args.command == 'round-old-sessions':
            from services.legacy_session_rounding import run

            if args.service_stdio or (args.rounding_session_id is not None and args.rounding_session_id <= 0):
                raise ValueError('Invalid maintenance arguments')
            try:
                report = run(database, session_id=args.rounding_session_id, confirmation=args.confirm_rounding)
            except ValueError:
                print('Rounding not applied. Preview again before confirming.', file=sys.stderr)
                return 1
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.command in ('first-admin', 'reset-password'):
            if args.service_stdio:
                raise ValueError('Invalid service mode')
            return _create_admin() if args.command == 'first-admin' else _reset_password()
        import uvicorn

        import main as server

        @server.app.get('/_installer/health', include_in_schema=False)
        def installer_health():
            return {'status': 'ok'}

        host = binding_for_database(database, os.environ.get('KHARAZMI_BIND_ADDRESS', '0.0.0.0'))
        port = int(os.environ.get('PORT', '8000'))
        if not 1 <= port <= 65535:
            raise ValueError('Invalid port')
        runner = uvicorn.Server(uvicorn.Config(server.app, host=host, port=port, access_log=False))
        if args.service_stdio:
            threading.Thread(target=stop_on_service_input, args=(runner, sys.stdin), daemon=True).start()
        try:
            runner.run()
        finally:
            server.models.engine.dispose()
        return 0
    except Exception:
        # Do not disclose environment, connection strings or credentials.
        print('Server launcher failed. Check configuration and startup diagnostics.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
