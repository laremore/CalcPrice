# calcprice/google_sheets_sync.py
import os
import pickle
from datetime import datetime
from decimal import Decimal
from django.db import connection
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


SCOPES = ['https://www.googleapis.com/auth/spreadsheets.readonly']

SPREADSHEET_ID = '1UYITcW9OjcYCXpvRINMA4znvTtgr0ir9Ejl-BhVYNQE'
RANGE_NAME = 'RentalRates!A:J'  

class GoogleSheetsSync:
    def __init__(self):
        self.service = self.authenticate()
    
    def authenticate(self):
        
        creds = None
        
        if os.path.exists('token.pickle'):
            with open('token.pickle', 'rb') as token:
                creds = pickle.load(token)
        
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    'credentials.json', SCOPES)
                creds = flow.run_local_server(port=0)
            
            with open('token.pickle', 'wb') as token:
                pickle.dump(creds, token)
        
        return build('sheets', 'v4', credentials=creds)
    
    def get_data(self):
        try:
            sheet = self.service.spreadsheets()
            result = sheet.values().get(spreadsheetId=SPREADSHEET_ID, range=RANGE_NAME).execute()
            values = result.get('values', [])
            
            if not values:
                print('No data found.')
                return []
            
            headers = values[0]
            data = values[1:]
            
            return data
        except HttpError as err:
            print(f'Ошибка API: {err}')
            return []
    
    def sync_to_postgres(self):
        data = self.get_data()
        if not data:
            print("Нет данных для синхронизации")
            return 0
        
        synced_count = 0
        errors = []
        
        with connection.cursor() as cursor:
            for row in data:
                try:
        
                    
                    if len(row) < 8:
                        errors.append(f"Недостаточно колонок в строке: {row}")
                        continue
                    
                    route_from = row[0].strip()
                    route_to = row[1].strip()
                    container_type = row[2].strip()
                    base_rate = Decimal(row[3].replace(' ', '').replace(',', '.'))
                    subsidy_amount = Decimal(row[4].replace(' ', '').replace(',', '.')) if len(row) > 4 and row[4] else Decimal('0')
                    season_name = row[5].strip() if len(row) > 5 and row[5] else None
                    valid_from = datetime.strptime(row[6], '%Y-%m-%d').date()
                    valid_to = datetime.strptime(row[7], '%Y-%m-%d').date()
                    currency = row[8].strip() if len(row) > 8 and row[8] else 'RUB'
                    notes = row[9].strip() if len(row) > 9 and row[9] else ''
                    
                    cursor.execute("""
                        SELECT r.id 
                        FROM routes r
                        JOIN cities c1 ON r.from_city_id = c1.id
                        JOIN cities c2 ON r.to_city_id = c2.id
                        WHERE c1.name = %s AND c2.name = %s
                    """, [route_from, route_to])
                    
                    route_result = cursor.fetchone()
                    if not route_result:
                        errors.append(f"Маршрут не найден: {route_from} → {route_to}")
                        continue
                    
                    route_id = route_result[0]
                    
                    season_id = None
                    if season_name:
                        cursor.execute("SELECT id FROM seasons WHERE name = %s", [season_name])
                        season_result = cursor.fetchone()
                        if season_result:
                            season_id = season_result[0]
                        else:
                            errors.append(f"Сезон не найден: {season_name} для маршрута {route_from}→{route_to}")
                    
                    cursor.execute("""
                        SELECT id FROM rental_rates 
                        WHERE route_id = %s AND container_type = %s AND valid_from = %s
                    """, [route_id, container_type, valid_from])
                    
                    existing = cursor.fetchone()
                    
                    if existing:
                        cursor.execute("""
                            UPDATE rental_rates SET
                                base_rate = %s,
                                subsidy_amount = %s,
                                season_id = %s,
                                valid_to = %s,
                                notes = %s
                            WHERE id = %s
                        """, [base_rate, subsidy_amount, season_id, valid_to, notes, existing[0]])
                    else:
                        cursor.execute("""
                            INSERT INTO rental_rates 
                            (route_id, container_type, base_rate, subsidy_amount, season_id, valid_from, valid_to, notes)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """, [route_id, container_type, base_rate, subsidy_amount, season_id, valid_from, valid_to, notes])
                    
                    synced_count += 1
                    
                except Exception as e:
                    errors.append(f"Ошибка в строке {row}: {str(e)}")
            
            connection.commit()
        
        print(f"Синхронизировано записей: {synced_count}")
        if errors:
            print(f"Ошибок: {len(errors)}")
            for err in errors[:10]:  
                print(f"  - {err}")
        
        return synced_count

def sync_rental_rates():
    sync = GoogleSheetsSync()
    return sync.sync_to_postgres()