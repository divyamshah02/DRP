from django.core.management.base import BaseCommand

from Inventory.models import StockBalance
from Inventory.services import find_balance_differences, recompute_balances
from Organization.models import Organization


class Command(BaseCommand):
    help = 'Compares stored stock balances with the stock ledger. Use --fix to repair them from the ledger.'

    def add_arguments(self, parser):
        parser.add_argument('--fix', action='store_true', help='Overwrite stored balances with the ledger result.')

    def handle(self, *args, **options):
        problems = 0
        for organization in Organization.objects.all():
            differences = find_balance_differences(organization)
            problems += len(differences)
            for item_id, warehouse_id, stored, replayed in differences:
                self.stdout.write(f'{organization.slug}: item {item_id} / warehouse {warehouse_id}: '
                                  f'stored {stored}, ledger says {replayed}')
            if differences and options['fix']:
                for (item_id, warehouse_id), (quantity, cost) in recompute_balances(organization).items():
                    StockBalance.objects.update_or_create(
                        organization=organization, item_id=item_id, warehouse_id=warehouse_id,
                        defaults={'quantity': quantity, 'avg_cost': cost})
        if problems:
            self.stdout.write(self.style.WARNING(f'{problems} difference(s) found' + (' and fixed.' if options['fix'] else '.')))
        else:
            self.stdout.write(self.style.SUCCESS('Every stock balance matches the ledger.'))
