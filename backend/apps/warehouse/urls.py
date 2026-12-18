from django.urls import path
from apps.warehouse.views import (
    BinCreateView,
    BinDetailView,
    BinToggleStatusView,
    CityCreateView,
    CityDetailView,
    CompanyDetailView,
    CompanyListCreateView,
    CompanyToggleStatusView,
    LocationTreeView,
    RackCreateView,
    RackDetailView,
    RegionCreateView,
    RegionDetailView,
    SiteCreateView,
    SiteDetailView,
    WarehouseBinsListView,
    WarehouseDetailView,
    WarehouseListCreateView,
    WarehouseTreeView,
    ZoneCreateView,
    ZoneDetailView,
)

urlpatterns = [
    path('tree', LocationTreeView.as_view(), name='warehouse-tree'),
    path('', WarehouseListCreateView.as_view(), name='warehouse-list-create'),
    path('<uuid:pk>', WarehouseDetailView.as_view(), name='warehouse-detail'),
    path('<uuid:pk>/tree', WarehouseTreeView.as_view(), name='warehouse-single-tree'),
    path('<uuid:pk>/bins', WarehouseBinsListView.as_view(), name='warehouse-bins'),

    path('companies', CompanyListCreateView.as_view(), name='wh-companies'),
    path('companies/<uuid:pk>', CompanyDetailView.as_view(), name='wh-company-detail'),
    path('companies/<uuid:pk>/toggle-status', CompanyToggleStatusView.as_view(), name='wh-company-toggle'),

    path('regions', RegionCreateView.as_view(), name='wh-region-create'),
    path('regions/<uuid:pk>', RegionDetailView.as_view(), name='wh-region-detail'),

    path('cities', CityCreateView.as_view(), name='wh-city-create'),
    path('cities/<uuid:pk>', CityDetailView.as_view(), name='wh-city-detail'),

    path('sites', SiteCreateView.as_view(), name='wh-site-create'),
    path('sites/<uuid:pk>', SiteDetailView.as_view(), name='wh-site-detail'),

    path('zones', ZoneCreateView.as_view(), name='wh-zone-create'),
    path('zones/<uuid:pk>', ZoneDetailView.as_view(), name='wh-zone-detail'),

    path('racks', RackCreateView.as_view(), name='wh-rack-create'),
    path('racks/<uuid:pk>', RackDetailView.as_view(), name='wh-rack-detail'),

    path('bins', BinCreateView.as_view(), name='wh-bin-create'),
    path('bins/<uuid:pk>', BinDetailView.as_view(), name='wh-bin-detail'),
    path('bins/<uuid:pk>/toggle-status', BinToggleStatusView.as_view(), name='wh-bin-toggle'),
]
