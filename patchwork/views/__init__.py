# Patchwork - automated patch tracking system
# Copyright (C) 2008 Jeremy Kerr <jk@ozlabs.org>
#
# SPDX-License-Identifier: GPL-2.0-or-later

import json
from collections import defaultdict

from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.db.models import Prefetch, Q

from patchwork.filters import FILTERS, Filters, SERIES_FILTERS
from patchwork.filters import SeriesStateFilter
from patchwork.forms import CreateBundleForm
from patchwork.forms import MultiplePatchForm
from patchwork.models import Bundle
from patchwork.models import BundlePatch
from patchwork.models import Patch
from patchwork.models import Series
from patchwork.models import Project
from patchwork.models import Check
from patchwork.models import PatchTag
from patchwork.paginator import Paginator


bundle_actions = ['create', 'add', 'remove']


def get_patch_ids(d, prefix='patch_id'):
    ids = []

    for k, v in d.items():
        a = k.split(':')
        if len(a) != 2:
            continue
        if a[0] != prefix:
            continue
        if not v:
            continue
        ids.append(a[1])

    return ids


class Order(object):
    order_map = {
        'date': 'date',
        'name': 'name',
        'state': 'state__ordering',
        'submitter': 'submitter__name',
        'delegate': 'delegate__username',
    }
    default_order = ('date', True)

    def __init__(self, str=None, editable=False):
        self.reversed = False
        self.editable = editable
        (self.order, self.reversed) = self.default_order

        if self.editable:
            return

        if str is None or str == '':
            return

        reversed = False
        if str[0] == '-':
            str = str[1:]
            reversed = True

        if str not in self.order_map:
            return

        self.order = str
        self.reversed = reversed

    def __str__(self):
        str = self.order
        if self.reversed:
            str = '-' + str
        return str

    def name(self):
        return self.order

    def reversed_name(self):
        if self.reversed:
            return self.order
        else:
            return '-' + self.order

    def updown(self):
        if self.reversed:
            return 'up'
        return 'down'

    def apply(self, qs):
        q = self.order_map[self.order]
        if self.reversed:
            q = '-' + q

        orders = [q]

        # if we're using a non-default order, add the default as a secondary
        # ordering. We reverse the default if the primary is reversed.
        (default_name, default_reverse) = self.default_order
        if self.order != default_name:
            q = self.order_map[default_name]
            if self.reversed ^ default_reverse:
                q = '-' + q
            orders.append(q)

        return qs.order_by(*orders)


# TODO(stephenfin): Refactor this to break it into multiple, testable functions
def set_bundle(request, project, action, data, patches):
    # set up the bundle
    bundle = None
    user = request.user

    if action == 'create':
        bundle_name = data['name'].strip()
        bundle = Bundle(owner=user, project=project, name=bundle_name)
        create_bundle_form = CreateBundleForm(
            instance=bundle, data=request.POST
        )
        if create_bundle_form.is_valid():
            create_bundle_form.save()
            add_bundle_patches(request, patches, bundle)
            bundle.save()
            messages.success(request, 'Bundle %s created' % bundle.name)
        else:
            formErrors = json.loads(create_bundle_form.errors.as_json())
            errors = [e['message'] for e in formErrors['name']]
            return errors
    elif action == 'add':
        if not data['bundle_id']:
            return ['No bundle was selected']
        bundle = get_object_or_404(Bundle, id=data['bundle_id'])
        if request.user != bundle.owner:
            return ["You don't have permissions to add patches to bundle"]
        add_bundle_patches(request, patches, bundle)
    elif action == 'remove':
        bundle = get_object_or_404(Bundle, id=data['removed_bundle_id'])
        if request.user != bundle.owner:
            return ["You don't have permissions to remove patches from bundle"]
        for patch in patches:
            try:
                bp = BundlePatch.objects.get(bundle=bundle, patch=patch)
                bp.delete()
            except BundlePatch.DoesNotExist:
                pass
            else:
                messages.success(
                    request,
                    "Patch '%s' removed from bundle %s\n"
                    % (patch.name, bundle.name),
                )
    return []


def add_bundle_patches(request, patches, bundle):
    for patch in patches:
        bundlepatch_count = BundlePatch.objects.filter(
            bundle=bundle, patch=patch
        ).count()
        if bundlepatch_count == 0:
            bundle.append_patch(patch)
            bundle.save()
            messages.success(
                request,
                "Patch '%s' added to bundle %s" % (patch.name, bundle.name),
            )
        else:
            messages.warning(
                request,
                "Patch '%s' already in bundle %s" % (patch.name, bundle.name),
            )


