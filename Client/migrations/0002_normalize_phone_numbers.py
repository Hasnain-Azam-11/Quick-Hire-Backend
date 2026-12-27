from collections import defaultdict

from django.db import migrations

from Client.utils import normalize_phone


def normalize_existing_phones(apps, schema_editor):
    ClientProfile = apps.get_model('Client', 'ClientProfile')

    normalized_updates = []
    seen = defaultdict(list)
    invalid_rows = []

    for profile in ClientProfile.objects.all().order_by('id'):
        raw_phone = profile.phone_number
        try:
            normalized = normalize_phone(raw_phone)
        except ValueError as exc:
            invalid_rows.append((profile.id, raw_phone, str(exc)))
            continue

        if normalized is not None:
            seen[normalized].append(profile.id)

        if normalized != raw_phone:
            normalized_updates.append((profile, normalized))

    duplicates = {phone: ids for phone, ids in seen.items() if len(ids) > 1}

    errors = []
    if invalid_rows:
        details = "; ".join(
            f"ClientProfile(id={pid}, phone={raw!r}): {msg}"
            for pid, raw, msg in invalid_rows
        )
        errors.append(f"Invalid phone numbers found: {details}")

    if duplicates:
        details = "; ".join(
            f"{phone} -> ClientProfile IDs {ids}"
            for phone, ids in sorted(duplicates.items())
        )
        errors.append(f"Duplicate normalized phone numbers found: {details}")

    if errors:
        raise RuntimeError(
            "Cannot apply unique phone_number constraint. Fix these records first "
            "(no data was deleted): " + " | ".join(errors)
        )

    for profile, normalized in normalized_updates:
        profile.phone_number = normalized
        profile.save(update_fields=['phone_number'])


class Migration(migrations.Migration):

    dependencies = [
        ('Client', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(normalize_existing_phones, migrations.RunPython.noop),
    ]
