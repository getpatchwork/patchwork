# Patchwork - automated patch tracking system
# Copyright (C) 2026 Angelo Compagnucci <angelo.compagnucci@gmail.com>
#
# SPDX-License-Identifier: GPL-2.0-or-later

from django.test import TestCase

from patchwork.models import Priority
from patchwork.tests.utils import create_patch
from patchwork.tests.utils import create_priorities
from patchwork.tests.utils import create_priority
from patchwork.tests.utils import create_project


class InitialPriorityTest(TestCase):
    def setUp(self):
        self.priorities = create_priorities()
        self.project = create_project(use_priorities=True)

    def test_highest_match(self):
        """A subject matching two regexes gets the highest priority."""
        patch = create_patch(
            project=self.project,
            name='[v2,1/3] package/foo: security bump to 1.2',
        )
        self.assertEqual(patch.priority, self.priorities['security-bump'])

    def test_match(self):
        patch = create_patch(
            project=self.project, name='package/foo: bump to 1.2'
        )
        self.assertEqual(patch.priority, self.priorities['version-bump'])

    def test_default(self):
        patch = create_patch(project=self.project, name='foo: fix build')
        self.assertEqual(patch.priority, self.priorities['medium'])

    def test_explicit(self):
        """A priority given on creation is kept."""
        patch = create_patch(
            project=self.project,
            name='package/foo: bump to 1.2',
            priority=self.priorities['low'],
        )
        self.assertEqual(patch.priority, self.priorities['low'])

    def test_no_default(self):
        self.priorities['medium'].default = False
        self.priorities['medium'].save()

        patch = create_patch(project=self.project, name='foo: fix build')

        self.assertIsNone(patch.priority)

    def test_disabled(self):
        """Projects without priorities don't give one to new patches."""
        patch = create_patch(
            project=create_project(), name='package/foo: bump to 1.2'
        )
        self.assertIsNone(patch.priority)


class DefaultPrioritiesTest(TestCase):
    fixtures = ['default_priorities']

    def test_fixture(self):
        self.assertEqual(
            ['high', 'medium', 'low'],
            [p.slug for p in Priority.objects.order_by('-value')],
        )

        patch = create_patch(project=create_project(use_priorities=True))

        self.assertEqual('medium', patch.priority.slug)


class NoPriorityTest(TestCase):
    def test_no_priorities(self):
        patch = create_patch(project=create_project(use_priorities=True))
        self.assertIsNone(patch.priority)


class PriorityTest(TestCase):
    def test_single_default(self):
        first = create_priority(default=True)
        second = create_priority(default=True)

        first.refresh_from_db()
        self.assertFalse(first.default)
        self.assertTrue(second.default)

    def test_matches(self):
        priority = Priority(subject_match=r'\bbump\b')
        self.assertTrue(priority.matches('foo: BUMP to 1.2'))
        self.assertFalse(priority.matches('foo: bumper'))
        self.assertFalse(Priority().matches('foo: bump'))
