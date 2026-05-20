# calcprice/models.py
from django.db import models
from decimal import Decimal

class Country(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100, verbose_name="Страна")
    currency_code = models.CharField(max_length=3, default='RUB', verbose_name="Код валюты")
    currency_symbol = models.CharField(max_length=5, default='₽', verbose_name="Символ валюты")
    
    class Meta:
        db_table = 'countries'
        managed = False
        verbose_name = "Страна"
        verbose_name_plural = "Страны"
    
    def __str__(self):
        return f"{self.name} ({self.currency_symbol})"

class City(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100, verbose_name="Город")
    country = models.ForeignKey(Country, on_delete=models.CASCADE, db_column='country_id')
    
    class Meta:
        db_table = 'cities'
        managed = False
        verbose_name = "Город"
        verbose_name_plural = "Города"
    
    def __str__(self):
        return f"{self.name}, {self.country.name}"

class Route(models.Model):
    id = models.AutoField(primary_key=True)
    from_city = models.ForeignKey(City, on_delete=models.CASCADE, related_name='routes_from', db_column='from_city_id')
    to_city = models.ForeignKey(City, on_delete=models.CASCADE, related_name='routes_to', db_column='to_city_id')
    distance_km = models.IntegerField(null=True, blank=True)
    
    class Meta:
        db_table = 'routes'
        managed = False
        verbose_name = "Маршрут"
        verbose_name_plural = "Маршруты"
    
    def __str__(self):
        return f"{self.from_city.name} → {self.to_city.name}"

class Season(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=50, verbose_name="Сезон")
    coefficient = models.DecimalField(max_digits=5, decimal_places=2, default=1.00)
    start_month = models.IntegerField()
    end_month = models.IntegerField()
    
    class Meta:
        db_table = 'seasons'
        managed = False
        verbose_name = "Сезон"
        verbose_name_plural = "Сезоны"
    
    def __str__(self):
        return f"{self.name} (x{self.coefficient})"

class Procurement(models.Model):
    id = models.AutoField(primary_key=True)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, db_column='route_id')
    container_type = models.CharField(max_length=20, verbose_name="Тип контейнера")
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Цена покупки")
    delivery_cost = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Стоимость доставки")
    season = models.ForeignKey(Season, on_delete=models.SET_NULL, null=True, blank=True, db_column='season_id')
    valid_from = models.DateField()
    valid_to = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'procurement'
        managed = False
        verbose_name = "Закупка"
        verbose_name_plural = "Закупки"
    
    @property
    def total_cost(self):
        return self.purchase_price + self.delivery_cost

class RentalRate(models.Model):
    id = models.AutoField(primary_key=True)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, db_column='route_id')
    container_type = models.CharField(max_length=20, verbose_name="Тип контейнера")
    base_rate = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Базовая ставка")
    season = models.ForeignKey(Season, on_delete=models.SET_NULL, null=True, blank=True, db_column='season_id')
    subsidy_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name="Субсидия")
    valid_from = models.DateField()
    valid_to = models.DateField()
    notes = models.TextField(blank=True)
    
    class Meta:
        db_table = 'rental_rates'
        managed = False
        verbose_name = "Арендная ставка"
        verbose_name_plural = "Арендные ставки"
    
    @property
    def effective_rate(self):
        return self.base_rate + self.subsidy_amount
    
    @property
    def final_price(self, season_coefficient=1):
        if self.season:
            season_coefficient = float(self.season.coefficient)
        return self.effective_rate * season_coefficient

class CarrierRate(models.Model):
    id = models.AutoField(primary_key=True)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, db_column='route_id')
    carrier_name = models.CharField(max_length=100, verbose_name="Перевозчик")
    container_type = models.CharField(max_length=20, verbose_name="Тип контейнера")
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Цена")
    valid_from = models.DateField()
    valid_to = models.DateField()
    notes = models.TextField(blank=True)
    
    class Meta:
        db_table = 'carrier_rates'
        managed = False
        verbose_name = "Ставка перевозчика"
        verbose_name_plural = "Ставки перевозчиков"
    
    def __str__(self):
        return f"{self.carrier_name}: {self.route}"