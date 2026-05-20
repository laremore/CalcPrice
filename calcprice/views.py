# calcprice/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.db import connection
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from decimal import Decimal
import json
from datetime import date, datetime
from .google_sheets_sync import sync_rental_rates

def index(request):
    return render(request, 'calcprice/index.html')

def calculator(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, name, currency_code, currency_symbol FROM countries ORDER BY name")
            countries = [{'id': row[0], 'name': row[1], 'currency_code': row[2], 'currency_symbol': row[3]} for row in cursor.fetchall()]
            
            cursor.execute("""
                SELECT s.id, s.name, s.coefficient, s.start_month, s.end_month 
                FROM seasons s 
                ORDER BY s.start_month
            """)
            seasons = [{'id': row[0], 'name': row[1], 'coefficient': float(row[2]), 
                       'start_month': row[3], 'end_month': row[4]} for row in cursor.fetchall()]
    except Exception as e:
        countries = []
        seasons = []
        messages.error(request, f'Ошибка загрузки данных: {str(e)}')
    
    return render(request, 'calcprice/calculator.html', {
        'countries': countries,
        'seasons': seasons,
        'today': date.today()
    })

@csrf_exempt
@require_http_methods(["POST"])
def calculate_price_api(request):
    try:
        data = json.loads(request.body)
        
        calculation_type = data.get('calculation_type')  # 'rental' или 'delivery'
        from_city_id = data.get('from_city')
        to_city_id = data.get('to_city')
        container_type = data.get('container_type')
        container_count = int(data.get('container_count', 1))
        season_id = data.get('season_id')
        markup_percent = Decimal(str(data.get('markup_percent', 30)))
        
        if not all([from_city_id, to_city_id, container_type, calculation_type]):
            return JsonResponse({
                'success': False,
                'error': 'Заполните все обязательные поля'
            })
        
        today = date.today()
        
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT r.id, c1.name as from_city, c2.name as to_city,
                       co1.currency_code, co1.currency_symbol,
                       co1.id as from_country_id
                FROM routes r
                JOIN cities c1 ON r.from_city_id = c1.id
                JOIN countries co1 ON c1.country_id = co1.id
                JOIN cities c2 ON r.to_city_id = c2.id
                WHERE r.from_city_id = %s AND r.to_city_id = %s
            """, [from_city_id, to_city_id])
            
            route_result = cursor.fetchone()
            if not route_result:
                return JsonResponse({
                    'success': False,
                    'error': 'Маршрут не найден в базе данных. Создайте маршрут в разделе "Маршруты"'
                })
            
            route_id = route_result[0]
            from_city_name = route_result[1]
            to_city_name = route_result[2]
            currency_code = route_result[3]
            currency_symbol = route_result[4]
            from_country_id = route_result[5]
            
            season_coefficient = Decimal('1.0')
            season_name = None
            if season_id:
                cursor.execute("SELECT name, coefficient FROM seasons WHERE id = %s", [season_id])
                season_result = cursor.fetchone()
                if season_result:
                    season_name = season_result[0]
                    season_coefficient = Decimal(str(season_result[1]))
            
            result_data = {
                'success': True,
                'calculation_type': calculation_type,
                'container_count': container_count,
                'currency_code': currency_code,
                'currency_symbol': currency_symbol,
                'season_coefficient': float(season_coefficient),
                'season_name': season_name,
                'markup_percent': float(markup_percent),
                'route': f"{from_city_name} → {to_city_name}",
                'breakdown': {}
            }
            
            if calculation_type == 'rental':
                cursor.execute("""
                    SELECT rr.id, rr.base_rate, rr.subsidy_amount, rr.container_type,
                           s.name as season_name, s.coefficient as season_coeff,
                           rr.valid_from, rr.valid_to
                    FROM rental_rates rr
                    LEFT JOIN seasons s ON rr.season_id = s.id
                    WHERE rr.route_id = %s 
                      AND rr.container_type = %s
                      AND rr.valid_from <= %s 
                      AND rr.valid_to >= %s
                    ORDER BY rr.valid_from DESC
                    LIMIT 1
                """, [route_id, container_type, today, today])
                
                rental_result = cursor.fetchone()
                if not rental_result:
                    return JsonResponse({
                        'success': False,
                        'error': f'Арендная ставка для маршрута {from_city_name} → {to_city_name} и контейнера {container_type} не найдена. Синхронизируйте Google Sheets или добавьте ставку вручную.'
                    })
                
                rental_id, base_rate, subsidy, cont_type, season_name_db, season_coeff_db, valid_from, valid_to = rental_result
                base_rate = Decimal(str(base_rate))
                subsidy = Decimal(str(subsidy)) if subsidy else Decimal('0')
                effective_rate = base_rate + subsidy
                
                final_rate = effective_rate * season_coefficient
                
                cursor.execute("""
                    SELECT purchase_price, delivery_cost, valid_from, valid_to
                    FROM procurement 
                    WHERE route_id = %s 
                      AND container_type = %s
                      AND valid_from <= %s 
                      AND valid_to >= %s
                    ORDER BY valid_from DESC
                    LIMIT 1
                """, [route_id, container_type, today, today])
                
                procurement_result = cursor.fetchone()
                if procurement_result:
                    purchase_price = Decimal(str(procurement_result[0]))
                    delivery_cost = Decimal(str(procurement_result[1]))
                else:
                    purchase_price = Decimal('0')
                    delivery_cost = Decimal('0')
                
                cost_price = purchase_price + delivery_cost
                
                price_for_client = final_rate * container_count
                total_cost_price = cost_price * container_count
                
                result_data['breakdown'] = {
                    'base_rate': float(base_rate),
                    'subsidy_amount': float(subsidy),
                    'effective_rate': float(effective_rate),
                    'season_adjusted_rate': float(final_rate),
                    'cost_price_per_container': float(cost_price),
                    'price_for_client': float(price_for_client),
                    'purchase_price': float(purchase_price),
                    'delivery_cost': float(delivery_cost),
                    'valid_from': valid_from.strftime('%d.%m.%Y') if valid_from else None,
                    'valid_to': valid_to.strftime('%d.%m.%Y') if valid_to else None
                }
                
                if subsidy < 0:
                    result_data['subsidy_note'] = f"✅ Субсидия от перевозчика: {abs(float(subsidy))} {currency_symbol}"
                elif subsidy > 0:
                    result_data['subsidy_note'] = f"⚠️ Доплата перевозчику: {float(subsidy)} {currency_symbol}"
                
                result_data['price_for_client'] = float(price_for_client)
                result_data['total_cost_price'] = float(total_cost_price)
                
            else: 
                cursor.execute("""
                    SELECT id, carrier_name, price, valid_from, valid_to
                    FROM carrier_rates 
                    WHERE route_id = %s 
                      AND container_type = %s
                      AND valid_from <= %s 
                      AND valid_to >= %s
                    ORDER BY price ASC
                    LIMIT 1
                """, [route_id, container_type, today, today])
                
                carrier_result = cursor.fetchone()
                if not carrier_result:
                    cursor.execute("""
                        SELECT cr.id, cr.route_id, cr.carrier_name, cr.container_type, cr.price, 
                               r_c1.name as from_city, r_c2.name as to_city
                        FROM carrier_rates cr
                        JOIN routes r ON cr.route_id = r.id
                        JOIN cities r_c1 ON r.from_city_id = r_c1.id
                        JOIN cities r_c2 ON r.to_city_id = r_c2.id
                        WHERE cr.container_type = %s
                    """, [container_type])
                    all_rates = cursor.fetchall()
                    
                    return JsonResponse({
                        'success': False,
                        'error': f'Ставки перевозчиков для маршрута {from_city_name} → {to_city_name} и контейнера {container_type} не найдены. Проверьте, что в таблице carrier_rates есть записи для этого маршрута.'
                    })
                
                carrier_id, carrier_name, price, valid_from, valid_to = carrier_result
                price = Decimal(str(price))
                
                cursor.execute("""
                    SELECT delivery_cost 
                    FROM procurement 
                    WHERE route_id = %s 
                      AND container_type = %s
                      AND valid_from <= %s 
                      AND valid_to >= %s
                    ORDER BY valid_from DESC
                    LIMIT 1
                """, [route_id, container_type, today, today])
                
                procurement_result = cursor.fetchone()
                delivery_cost = Decimal(str(procurement_result[0])) if procurement_result else price * Decimal('0.7')
                cost_price = delivery_cost
                
                price_for_client = price * container_count * (Decimal('1') + markup_percent / Decimal('100'))
                total_cost_price = cost_price * container_count
                
                result_data['breakdown'] = {
                    'carrier_name': carrier_name,
                    'carrier_price': float(price),
                    'cost_price_per_container': float(cost_price),
                    'price_for_client': float(price_for_client),
                    'markup_percent': float(markup_percent),
                    'valid_from': valid_from.strftime('%d.%m.%Y') if valid_from else None,
                    'valid_to': valid_to.strftime('%d.%m.%Y') if valid_to else None
                }
                
                result_data['price_for_client'] = float(price_for_client)
                result_data['total_cost_price'] = float(total_cost_price)
            
            result_data['profit'] = result_data['price_for_client'] - result_data['total_cost_price']
            result_data['profit_percent'] = float((result_data['profit'] / result_data['total_cost_price'] * 100)) if result_data['total_cost_price'] > 0 else 0
            
            return JsonResponse(result_data)
            
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        })

def sync_google_sheets(request):
    if request.method == 'POST':
        try:
            count = sync_rental_rates()
            messages.success(request, f'✅ Успешно синхронизировано {count} записей из Google Sheets')
        except Exception as e:
            messages.error(request, f'❌ Ошибка синхронизации: {str(e)}')
        return redirect('rental_rate_list')
    
    return JsonResponse({'error': 'Method not allowed'}, status=405)
@csrf_exempt
@require_http_methods(["POST"])
def sync_google_sheets_json(request):
    try:
        from .google_sheets_sync import sync_rental_rates
        count = sync_rental_rates()
        return JsonResponse({
            'success': True,
            'message': f'✅ Синхронизировано {count} записей',
            'count': count
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)

def get_cities_by_country(request, country_id):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT id, name 
            FROM cities 
            WHERE country_id = %s 
            ORDER BY name
        """, [country_id])
        cities = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
        return JsonResponse(cities, safe=False)

