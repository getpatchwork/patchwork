# Patchwork - automated patch tracking system
# Copyright (C) 2026 Angelo Compagnucci <angelo.compagnucci@gmail.com>
#
# SPDX-License-Identifier: GPL-2.0-or-later

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db.models import Q

from patchwork.models import Patch
from patchwork.models import Priority
from patchwork.models import Project
from patchwork.models import get_initial_patch_priority


class Command(BaseCommand):
    help = (
        'Match the subject of existing patches against the priority '
        'regexes, as for new patches, in the projects using priorities. Only '
        'patches without a priority or at the default priority change.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'projects',
            nargs='*',
            metavar='LINKNAME',
            help='projects to scan (default: all)',
        )
        parser.add_argument(
            '--archived',
            action='store_true',
            help='scan archived patches too',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='only list the patches that would change',
        )

    def handle(self, *args, **options):
        default = Priority.objects.filter(default=True).first()
        patches = Patch.objects.filter(project__use_priorities=True).filter(
            Q(priority=default) | Q(priority__isnull=True)
        )
        if options['projects']:
            found = Project.objects.filter(
                linkname__in=options['projects'], use_priorities=True
            ).values_list('linkname', flat=True)
            missing = set(options['projects']) - set(found)
            if missing:
                raise CommandError(
                    'No such projects using priorities: %s'
                    % ', '.join(sorted(missing))
                )
            patches = patches.filter(project__linkname__in=options['projects'])
        if not options['archived']:
            patches = patches.filter(archived=False)

        priorities = list(Priority.objects.order_by('-value'))
        changes = {}
        for patch in patches.only('id', 'name', 'priority').iterator():
            priority = get_initial_patch_priority(patch.name, priorities)
            if (priority and priority.id) != patch.priority_id:
                patch.priority = priority
                changes.setdefault(priority, []).append(patch)

        for priority, matches in changes.items():
            if options['dry_run']:
                for patch in matches:
                    self.stdout.write(
                        '%d %s: %s' % (patch.id, priority, patch.name)
                    )
            self.stdout.write('%s: %d patches' % (priority, len(matches)))

        if not options['dry_run']:
            # bulk_update() skips save(): no tag recount, no events
            Patch.objects.bulk_update(
                [patch for matches in changes.values() for patch in matches],
                ['priority'],
                batch_size=500,
            )
