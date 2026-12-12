from django.conf import settings

from .models import Organization


def resolve_host_organization(request):
    """The organization the visitor is addressing, from the address they used.

    saas      -> acme.<DRP_BASE_DOMAIN> resolves to the organization with slug "acme"
    dedicated -> the single organization of this installation

    This is only a hint for branding and for refusing logins at the wrong address.
    What a signed-in user may access always comes from their own membership."""
    if settings.DRP_DEPLOYMENT_MODE == 'dedicated':
        return Organization.objects.filter(active=True).order_by('id').first()

    host = request.get_host().split(':')[0].lower()
    base = settings.DRP_BASE_DOMAIN.lower()
    if host == base or not host.endswith('.' + base):
        return None
    subdomain = host[: -(len(base) + 1)]
    if '.' in subdomain:
        return None
    return Organization.objects.filter(slug=subdomain, active=True).first()


class CurrentOrganizationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.host_organization = resolve_host_organization(request)
        return self.get_response(request)