def _attach_series_summary(series_page, project):
    """Attach per-series aggregates to each series on a list page.

    Computes the tags (AND across the series' patches), the aggregated
    checks, the series status, the reviewer and the patch count. All
    aggregation runs in a handful of bulk queries, so the list never issues
    one query per series (no N+1).
    """

    series_ids = [series.id for series in series_page]
    if not series_ids:
        return

    agg = {
        series_id: {
            'patches': 0,
            'states': defaultdict(int),
            'delegates': defaultdict(int),
            'checks': defaultdict(int),
            'tag_patches': defaultdict(set),
        }
        for series_id in series_ids
    }

    # map every patch of these series to its series, accumulating state and
    # delegate information along the way
    patch_series = {}
    for patch in Patch.objects.filter(series__in=series_ids).values(
        'id',
        'series_id',
        'state_id',
        'state__name',
        'delegate_id',
        'delegate__username',
    ):
        patch_series[patch['id']] = patch['series_id']

        a = agg[patch['series_id']]
        a['patches'] += 1

        if patch['state_id']:
            a['states'][patch['state__name']] += 1

        if patch['delegate_id']:
            a['delegates'][patch['delegate__username']] += 1

    # aggregate checks per series (sum of every patch's checks)
    for check in Check.objects.filter(patch__series__in=series_ids).values(
        'patch_id', 'state'
    ):
        series_id = patch_series.get(check['patch_id'])
        if series_id is not None:
            agg[series_id]['checks'][check['state']] += 1

    # track, per tag, which patches carry it (count > 0) so we can apply the
    # AND rule: a tag only counts for the series if every patch has it
    for patch_tag in PatchTag.objects.filter(
        patch__series__in=series_ids
    ).values('patch_id', 'tag_id', 'count'):
        if patch_tag['count'] > 0:
            series_id = patch_series.get(patch_tag['patch_id'])
            if series_id is not None:
                agg[series_id]['tag_patches'][patch_tag['tag_id']].add(
                    patch_tag['patch_id']
                )

    display_tags = [tag for tag in project.tags if tag.show_column]

    for series in series_page:
        a = agg[series.id]

        if a['patches'] == 0:
            series.patch_count = 0
            series.check_summary = {}
            series.state_label = '-'
            series.state_tooltip = ''
            series.delegate_label = '-'
            series.tag_summary = [(tag, False) for tag in display_tags]
            continue

        total = a['patches']
        series.patch_count = total
        series.check_summary = dict(a['checks'])

        # Status: the single state shared by every patch, otherwise "In
        # progress" with a per-state breakdown shown in the tooltip.
        states = a['states']
        if len(states) == 1:
            series.state_label = next(iter(states))
            series.state_tooltip = ''
        else:
            series.state_label = 'In progress'
            lines = ['Patch Status', '']
            for name, count in states.items():
                noun = 'patch' if count == 1 else 'patches'
                lines.append('%d %s in state %s' % (count, noun, name))
            series.state_tooltip = '\n'.join(lines)

        # Reviewer: the delegate shared by every patch, otherwise "partially
        # delegated".
        delegates = a['delegates']
        assigned = sum(delegates.values())
        if not delegates:
            series.delegate_label = '-'
        elif len(delegates) == 1 and assigned == total:
            series.delegate_label = next(iter(delegates))
        else:
            series.delegate_label = 'partially delegated'

        # Tags: AND across the series' patches.
        series.tag_summary = [
            (
                tag,
                total > 0 and len(a['tag_patches'].get(tag.id, ())) == total,
            )
            for tag in display_tags
        ]

    # Hint when a newer version of the same series has been posted. Series
    # versions are stored as separate rows (the parser groups patches by
    # version), so a series is considered superseded when another series
    # shares its name, submitter and project but carries a higher version.
    # Collect the sibling versions (with their ids, so the marker can link
    # to the newer version) for the whole page with a single query.
    sibling_versions = defaultdict(list)
    group_keys = {
        (series.name, series.submitter_id, series.project_id)
        for series in series_page
    }
    name_filter = Q()
    names = {key[0] for key in group_keys if key[0] is not None}
    if names:
        name_filter |= Q(name__in=names)
    if any(key[0] is None for key in group_keys):
        name_filter |= Q(name__isnull=True)

    for row in (
        Series.objects.filter(
            project__in={key[2] for key in group_keys},
            submitter__in={key[1] for key in group_keys},
        )
        .filter(name_filter)
        .values('id', 'name', 'submitter_id', 'project_id', 'version')
    ):
        key = (row['name'], row['submitter_id'], row['project_id'])
        if key in group_keys:
            sibling_versions[key].append((row['version'], row['id']))

    for series in series_page:
        key = (series.name, series.submitter_id, series.project_id)
        newest = min(
            (v for v in sibling_versions[key] if v[0] > series.version),
            default=None,
        )
        series.superseded_by = newest[0] if newest else None
        series.superseded_id = newest[1] if newest else None


