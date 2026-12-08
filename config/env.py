"""Small helpers for reading settings from environment variables.

Why this file exists:
    All configuration (database, secret key, debug, hosts, file locations)
    comes from environment variables, so the same code runs on a laptop,
    one server or several servers without editing any Python file.
    See docs/development/DECISIONS.md D-11.

For convenience in development, a `.env` file next to manage.py is read
first (copy `.env.example` to `.env`). A variable that is already set in the
real environment always wins over the `.env` file. In production, set the
variables through the service manager instead of using a `.env` file.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


def load_env_file(path):
    """Read KEY=VALUE lines from `path` into os.environ (if the file exists).

    Blank lines and lines starting with # are ignored. Existing environment
    variables are never overwritten.
    """
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def get_str(name, default=None):
    """Return a text setting. With no default, the variable is required."""
    value = os.environ.get(name)
    if value is None or value == '':
        if default is None:
            raise ImproperlyConfigured(
                f"Environment variable {name} is not set. "
                f"Add it to your .env file (see .env.example)."
            )
        return default
    return value


def get_bool(name, default=False):
    """Return True for 1/true/yes/on (any case), otherwise False."""
    value = os.environ.get(name)
    if value is None or value == '':
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def get_int(name, default):
    """Return a whole-number setting."""
    value = os.environ.get(name)
    if value is None or value == '':
        return default
    return int(value)


def get_list(name, default=''):
    """Return a comma-separated setting as a list, ignoring empty items."""
    value = os.environ.get(name, default)
    return [item.strip() for item in value.split(',') if item.strip()]
