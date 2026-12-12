from django.core.management.base import BaseCommand

from Core.notifications import send_reminders
from Organization.models import Organization


class Command(BaseCommand):
    help = 'Notifies people about overdue invoices, bills falling due and low stock. Run it once a day.'

    def handle(self, *args, **options):
        total = 0
        for organization in Organization.objects.filter(active=True):
            total += send_reminders(organization)
        self.stdout.write(self.style.SUCCESS(f'Sent {total} reminder(s).'))
