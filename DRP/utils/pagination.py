from django.core.paginator import EmptyPage, Paginator


def paginate(request, queryset, serialize, default_size=20, max_size=100):
    """Standard list payload for every listing API: results plus paging details."""
    try:
        page_size = min(max(int(request.query_params.get('page_size', default_size)), 1), max_size)
        page_number = max(int(request.query_params.get('page', 1)), 1)
    except (TypeError, ValueError):
        page_size, page_number = default_size, 1

    paginator = Paginator(queryset, page_size)
    try:
        page = paginator.page(page_number)
    except EmptyPage:
        page = paginator.page(paginator.num_pages)

    return {
        'results': serialize(page.object_list),
        'count': paginator.count,
        'page': page.number,
        'page_size': page_size,
        'total_pages': paginator.num_pages,
    }
