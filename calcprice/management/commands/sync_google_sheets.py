
from django.core.management.base import BaseCommand
from calcprice.google_sheets_sync import sync_rental_rates

class Command(BaseCommand):
    help = 'Синхронизация арендных ставок из Google Sheets'
    
    def handle(self, *args, **options):
        self.stdout.write('Начинаю синхронизацию...')
        count = sync_rental_rates()
        self.stdout.write(self.style.SUCCESS(f'Синхронизировано {count} записей'))