def generic_list(
    request,
    project,
    view,
    view_args=None,
    filter_settings=None,
    patches=None,
    editable_order=False,
    series_view=False,
):
    if not filter_settings:
        filter_settings = []

    filters = Filters(
        request,
        SERIES_FILTERS if series_view else FILTERS,
        project=project if series_view else None,
    )
    context = {
        'project': project,
        'projects': Project.objects.all(),
        'filters': filters,
    }

    # pagination

    params = filters.params
    for param in ['order', 'page']:
        data = {}
        if request.method == 'GET':
            data = request.GET
        elif request.method == 'POST':
            data = request.POST

        value = data.get(param, None)
        if value:
            params['param'] = value

    data = {}
    if request.method == 'GET':
        data = request.GET
    elif request.method == 'POST':
        data = request.POST
    order = Order(data.get('order'), editable=editable_order)

    context.update(
        {
            'order': order,
            'list_view': {
                'view': view,
                'view_params': view_args or {},
                'params': params,
            },
        }
    )

    # form processing

    # Explicitly set data to None because request.POST will be an empty dict
    # when the form is not submitted, but passing a non-None data argument to
    # a forms.Form will make it bound and we don't want that to happen unless
    # there's been a form submission.
    if request.method != 'POST':
        data = None
    user = request.user
    properties_form = None
    create_bundle_form = None

    if user.is_authenticated:
        # we only pass the post data to the MultiplePatchForm if that was
        # the actual form submitted
        data_tmp = None
        if data and data.get('form', '') == 'patch-list-form':
            data_tmp = data

        properties_form = MultiplePatchForm(project, data=data_tmp)
        create_bundle_form = CreateBundleForm()

    if request.method == 'POST' and data.get('form') == 'patch-list-form':
        action = data.get('action', '').lower()

        # special case: the user may have hit enter in the 'create bundle'
        # text field, so if non-empty, assume the create action:
        if data.get('name', False):
            action = 'create'

        ps = Patch.objects.filter(id__in=get_patch_ids(data))

        if action in bundle_actions:
            errors = set_bundle(request, project, action, data, ps)

        elif properties_form and action == properties_form.action:
            errors = process_multiplepatch_form(
                request, properties_form, action, ps, context
            )
        else:
            errors = []

        if errors:
            context['errors'] = errors

    for filterclass, setting in filter_settings:
        if isinstance(setting, dict):
            context['filters'].set_status(filterclass, **setting)
        elif isinstance(setting, list):
            context['filters'].set_status(filterclass, *setting)
        else:
            context['filters'].set_status(filterclass, setting)

    if series_view:
        series_list = Series.objects.filter(project=project)
        series_list = series_list.only(
            'submitter',
            'project',
            'version',
            'name',
            'date',
            'id',
        )
        series_list = series_list.select_related('project', 'submitter')
        count_series = filters.apply(series_list, combine=True)
        series_list = filters.apply(series_list, combine=True, for_page=True)

        active_filters = [f for f in filters.available_filters if f.applied]
        state_filter = next(
            (
                f
                for f in filters.available_filters
                if isinstance(f, SeriesStateFilter)
            ),
            None,
        )
        series_count = None
        if state_filter is not None and state_filter.applied:
            series_count = state_filter.matching_series_count(active_filters)

        if not editable_order:
            series_list = order.apply(series_list)

        if series_count is None:
            series_count = count_series.count()
        paginator = Paginator(request, series_list, count=series_count)
        _attach_series_summary(paginator.current_page.object_list, project)
    else:
        # Filtering

        if patches is None:
            patches = Patch.objects.filter(project=project)

        patch_ids = patches
        patch_ids = patch_ids.only('id')
        patch_ids = context['filters'].apply(patch_ids)
        if not editable_order:
            patch_ids = order.apply(patch_ids)

        paginator = Paginator(request, patch_ids)
        patch_ids = list(
            paginator.current_page.object_list.values_list('id', flat=True)
        )

        # Aggregation

        patches = patches.filter(id__in=patch_ids)
        if not editable_order:
            patches = order.apply(patches)

        # we don't need the content, diff or headers for a list; they're text
        # fields that can potentially contain a lot of data
        patches = patches.defer('content', 'diff', 'headers')

        # but we will need to follow the state and submitter relations for
        # rendering the list template
        patches = patches.select_related(
            'state', 'submitter', 'delegate', 'series'
        )

        patches = patches.only(
            'state',
            'submitter',
            'delegate',
            'project',
            'series__name',
            'name',
            'date',
            'msgid',
        )

        # we also need checks and series
        patches = patches.prefetch_related(
            Prefetch(
                'check_set',
                queryset=Check.objects.only(
                    'context', 'user_id', 'patch_id', 'state', 'date'
                ),
            )
        )

        # annotate with tag counts
        patches = patches.with_tag_counts(project)

    context.update(
        {
            'page': paginator.current_page,
            'patches': patches,
            'patch_form': properties_form,
            'create_bundle_form': create_bundle_form,
            'project': project,
            'order': order,
        }
    )

    return context


def process_multiplepatch_form(request, form, action, patches, context):
    errors = []

    if not form.is_valid() or action != form.action:
        return ['The submitted form data was invalid']

    if len(patches) == 0:
        messages.warning(request, 'No patches selected; nothing updated')
        return errors

    changed_patches = 0
    for patch in patches:
        if not patch.is_editable(request.user):
            errors.append(
                "You don't have permissions to edit patch '%s'" % patch.name
            )
            continue

        changed_patches += 1
        form.save(patch)

    if changed_patches == 1:
        messages.success(request, '1 patch updated')
    elif changed_patches > 1:
        messages.success(request, '%d patches updated' % changed_patches)
    else:
        messages.warning(request, 'No patches updated')

    return errors
