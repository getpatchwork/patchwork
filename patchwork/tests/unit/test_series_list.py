# Patchwork - automated patch tracking system
# SPDX-License-Identifier: GPL-2.0-or-later

from types import SimpleNamespace

from django.test import SimpleTestCase

from patchwork.templatetags.series import series_tags


class SeriesTagRenderingTest(SimpleTestCase):
    def test_tag_text_is_escaped(self):
        tag = SimpleNamespace(name='<script>', abbrev='<x')

        rendered = series_tags([(tag, True)])

        self.assertIn('&lt;script&gt;', rendered)
        self.assertIn('&lt;x', rendered)
        self.assertNotIn('<script>', rendered)
