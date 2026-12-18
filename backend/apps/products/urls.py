from django.urls import path
from apps.products.views import (
    ProductCategoryListView,
    ProductDetailView,
    ProductListCreateView,
    UnitOfMeasureListView,
)

urlpatterns = [
    path('categories', ProductCategoryListView.as_view(), name='product-categories'),
    path('units', UnitOfMeasureListView.as_view(), name='product-units'),
    path('', ProductListCreateView.as_view(), name='product-list-create'),
    path('<uuid:pk>', ProductDetailView.as_view(), name='product-detail'),
]
