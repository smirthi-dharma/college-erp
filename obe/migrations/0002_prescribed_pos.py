"""Load the prescribed NBA PO sets (obe/reference.json) into every college's schema. Read-only for colleges."""
import json
from pathlib import Path

from django.db import migrations


def load(apps, schema_editor):
    ProgrammeOutcome = apps.get_model('obe', 'ProgrammeOutcome')
    reference = json.loads((Path(__file__).resolve().parent.parent / 'reference.json').read_text(encoding='utf-8'))
    for set_code, po_set in reference['po_sets'].items():
        for order, o in enumerate(po_set['outcomes'], start=1):
            ProgrammeOutcome.objects.get_or_create(po_set=set_code, code=o['code'], kind='PO',
                                                   defaults={'title': o['title'], 'statement': o['statement'], 'order': order})


class Migration(migrations.Migration):
    dependencies = [('obe', '0001_initial')]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
