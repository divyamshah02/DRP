from django.core.management.base import BaseCommand, CommandError

from Organization.services import create_organization
from utils.exceptions import ServiceError


class Command(BaseCommand):
    help = 'Creates an organization with its first administrator. Works for SaaS and dedicated installs.'

    def add_arguments(self, parser):
        parser.add_argument('--name', required=True)
        parser.add_argument('--slug', required=True, help='Subdomain, e.g. "acme"')
        parser.add_argument('--admin-email', required=True)
        parser.add_argument('--admin-password', required=True)
        parser.add_argument('--admin-name', default='')
        parser.add_argument('--modules', default='', help='Comma separated keys, e.g. procurement,inventory,sales')
        parser.add_argument('--plan', default='')

    def handle(self, *args, **options):
        modules = [m.strip() for m in options['modules'].split(',') if m.strip()]
        try:
            organization, user = create_organization(
                name=options['name'], slug=options['slug'],
                admin_email=options['admin_email'], admin_password=options['admin_password'],
                admin_first_name=options['admin_name'], module_keys=modules, plan_name=options['plan'],
            )
        except ServiceError as ex:
            raise CommandError(ex.message)
        self.stdout.write(self.style.SUCCESS(
            f'Created "{organization.name}" ({organization.slug}) with administrator {user.email}.'
        ))
