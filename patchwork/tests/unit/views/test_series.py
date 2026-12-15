# Patchwork - automated patch tracking system
# SPDX-License-Identifier: GPL-2.0-or-later

from django.test import TestCase
from django.urls import reverse

from patchwork.tests.utils import create_patch
from patchwork.tests.utils import create_person
from patchwork.tests.utils import create_project
from patchwork.tests.utils import create_series
from patchwork.tests.utils import create_state
from patchwork.tests.utils import create_user


class SeriesListTest(TestCase):
    def setUp(self):
        self.project = create_project()
        self.submitter = create_person()
        self.actionable = create_state(action_required=True)
        self.closed = create_state(action_required=False)
        self.reviewer = create_user()

    def _series(self, name, version):
        return create_series(
            project=self.project,
            submitter=self.submitter,
            name=name,
            version=version,
        )

    def _url(self):
        return reverse('series-list', args=[self.project.linkname])

    def test_latest_version_hint(self):
        old = self._series('A series', 1)
        new = self._series('A series', 2)
        create_patch(series=old, state=self.actionable)
        create_patch(series=new, state=self.actionable)

        response = self.client.get(self._url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '(v2 available)')

    def test_default_count_is_distinct_series(self):
        series = self._series('With multiple patches', 1)
        create_patch(series=series, state=self.actionable)
        create_patch(series=series, state=self.actionable)
        self._series('No actionable patches', 1)

        response = self.client.get(self._url())

        self.assertEqual(response.context['page'].paginator.count, 1)

    def test_archive_filter_matches_patch_list_default(self):
        active = self._series('Active', 1)
        create_patch(series=active, state=self.actionable, archived=False)

        archived = self._series('SERIES_ONLY_ARCHIVED', 1)
        create_patch(series=archived, state=self.actionable, archived=True)

        response = self.client.get(self._url())

        self.assertContains(response, 'Active')
        self.assertNotContains(response, 'SERIES_ONLY_ARCHIVED')
        self.assertEqual(response.context['page'].paginator.count, 1)

    def test_archive_filter_choices(self):
        active = self._series('Active', 1)
        create_patch(series=active, state=self.actionable, archived=False)

        archived = self._series('SERIES_ONLY_ARCHIVED', 1)
        create_patch(series=archived, state=self.actionable, archived=True)

        response = self.client.get(self._url(), {'archive': 'true'})

        self.assertContains(response, 'SERIES_ONLY_ARCHIVED')
        self.assertNotContains(response, 'Active')
        self.assertEqual(response.context['page'].paginator.count, 1)

        response = self.client.get(self._url(), {'archive': 'both'})

        self.assertContains(response, 'SERIES_ONLY_ARCHIVED')
        self.assertContains(response, 'Active')
        self.assertEqual(response.context['page'].paginator.count, 2)

    def test_default_status_and_archive_match_the_same_patch(self):
        series = self._series('Mixed status and archive', 1)
        create_patch(series=series, state=self.actionable, archived=True)
        create_patch(series=series, state=self.closed, archived=False)

        response = self.client.get(self._url())

        self.assertNotContains(response, 'Mixed status and archive')
        self.assertEqual(response.context['page'].paginator.count, 0)

    def test_default_status_and_delegate_filters_intersect(self):
        matching = self._series('Matching', 1)
        create_patch(series=matching, state=self.actionable)
        create_patch(
            series=matching, state=self.closed, delegate=self.reviewer
        )

        closed_only = self._series('Closed', 1)
        create_patch(
            series=closed_only, state=self.closed, delegate=self.reviewer
        )

        response = self.client.get(
            self._url(), {'delegate': self.reviewer.username}
        )

        self.assertContains(response, 'Matching')
        self.assertNotContains(response, 'Closed')

    def test_delegate_filter_can_match_an_archived_patch(self):
        series = self._series('Delegate on archived patch', 1)
        create_patch(series=series, state=self.actionable, archived=False)
        create_patch(
            series=series,
            state=self.closed,
            archived=True,
            delegate=self.reviewer,
        )

        response = self.client.get(
            self._url(), {'delegate': self.reviewer.username}
        )

        self.assertContains(response, 'Delegate on archived patch')
        self.assertEqual(response.context['page'].paginator.count, 1)