def check_route(request):
    from_city_id = request.GET.get('from_city_id')
    to_city_id = request.GET.get('to_city_id')
    
    if from_city_id and to_city_id:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT r.id, c1.name as from_city, c2.name as to_city
                FROM routes r
                JOIN cities c1 ON r.from_city_id = c1.id
                JOIN cities c2 ON r.to_city_id = c2.id
                WHERE r.from_city_id = %s AND r.to_city_id = %s
            """, [from_city_id, to_city_id])
            route = cursor.fetchone()
            if route:
                return JsonResponse({
                    'exists': True, 
                    'route_id': route[0],
                    'from_city': route[1],
                    'to_city': route[2]
                })
    
    return JsonResponse({'exists': False})


def country_list(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name, currency_code, currency_symbol FROM countries ORDER BY name")
        countries = [{'id': row[0], 'name': row[1], 'currency_code': row[2], 'currency_symbol': row[3]} for row in cursor.fetchall()]
    return render(request, 'calcprice/country_list.html', {'countries': countries})

def country_add(request):
    if request.method == 'POST':
        name = request.POST.get('country_name')
        currency_code = request.POST.get('currency_code', 'RUB')
        currency_symbol = request.POST.get('currency_symbol', '₽')
        
        if not name:
            messages.error(request, 'Название страны обязательно для заполнения')
            return render(request, 'calcprice/country_form.html', {'title': 'Добавление страны', 'action': 'add'})
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM countries WHERE name ILIKE %s", [name])
            existing = cursor.fetchone()
            
            if existing:
                messages.error(request, f'❌ Страна "{name}" уже существует в базе данных!')
                return render(request, 'calcprice/country_form.html', {'title': 'Добавление страны', 'action': 'add'})
            
            cursor.execute(
                "INSERT INTO countries (name, currency_code, currency_symbol) VALUES (%s, %s, %s) RETURNING id",
                [name, currency_code, currency_symbol]
            )
            new_id = cursor.fetchone()[0]
            connection.commit()
            messages.success(request, f'✅ Страна "{name}" добавлена (ID: {new_id})')
        return redirect('country_list')
    
    return render(request, 'calcprice/country_form.html', {'title': 'Добавление страны', 'action': 'add'})

def country_edit(request, country_id):
    if request.method == 'POST':
        name = request.POST.get('country_name')
        currency_code = request.POST.get('currency_code')
        currency_symbol = request.POST.get('currency_symbol')
        
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM countries WHERE name ILIKE %s AND id != %s", [name, country_id])
            existing = cursor.fetchone()
            
            if existing:
                messages.error(request, f'❌ Страна "{name}" уже существует в базе данных!')
                return redirect('country_list')
            
            cursor.execute(
                "UPDATE countries SET name=%s, currency_code=%s, currency_symbol=%s WHERE id=%s",
                [name, currency_code, currency_symbol, country_id]
            )
            connection.commit()
            messages.success(request, '✅ Страна обновлена')
        return redirect('country_list')
    
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name, currency_code, currency_symbol FROM countries WHERE id=%s", [country_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Страна не найдена')
            return redirect('country_list')
        country = {'id': row[0], 'name': row[1], 'currency_code': row[2], 'currency_symbol': row[3]}
    return render(request, 'calcprice/country_form.html', {'title': 'Редактирование страны', 'action': 'edit', 'country': country})

def country_delete(request, country_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM cities WHERE country_id=%s", [country_id])
            city_count = cursor.fetchone()[0]
            if city_count > 0:
                messages.error(request, f'❌ Нельзя удалить страну: есть {city_count} городов')
            else:
                cursor.execute("DELETE FROM countries WHERE id=%s", [country_id])
                connection.commit()
                messages.success(request, '✅ Страна удалена')
    return redirect('country_list')


def city_list(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT c.id, c.name, c.country_id, co.name as country_name, co.currency_symbol
            FROM cities c
            JOIN countries co ON c.country_id = co.id
            ORDER BY co.name, c.name
        """)
        cities = [{'id': row[0], 'name': row[1], 'country_id': row[2], 'country_name': row[3], 'currency': row[4]} for row in cursor.fetchall()]
    
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name FROM countries ORDER BY name")
        countries = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/city_list.html', {'cities': cities, 'countries': countries})

