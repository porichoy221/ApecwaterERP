"""Print a short summary ("fingerprint") of everything in the database.

Used by the restore drill (deploy/restore_drill.sh): the drill prints the
fingerprint of the live database and of the restored copy, and the two must
be identical. For every table of the ERP it prints the number of rows, the
highest id, and the total of every money/quantity column. If one row or one
taka is missing in the copy, the lines differ.

Usage:  python manage.py data_fingerprint
        DB_NAME=other_db python manage.py data_fingerprint
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import models
from django.db.models import Max, Sum

# Our own apps plus Django's user/permission tables. Sessions are left out
# because they change every time someone logs in or out.
SKIPPED_APPS = {'admin', 'sessions', 'contenttypes', 'staticfiles', 'messages'}
NUMBER_FIELDS = (models.DecimalField, models.IntegerField)


def fingerprint_lines():
    """Return one text line per table, sorted, ready to compare."""
    lines = []
    for model in apps.get_models():
        meta = model._meta
        if meta.app_label in SKIPPED_APPS or not meta.managed:
            continue
        totals = {'rows': model._base_manager.count()}
        if meta.pk.get_internal_type() in ('AutoField', 'BigAutoField'):
            totals['max_id'] = model._base_manager.aggregate(m=Max('pk'))['m']
        number_fields = [
            f.name for f in meta.concrete_fields
            if isinstance(f, NUMBER_FIELDS) and not f.primary_key
        ]
        if number_fields:
            sums = model._base_manager.aggregate(
                **{f'sum_{name}': Sum(name) for name in number_fields}
            )
            totals.update(sums)
        parts = ' '.join(f'{key}={value}' for key, value in sorted(totals.items()))
        lines.append(f'{meta.label}: {parts}')
    return sorted(lines)


class Command(BaseCommand):
    help = 'Print row counts and totals for every table (used by the restore drill).'

    def handle(self, *args, **options):
        for line in fingerprint_lines():
            self.stdout.write(line)
