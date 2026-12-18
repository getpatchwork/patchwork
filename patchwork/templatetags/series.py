# Patchwork - automated patch tracking system
# Copyright (C) 2008 Jeremy Kerr <jk@ozlabs.org>
#
# SPDX-License-Identifier: GPL-2.0-or-later

from django import template
from django.utils.html import format_html
from django.utils.html import format_html_join
from django.utils.safestring import mark_safe

from patchwork.filters import SeriesFilter, StateFilter
from patchwork.models import Check


register = template.Library()


@register.filter(name='series_checks')
def series_checks(checks):
    """Render aggregated per-series check counts (S/W/F).

    Mirrors the patch_checks filter, but operates on a {state: count}
    mapping accumulated over a whole series instead of a single patch.
    """

    required = [Check.STATE_SUCCESS, Check.STATE_WARNING, Check.STATE_FAIL]
    titles = ['Success', 'Warning', 'Fail']

    check_elements = []
    all_empty = True
    for state in required:
        if checks.get(state, 0):
            all_empty = False
            break

    for state in required[::-1]:
        if checks.get(state, 0):
            color = dict(Check.STATE_CHOICES).get(state)
            count = str(checks[state])
        else:
            if all_empty:
                color = 'nochecks'
            else:
                color = ''
            count = '-'

        check_elements.append(
            f'<span class="patchlistchecks {color}">{count}</span>'
        )

    check_elements.reverse()

    # titles are hardcoded strings; check_elements contain hardcoded CSS class
    # names and integer counts
    return mark_safe(  # noqa: S308
        '<span title="%s">%s</span>'
        % (' / '.join(titles), ''.join(check_elements))
    )


@register.filter(name='series_tags')
def series_tags(tag_summary):
    """Render per-series tag presence (the A/C/F/R/T column).

    tag_summary is a list of (tag, present) pairs; a tag is shown only when
    every patch in the series carries it (the AND rule), otherwise a dash.
    """

    elements = []
    titles = []

    for tag, present in tag_summary:
        titles.append(tag.name)
        if present:
            elements.append(tag.abbrev)
        else:
            elements.append('-')

    rendered_elements = format_html_join(
        ' ', '{}', ((item,) for item in elements)
    )
    return format_html(
        '<span title="{}">{}</span>', ' / '.join(titles), rendered_elements
    )


@register.filter(name='series_all_states_qs')
def series_all_states_qs(series_id):
    """Query string linking to one series' patches in every state.

    The patch list shows only action-required states by default, so append
    StateFilter's "any" key to unapply that filter and land on the whole
    series history instead of a filtered subset.
    """
    return '{}={}&{}={}'.format(
        SeriesFilter.param, series_id, StateFilter.param, StateFilter.any_key
    )