def city_add(request):
    if request.method == 'POST':
        name = request.POST.get('city_name')
        country_id = request.POST.get('country_id')
        
        if not name:
            messages.error(request, 'Название города обязательно для заполнения')
            return redirect('city_list')
        
        if not country_id:
            messages.error(request, 'Выберите страну')
            return redirect('city_list')
        
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM cities WHERE name ILIKE %s AND country_id = %s", 
                [name, country_id]
            )
            existing = cursor.fetchone()
            
            if existing:
                cursor.execute("SELECT name FROM countries WHERE id = %s", [country_id])
                country_name = cursor.fetchone()[0]
                messages.error(request, f'❌ Город "{name}" уже существует в стране "{country_name}"!')
                return redirect('city_list')
            
            cursor.execute(
                "INSERT INTO cities (name, country_id) VALUES (%s, %s) RETURNING id",
                [name, country_id]
            )
            new_id = cursor.fetchone()[0]
            connection.commit()
            messages.success(request, f'✅ Город "{name}" добавлен (ID: {new_id})')
        return redirect('city_list')
    
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name FROM countries ORDER BY name")
        countries = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
    return render(request, 'calcprice/city_form.html', {'title': 'Добавление города', 'action': 'add', 'countries': countries})

def city_edit(request, city_id):
    if request.method == 'POST':
        name = request.POST.get('city_name')
        country_id = request.POST.get('country_id')
        
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM cities WHERE name ILIKE %s AND country_id = %s AND id != %s", 
                [name, country_id, city_id]
            )
            existing = cursor.fetchone()
            
            if existing:
                cursor.execute("SELECT name FROM countries WHERE id = %s", [country_id])
                country_name = cursor.fetchone()[0]
                messages.error(request, f'❌ Город "{name}" уже существует в стране "{country_name}"!')
                return redirect('city_list')
            
            cursor.execute(
                "UPDATE cities SET name=%s, country_id=%s WHERE id=%s",
                [name, country_id, city_id]
            )
            connection.commit()
            messages.success(request, '✅ Город обновлен')
        return redirect('city_list')
    
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name, country_id FROM cities WHERE id=%s", [city_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Город не найден')
            return redirect('city_list')
        city = {'id': row[0], 'name': row[1], 'country_id': row[2]}
        
        cursor.execute("SELECT id, name FROM countries ORDER BY name")
        countries = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/city_form.html', {'title': 'Редактирование города', 'action': 'edit', 'city': city, 'countries': countries})

