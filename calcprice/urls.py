# calcprice/urls.py
from django.urls import path
from . import views

urlpatterns = [
   
    path('', views.index, name='index'),
    
    path('calculator/', views.calculator, name='calculator'),
    path('api/calculate/', views.calculate_price_api, name='calculate_price_api'),
    path('api/sync-google/', views.sync_google_sheets, name='sync_google_sheets'),
    
    path('countries/', views.country_list, name='country_list'),
    path('countries/add/', views.country_add, name='country_add'),
    path('countries/edit/<int:country_id>/', views.country_edit, name='country_edit'),
    path('countries/delete/<int:country_id>/', views.country_delete, name='country_delete'),
    
    path('cities/', views.city_list, name='city_list'),
    path('cities/add/', views.city_add, name='city_add'),
    path('cities/edit/<int:city_id>/', views.city_edit, name='city_edit'),
    path('cities/delete/<int:city_id>/', views.city_delete, name='city_delete'),
    
    path('routes/', views.route_list, name='route_list'),
    path('routes/add/', views.route_add, name='route_add'),
    path('routes/delete/<int:route_id>/', views.route_delete, name='route_delete'),
    
    path('seasons/', views.season_list, name='season_list'),
    path('seasons/add/', views.season_add, name='season_add'),
    path('seasons/edit/<int:season_id>/', views.season_edit, name='season_edit'),
    path('seasons/delete/<int:season_id>/', views.season_delete, name='season_delete'),
    
    path('procurement/', views.procurement_list, name='procurement_list'),
    path('procurement/add/', views.procurement_add, name='procurement_add'),
    path('procurement/edit/<int:procurement_id>/', views.procurement_edit, name='procurement_edit'),
    path('procurement/delete/<int:procurement_id>/', views.procurement_delete, name='procurement_delete'),
    
    path('rental-rates/', views.rental_rate_list, name='rental_rate_list'),
    path('rental-rates/add/', views.rental_rate_add, name='rental_rate_add'),
    path('rental-rates/edit/<int:rate_id>/', views.rental_rate_edit, name='rental_rate_edit'),
    path('rental-rates/delete/<int:rate_id>/', views.rental_rate_delete, name='rental_rate_delete'),
    
    path('carrier-rates/', views.carrier_rate_list, name='carrier_rate_list'),
    path('carrier-rates/add/', views.carrier_rate_add, name='carrier_rate_add'),
    path('carrier-rates/edit/<int:rate_id>/', views.carrier_rate_edit, name='carrier_rate_edit'),
    path('carrier-rates/delete/<int:rate_id>/', views.carrier_rate_delete, name='carrier_rate_delete'),
    path('api/sync-google-json/', views.sync_google_sheets_json, name='sync_google_sheets_json'),
   
    path('api/cities-by-country/<int:country_id>/', views.get_cities_by_country, name='get_cities_by_country'),
    path('api/check-route/', views.check_route, name='check_route'),
]