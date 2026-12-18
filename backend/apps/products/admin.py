from django.contrib import admin
from .models import Product, ProductBarcode, ProductCategory, UnitOfMeasure


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'parent')
    search_fields = ('code', 'name')


@admin.register(UnitOfMeasure)
class UnitOfMeasureAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'symbol', 'conversion_rate')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'category', 'uom', 'cost_price', 'selling_price', 'reorder_level', 'product_status')
    list_filter = ('product_status', 'category')
    search_fields = ('sku', 'name', 'barcode')


admin.site.register(ProductBarcode)