def city_delete(request, city_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*) FROM routes 
                WHERE from_city_id=%s OR to_city_id=%s
            """, [city_id, city_id])
            route_count = cursor.fetchone()[0]
            if route_count > 0:
                messages.error(request, f'❌ Нельзя удалить город: используется в {route_count} маршрутах')
            else:
                cursor.execute("DELETE FROM cities WHERE id=%s", [city_id])
                connection.commit()
                messages.success(request, '✅ Город удален')
    return redirect('city_list')


def route_list(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT r.id, 
                   c1.name as from_city, co1.name as from_country,
                   c2.name as to_city, co2.name as to_country,
                   r.distance_km
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN countries co1 ON c1.country_id = co1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            JOIN countries co2 ON c2.country_id = co2.id
            ORDER BY co1.name, c1.name
        """)
        routes = [{'id': row[0], 'from_city': row[1], 'from_country': row[2], 
                  'to_city': row[3], 'to_country': row[4], 'distance': row[5]} for row in cursor.fetchall()]
    return render(request, 'calcprice/route_list.html', {'routes': routes})

def route_add(request):
    if request.method == 'POST':
        from_city_id = request.POST.get('from_city_id')
        to_city_id = request.POST.get('to_city_id')
        distance_km = request.POST.get('distance_km') or None
        
        if not from_city_id or not to_city_id:
            messages.error(request, 'Выберите города отправления и назначения')
            return redirect('route_list')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id FROM routes WHERE from_city_id=%s AND to_city_id=%s
            """, [from_city_id, to_city_id])
            if cursor.fetchone():
                messages.error(request, '❌ Такой маршрут уже существует')
                return redirect('route_list')
            
            cursor.execute(
                "INSERT INTO routes (from_city_id, to_city_id, distance_km) VALUES (%s, %s, %s) RETURNING id",
                [from_city_id, to_city_id, distance_km]
            )
            new_id = cursor.fetchone()[0]
            connection.commit()
            messages.success(request, f'✅ Маршрут добавлен (ID: {new_id})')
        return redirect('route_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT c.id, c.name, co.name as country_name 
            FROM cities c 
            JOIN countries co ON c.country_id = co.id 
            ORDER BY co.name, c.name
        """)
        cities = [{'id': row[0], 'name': row[1], 'country': row[2]} for row in cursor.fetchall()]
    return render(request, 'calcprice/route_form.html', {'cities': cities})

