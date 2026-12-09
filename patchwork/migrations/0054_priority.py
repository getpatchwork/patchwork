# SPDX-License-Identifier: GPL-2.0-or-later

import django.core.validators
import django.db.models.deletion
import patchwork.models
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('patchwork', '0053_series_ordering_indexes'),
    ]

    operations = [
        migrations.CreateModel(
            name='Priority',
            fields=[
                (
                    'id',
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('name', models.CharField(max_length=100, unique=True)),
                ('slug', models.SlugField(max_length=100, unique=True)),
                (
                    'value',
                    models.PositiveSmallIntegerField(
                        help_text='Higher values are listed first.',
                        unique=True,
                    ),
                ),
                (
                    'color',
                    models.CharField(
                        default='#777777',
                        help_text='Label color, as #rrggbb.',
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                '^#[0-9a-fA-F]{6}$', 'Use an #rrggbb color.'
                            )
                        ],
                    ),
                ),
                (
                    'subject_match',
                    models.CharField(
                        blank=True,
                        help_text='Regex matched against the name of new '
                        'patches, prefixes such as "[v2,1/3]" included, with '
                        'the IGNORECASE flag. A new patch gets the highest '
                        'priority that matches, or the default one.',
                        max_length=255,
                        validators=[patchwork.models.validate_regex_compiles],
                    ),
                ),
                (
                    'default',
                    models.BooleanField(
                        default=False, help_text='The priority of new patches.'
                    ),
                ),
            ],
            options={
                'verbose_name_plural': 'Priorities',
                'ordering': ['value'],
            },
        ),
        migrations.AddField(
            model_name='project',
            name='use_priorities',
            field=models.BooleanField(
                default=False,
                help_text='Enable patch priorities. Run the matchpriorities '
                'command after enabling them to give existing patches a '
                'priority.',
            ),
        ),
        migrations.AddField(
            model_name='patch',
            name='priority',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to='patchwork.priority',
            ),
        ),
    ]
