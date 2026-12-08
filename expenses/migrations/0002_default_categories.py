"""The expense categories from REQUIREMENTS.md EX-01. Reference data, not
demo data: safe on every database. More can be added in the admin.
Salary/bonus needs an employee (owner, 2026-12-08)."""

from django.db import migrations

CATEGORIES = ['Rent', 'Salary/bonus', 'Utilities', 'Transport', 'Marketing', 'Supplies', 'Maintenance', 'Misc']


def add_categories(apps, schema_editor):
    ExpenseCategory = apps.get_model('expenses', 'ExpenseCategory')
    for name in CATEGORIES:
        ExpenseCategory.objects.get_or_create(name=name, defaults={'needs_employee': name == 'Salary/bonus'})


class Migration(migrations.Migration):
    dependencies = [('expenses', '0001_initial')]
    operations = [migrations.RunPython(add_categories, migrations.RunPython.noop)]
