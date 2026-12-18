from django.contrib import admin
from .models import City, Company, Region, Site, Warehouse, WarehouseBin, WarehouseRack, WarehouseZone


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'currency', 'is_active')
    search_fields = ('code', 'name')


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'company')


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'state', 'country', 'region')


@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'city', 'is_active')


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'warehouse_type', 'site', 'manager', 'is_active')
    list_filter = ('warehouse_type', 'is_active')
    search_fields = ('code', 'name')


@admin.register(WarehouseZone)
class WarehouseZoneAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'warehouse', 'zone_type', 'is_active')


@admin.register(WarehouseRack)
class WarehouseRackAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'zone', 'levels', 'is_active')


@admin.register(WarehouseBin)
class WarehouseBinAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'warehouse', 'rack', 'bin_type', 'max_weight', 'max_volume', 'is_active')
    list_filter = ('bin_type', 'warehouse', 'is_active')
    search_fields = ('code', 'name')
