# SPDX-License-Identifier: GPL-2.0-or-later

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('patchwork', '0053_series_ordering_indexes'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='patch',
            index=models.Index(
                fields=['project', 'state', 'series'],
                name='patch_proj_state_series_idx',
            ),
        ),
    ]