def route_delete(request, route_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM rental_rates WHERE route_id=%s", [route_id])
            rental_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM carrier_rates WHERE route_id=%s", [route_id])
            carrier_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM procurement WHERE route_id=%s", [route_id])
            procurement_count = cursor.fetchone()[0]
            
            if rental_count > 0 or carrier_count > 0 or procurement_count > 0:
                messages.error(request, f'❌ Нельзя удалить маршрут: есть связанные данные (аренда:{rental_count}, перевозки:{carrier_count}, закупки:{procurement_count})')
            else:
                cursor.execute("DELETE FROM routes WHERE id=%s", [route_id])
                connection.commit()
                messages.success(request, '✅ Маршрут удален')
    return redirect('route_list')

def season_list(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name, coefficient, start_month, end_month FROM seasons ORDER BY start_month")
        seasons = [{'id': row[0], 'name': row[1], 'coefficient': float(row[2]), 
                   'start_month': row[3], 'end_month': row[4]} for row in cursor.fetchall()]
    return render(request, 'calcprice/season_list.html', {'seasons': seasons})

def season_add(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        coefficient = request.POST.get('coefficient')
        start_month = request.POST.get('start_month')
        end_month = request.POST.get('end_month')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO seasons (name, coefficient, start_month, end_month) 
                VALUES (%s, %s, %s, %s) RETURNING id
            """, [name, coefficient, start_month, end_month])
            new_id = cursor.fetchone()[0]
            connection.commit()
            messages.success(request, f'✅ Сезон "{name}" добавлен (ID: {new_id})')
        return redirect('season_list')
    
    return render(request, 'calcprice/season_form.html', {'title': 'Добавление сезона', 'action': 'add'})

def season_edit(request, season_id):
    if request.method == 'POST':
        name = request.POST.get('name')
        coefficient = request.POST.get('coefficient')
        start_month = request.POST.get('start_month')
        end_month = request.POST.get('end_month')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE seasons SET name=%s, coefficient=%s, start_month=%s, end_month=%s 
                WHERE id=%s
            """, [name, coefficient, start_month, end_month, season_id])
            connection.commit()
            messages.success(request, '✅ Сезон обновлен')
        return redirect('season_list')
    
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, name, coefficient, start_month, end_month FROM seasons WHERE id=%s", [season_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Сезон не найден')
            return redirect('season_list')
        season = {'id': row[0], 'name': row[1], 'coefficient': float(row[2]), 
                 'start_month': row[3], 'end_month': row[4]}
    return render(request, 'calcprice/season_form.html', {'title': 'Редактирование сезона', 'action': 'edit', 'season': season})

def season_delete(request, season_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM seasons WHERE id=%s", [season_id])
            connection.commit()
            messages.success(request, '✅ Сезон удален')
    return redirect('season_list')


def procurement_list(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.id, 
                   c1.name as from_city, c2.name as to_city,
                   p.container_type,
                   p.purchase_price, p.delivery_cost,
                   s.name as season_name,
                   p.valid_from, p.valid_to
            FROM procurement p
            JOIN routes r ON p.route_id = r.id
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            LEFT JOIN seasons s ON p.season_id = s.id
            ORDER BY p.valid_from DESC
        """)
        procurements = []
        for row in cursor.fetchall():
            procurements.append({
                'id': row[0],
                'route': f"{row[1]} → {row[2]}",
                'container_type': row[3],
                'purchase_price': float(row[4]),
                'delivery_cost': float(row[5]),
                'season': row[6] or '-',
                'valid_from': row[7],
                'valid_to': row[8]
            })
    return render(request, 'calcprice/procurement_list.html', {'procurements': procurements})

def procurement_add(request):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        container_type = request.POST.get('container_type')
        purchase_price = request.POST.get('purchase_price')
        delivery_cost = request.POST.get('delivery_cost')
        season_id = request.POST.get('season_id') or None
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO procurement (route_id, container_type, purchase_price, delivery_cost, season_id, valid_from, valid_to)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id
            """, [route_id, container_type, purchase_price, delivery_cost, season_id, valid_from, valid_to])
            new_id = cursor.fetchone()[0]
            connection.commit()
            messages.success(request, f'✅ Закупка добавлена (ID: {new_id})')
        return redirect('procurement_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
        
        cursor.execute("SELECT id, name FROM seasons ORDER BY name")
        seasons = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/procurement_form.html', {'routes': routes, 'seasons': seasons})

def procurement_edit(request, procurement_id):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        container_type = request.POST.get('container_type')
        purchase_price = request.POST.get('purchase_price')
        delivery_cost = request.POST.get('delivery_cost')
        season_id = request.POST.get('season_id') or None
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE procurement SET 
                    route_id=%s, container_type=%s, purchase_price=%s, 
                    delivery_cost=%s, season_id=%s, valid_from=%s, valid_to=%s
                WHERE id=%s
            """, [route_id, container_type, purchase_price, delivery_cost, season_id, valid_from, valid_to, procurement_id])
            connection.commit()
            messages.success(request, '✅ Закупка обновлена')
        return redirect('procurement_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.id, p.route_id, p.container_type, p.purchase_price, 
                   p.delivery_cost, p.season_id, p.valid_from, p.valid_to
            FROM procurement p WHERE p.id=%s
        """, [procurement_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Закупка не найдена')
            return redirect('procurement_list')
        
        procurement = {
            'id': row[0], 'route_id': row[1], 'container_type': row[2],
            'purchase_price': float(row[3]), 'delivery_cost': float(row[4]),
            'season_id': row[5], 'valid_from': row[6], 'valid_to': row[7]
        }
        
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
        
        cursor.execute("SELECT id, name FROM seasons ORDER BY name")
        seasons = [{'id': row[0], 'name': row[1]} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/procurement_form.html', {
        'title': 'Редактирование закупки',
        'action': 'edit',
        'procurement': procurement,
        'routes': routes,
        'seasons': seasons
    })

def procurement_delete(request, procurement_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM procurement WHERE id=%s", [procurement_id])
            connection.commit()
            messages.success(request, '✅ Закупка удалена')
    return redirect('procurement_list')


def rental_rate_list(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT rr.id, 
                   c1.name as from_city, c2.name as to_city,
                   rr.container_type,
                   rr.base_rate, rr.subsidy_amount,
                   s.name as season_name,
                   rr.valid_from, rr.valid_to,
                   rr.notes
            FROM rental_rates rr
            JOIN routes r ON rr.route_id = r.id
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            LEFT JOIN seasons s ON rr.season_id = s.id
            ORDER BY rr.valid_from DESC
        """)
        rates = []
        for row in cursor.fetchall():
            rates.append({
                'id': row[0],
                'route': f"{row[1]} → {row[2]}",
                'container_type': row[3],
                'base_rate': float(row[4]),
                'subsidy': float(row[5]) if row[5] else 0,
                'season': row[6] or '-',
                'valid_from': row[7],
                'valid_to': row[8],
                'notes': row[9] or ''
            })
    return render(request, 'calcprice/rental_rate_list.html', {'rates': rates})

def rental_rate_add(request):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        container_type = request.POST.get('container_type')
        base_rate = request.POST.get('base_rate')
        subsidy_amount = request.POST.get('subsidy_amount', 0)
        season_id = request.POST.get('season_id') or None
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        notes = request.POST.get('notes', '')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO rental_rates 
                (route_id, container_type, base_rate, subsidy_amount, season_id, valid_from, valid_to, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, [route_id, container_type, base_rate, subsidy_amount, season_id, valid_from, valid_to, notes])
            connection.commit()
            messages.success(request, '✅ Арендная ставка добавлена')
        return redirect('rental_rate_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
        
        cursor.execute("SELECT id, name, coefficient FROM seasons ORDER BY name")
        seasons = [{'id': row[0], 'name': f"{row[1]} (x{float(row[2])})"} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/rental_rate_form.html', {
        'title': 'Добавление арендной ставки',
        'action': 'add',
        'routes': routes,
        'seasons': seasons
    })

def rental_rate_edit(request, rate_id):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        container_type = request.POST.get('container_type')
        base_rate = request.POST.get('base_rate')
        subsidy_amount = request.POST.get('subsidy_amount', 0)
        season_id = request.POST.get('season_id') or None
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        notes = request.POST.get('notes', '')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE rental_rates SET 
                    route_id=%s, container_type=%s, base_rate=%s, 
                    subsidy_amount=%s, season_id=%s, valid_from=%s, valid_to=%s, notes=%s
                WHERE id=%s
            """, [route_id, container_type, base_rate, subsidy_amount, season_id, valid_from, valid_to, notes, rate_id])
            connection.commit()
            messages.success(request, '✅ Арендная ставка обновлена')
        return redirect('rental_rate_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT rr.id, rr.route_id, rr.container_type, rr.base_rate, 
                   rr.subsidy_amount, rr.season_id, rr.valid_from, rr.valid_to, rr.notes
            FROM rental_rates rr WHERE rr.id=%s
        """, [rate_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Ставка не найдена')
            return redirect('rental_rate_list')
        
        rate = {
            'id': row[0], 'route_id': row[1], 'container_type': row[2],
            'base_rate': float(row[3]), 'subsidy_amount': float(row[4]) if row[4] else 0,
            'season_id': row[5], 'valid_from': row[6], 'valid_to': row[7], 'notes': row[8] or ''
        }
        
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
        
        cursor.execute("SELECT id, name, coefficient FROM seasons ORDER BY name")
        seasons = [{'id': row[0], 'name': f"{row[1]} (x{float(row[2])})"} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/rental_rate_form.html', {
        'title': 'Редактирование арендной ставки',
        'action': 'edit',
        'rate': rate,
        'routes': routes,
        'seasons': seasons
    })

def rental_rate_delete(request, rate_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM rental_rates WHERE id=%s", [rate_id])
            connection.commit()
            messages.success(request, '✅ Арендная ставка удалена')
    return redirect('rental_rate_list')


def carrier_rate_list(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT cr.id, 
                   c1.name as from_city, c2.name as to_city,
                   cr.carrier_name,
                   cr.container_type,
                   cr.price,
                   cr.valid_from, cr.valid_to,
                   cr.notes
            FROM carrier_rates cr
            JOIN routes r ON cr.route_id = r.id
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY cr.valid_from DESC
        """)
        rates = []
        for row in cursor.fetchall():
            rates.append({
                'id': row[0],
                'route': f"{row[1]} → {row[2]}",
                'carrier_name': row[3],
                'container_type': row[4],
                'price': float(row[5]),
                'valid_from': row[6],
                'valid_to': row[7],
                'notes': row[8] or ''
            })
    return render(request, 'calcprice/carrier_rate_list.html', {'rates': rates})

def carrier_rate_add(request):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        carrier_name = request.POST.get('carrier_name')
        container_type = request.POST.get('container_type')
        price = request.POST.get('price')
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        notes = request.POST.get('notes', '')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO carrier_rates (route_id, carrier_name, container_type, price, valid_from, valid_to, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, [route_id, carrier_name, container_type, price, valid_from, valid_to, notes])
            connection.commit()
            messages.success(request, '✅ Ставка перевозчика добавлена')
        return redirect('carrier_rate_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/carrier_rate_form.html', {'routes': routes})

def carrier_rate_edit(request, rate_id):
    if request.method == 'POST':
        route_id = request.POST.get('route_id')
        carrier_name = request.POST.get('carrier_name')
        container_type = request.POST.get('container_type')
        price = request.POST.get('price')
        valid_from = request.POST.get('valid_from')
        valid_to = request.POST.get('valid_to')
        notes = request.POST.get('notes', '')
        
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE carrier_rates SET 
                    route_id=%s, carrier_name=%s, container_type=%s, 
                    price=%s, valid_from=%s, valid_to=%s, notes=%s
                WHERE id=%s
            """, [route_id, carrier_name, container_type, price, valid_from, valid_to, notes, rate_id])
            connection.commit()
            messages.success(request, '✅ Ставка перевозчика обновлена')
        return redirect('carrier_rate_list')
    
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT cr.id, cr.route_id, cr.carrier_name, cr.container_type, 
                   cr.price, cr.valid_from, cr.valid_to, cr.notes
            FROM carrier_rates cr WHERE cr.id=%s
        """, [rate_id])
        row = cursor.fetchone()
        if not row:
            messages.error(request, 'Ставка не найдена')
            return redirect('carrier_rate_list')
        
        rate = {
            'id': row[0], 'route_id': row[1], 'carrier_name': row[2],
            'container_type': row[3], 'price': float(row[4]),
            'valid_from': row[5], 'valid_to': row[6], 'notes': row[7] or ''
        }
        
        cursor.execute("""
            SELECT r.id, c1.name as from_city, c2.name as to_city 
            FROM routes r
            JOIN cities c1 ON r.from_city_id = c1.id
            JOIN cities c2 ON r.to_city_id = c2.id
            ORDER BY c1.name
        """)
        routes = [{'id': row[0], 'name': f"{row[1]} → {row[2]}"} for row in cursor.fetchall()]
    
    return render(request, 'calcprice/carrier_rate_form.html', {
        'title': 'Редактирование ставки перевозчика',
        'action': 'edit',
        'rate': rate,
        'routes': routes
    })

def carrier_rate_delete(request, rate_id):
    if request.method == 'POST':
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM carrier_rates WHERE id=%s", [rate_id])
            connection.commit()
            messages.success(request, '✅ Ставка перевозчика удалена')
    return redirect('carrier_rate_list')