from django.db import IntegrityError
from django.db.models import Sum
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import require_roles
from apps.inventory.models import StockBalance
from apps.reports.tasks import log_audit
from apps.warehouse.models import (
    City,
    Company,
    Region,
    Site,
    Warehouse,
    WarehouseBin,
    WarehouseRack,
    WarehouseZone,
)


def _serialize_bin(b):
    balances = [
        {
            'id': str(sb.id),
            'onHandQty': sb.on_hand_qty,
            'reservedQty': sb.reserved_qty,
            'product': {
                'id': str(sb.product.id),
                'sku': sb.product.sku,
                'name': sb.product.name,
            },
        }
        for sb in b.stock_balances.select_related('product').all()
    ]
    return {
        'id': str(b.id),
        'warehouseId': str(b.warehouse_id),
        'rackId': str(b.rack_id) if b.rack_id else None,
        'code': b.code,
        'name': b.name,
        'binType': b.bin_type,
        'maxWeight': b.max_weight,
        'maxVolume': b.max_volume,
        'currentWeight': b.current_weight,
        'currentVolume': b.current_volume,
        'isActive': b.is_active,
        'stockBalances': balances,
    }


def _serialize_warehouse(wh, include_tree=False):
    site = wh.site
    city = site.city
    region = city.region
    company = region.company

    data = {
        'id': str(wh.id),
        'siteId': str(wh.site_id),
        'code': wh.code,
        'name': wh.name,
        'warehouseType': wh.warehouse_type,
        'managerId': str(wh.manager_id) if wh.manager_id else None,
        'manager': {
            'id': str(wh.manager.id),
            'username': wh.manager.username,
            'email': wh.manager.email,
        } if wh.manager else None,
        'address': wh.address,
        'isActive': wh.is_active,
        'site': {
            'id': str(site.id),
            'code': site.code,
            'name': site.name,
            'city': {
                'id': str(city.id),
                'code': city.code,
                'name': city.name,
                'region': {
                    'id': str(region.id),
                    'code': region.code,
                    'name': region.name,
                    'company': {
                        'id': str(company.id),
                        'code': company.code,
                        'name': company.name,
                    },
                },
            },
        },
        '_count': {
            'zones': wh.zones.count(),
            'bins': wh.bins.count(),
            'stockBalances': wh.stock_balances.count(),
        },
    }
    if include_tree:
        zones_data = []
        for z in wh.zones.prefetch_related('racks__bins__stock_balances__product').all():
            racks_data = []
            for r in z.racks.all():
                racks_data.append({
                    'id': str(r.id),
                    'zoneId': str(r.zone_id),
                    'code': r.code,
                    'name': r.name,
                    'levels': r.levels,
                    'isActive': r.is_active,
                    'bins': [_serialize_bin(b) for b in r.bins.all()],
                })
            zones_data.append({
                'id': str(z.id),
                'warehouseId': str(z.warehouse_id),
                'code': z.code,
                'name': z.name,
                'zoneType': z.zone_type,
                'isActive': z.is_active,
                'racks': racks_data,
            })
        data['zones'] = zones_data
        data['bins'] = [_serialize_bin(b) for b in wh.bins.filter(rack__isnull=True).all()]
    return data


class LocationTreeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        companies = Company.objects.prefetch_related(
            'regions__cities__sites__warehouses__zones__racks__bins__stock_balances__product',
            'regions__cities__sites__warehouses__bins__stock_balances__product',
        ).order_by('name')

        tree = []
        for c in companies:
            regions_data = []
            for reg in c.regions.all():
                cities_data = []
                for ct in reg.cities.all():
                    sites_data = []
                    for st in ct.sites.all():
                        whs_data = [_serialize_warehouse(wh, include_tree=True) for wh in st.warehouses.all()]
                        sites_data.append({
                            'id': str(st.id),
                            'cityId': str(st.city_id),
                            'code': st.code,
                            'name': st.name,
                            'address': st.address,
                            'contactNumber': st.contact_number,
                            'isActive': st.is_active,
                            'warehouses': whs_data,
                        })
                    cities_data.append({
                        'id': str(ct.id),
                        'regionId': str(ct.region_id),
                        'code': ct.code,
                        'name': ct.name,
                        'state': ct.state,
                        'country': ct.country,
                        'sites': sites_data,
                    })
                regions_data.append({
                    'id': str(reg.id),
                    'companyId': str(reg.company_id),
                    'code': reg.code,
                    'name': reg.name,
                    'cities': cities_data,
                })
            tree.append({
                'id': str(c.id),
                'code': c.code,
                'name': c.name,
                'currency': c.currency,
                'address': c.address,
                'isActive': c.is_active,
                'regions': regions_data,
            })
        return success_response(data=tree)


class WarehouseListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'INVENTORY_MANAGER')()]
        return [IsAuthenticated()]

    def get(self, request):
        warehouses = Warehouse.objects.select_related('site__city__region__company', 'manager').order_by('code')
        return success_response(data=[_serialize_warehouse(wh, include_tree=False) for wh in warehouses])

    def post(self, request):
        try:
            wh = Warehouse.objects.create(
                site_id=request.data['siteId'],
                code=request.data['code'].strip(),
                name=request.data['name'].strip(),
                warehouse_type=request.data.get('warehouseType') or 'STANDARD',
                manager_id=request.data.get('managerId') or None,
                address=request.data.get('address'),
            )
        except IntegrityError:
            return error_response('Warehouse code already exists', status.HTTP_409_CONFLICT)
        log_audit(actor_id=str(request.user.id), action='CREATE', entity='Warehouse', entity_id=str(wh.id), reference=wh.code)
        return success_response(data=_serialize_warehouse(wh), status_code=status.HTTP_201_CREATED)


class WarehouseDetailView(APIView):
    def get_permissions(self):
        return [IsAuthenticated(), require_roles('ADMIN', 'INVENTORY_MANAGER')()]

    def put(self, request, pk):
        wh = Warehouse.objects.filter(id=pk).first()
        if not wh:
            return error_response('Warehouse not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name'), ('warehouse_type', 'warehouseType'), ('address', 'address')]:
            if key in request.data and request.data[key] is not None:
                setattr(wh, attr, request.data[key])
        if 'managerId' in request.data:
            wh.manager_id = request.data['managerId'] or None
        if 'isActive' in request.data:
            wh.is_active = bool(request.data['isActive'])
        wh.save()
        return success_response(data=_serialize_warehouse(wh))

    def delete(self, request, pk):
        wh = Warehouse.objects.filter(id=pk).first()
        if not wh:
            return error_response('Warehouse not found', status.HTTP_404_NOT_FOUND)
        if StockBalance.objects.filter(warehouse=wh, on_hand_qty__gt=0).exists():
            return error_response('Cannot delete warehouse with active stock balances.', status.HTTP_400_BAD_REQUEST)
        wh.delete()
        return success_response(message='Warehouse deleted')


class WarehouseTreeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        wh = Warehouse.objects.filter(id=pk).prefetch_related('zones__racks__bins__stock_balances__product').first()
        if not wh:
            return error_response('Warehouse not found', status.HTTP_404_NOT_FOUND)
        return success_response(data=_serialize_warehouse(wh, include_tree=True))


class WarehouseBinsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        bins = WarehouseBin.objects.filter(warehouse_id=pk).prefetch_related('stock_balances__product').order_by('code')
        return success_response(data=[_serialize_bin(b) for b in bins])


# --- COMPANIES ---
class CompanyListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN')()]
        return [IsAuthenticated()]

    def get(self, request):
        companies = Company.objects.all().order_by('name')
        data = [
            {
                'id': str(c.id),
                'code': c.code,
                'name': c.name,
                'currency': c.currency,
                'address': c.address,
                'isActive': c.is_active,
                '_count': {'regions': c.regions.count(), 'departments': c.departments.count()},
            }
            for c in companies
        ]
        return success_response(data=data)

    def post(self, request):
        try:
            c = Company.objects.create(
                code=request.data['code'].strip(),
                name=request.data['name'].strip(),
                currency=request.data.get('currency') or 'USD',
                address=request.data.get('address'),
            )
        except IntegrityError:
            return error_response('Company code already exists', status.HTTP_409_CONFLICT)
        return success_response(
            data={'id': str(c.id), 'code': c.code, 'name': c.name, 'currency': c.currency, 'address': c.address, 'isActive': c.is_active},
            status_code=status.HTTP_201_CREATED,
        )


class CompanyDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, pk):
        c = Company.objects.filter(id=pk).first()
        if not c:
            return error_response('Company not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name'), ('currency', 'currency'), ('address', 'address')]:
            if key in request.data:
                setattr(c, attr, request.data[key])
        if 'isActive' in request.data:
            c.is_active = bool(request.data['isActive'])
        c.save()
        return success_response(data={'id': str(c.id), 'code': c.code, 'name': c.name, 'currency': c.currency, 'isActive': c.is_active})

    def delete(self, request, pk):
        c = Company.objects.filter(id=pk).first()
        if not c:
            return error_response('Company not found', status.HTTP_404_NOT_FOUND)
        if StockBalance.objects.filter(warehouse__site__city__region__company=c, on_hand_qty__gt=0).exists():
            return error_response('Cannot delete company with active inventory stock.', status.HTTP_400_BAD_REQUEST)
        c.delete()
        return success_response(message='Company deleted')


class CompanyToggleStatusView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, pk):
        c = Company.objects.filter(id=pk).first()
        if not c:
            return error_response('Company not found', status.HTTP_404_NOT_FOUND)
        c.is_active = not c.is_active
        c.save(update_fields=['is_active', 'updated_at'])
        return success_response(data={'id': str(c.id), 'isActive': c.is_active})


# --- REGIONS, CITIES, SITES, ZONES, RACKS, BINS ---
class RegionCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def post(self, request):
        try:
            r = Region.objects.create(company_id=request.data['companyId'], code=request.data['code'], name=request.data['name'])
        except IntegrityError:
            return error_response('Region code already exists', status.HTTP_409_CONFLICT)
        return success_response(data={'id': str(r.id), 'companyId': str(r.company_id), 'code': r.code, 'name': r.name}, status_code=status.HTTP_201_CREATED)


class RegionDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, pk):
        r = Region.objects.filter(id=pk).first()
        if not r:
            return error_response('Region not found', status.HTTP_404_NOT_FOUND)
        for attr in ['code', 'name']:
            if attr in request.data:
                setattr(r, attr, request.data[attr])
        r.save()
        return success_response(data={'id': str(r.id), 'code': r.code, 'name': r.name})

    def delete(self, request, pk):
        Region.objects.filter(id=pk).delete()
        return success_response(message='Region deleted')


class CityCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def post(self, request):
        try:
            c = City.objects.create(
                region_id=request.data['regionId'],
                code=request.data['code'],
                name=request.data['name'],
                state=request.data.get('state'),
                country=request.data.get('country') or 'USA',
            )
        except IntegrityError:
            return error_response('City code already exists', status.HTTP_409_CONFLICT)
        return success_response(data={'id': str(c.id), 'regionId': str(c.region_id), 'code': c.code, 'name': c.name}, status_code=status.HTTP_201_CREATED)


class CityDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, pk):
        c = City.objects.filter(id=pk).first()
        if not c:
            return error_response('City not found', status.HTTP_404_NOT_FOUND)
        for attr in ['code', 'name', 'state', 'country']:
            if attr in request.data:
                setattr(c, attr, request.data[attr])
        c.save()
        return success_response(data={'id': str(c.id), 'code': c.code, 'name': c.name})

    def delete(self, request, pk):
        City.objects.filter(id=pk).delete()
        return success_response(message='City deleted')


class SiteCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def post(self, request):
        try:
            s = Site.objects.create(
                city_id=request.data['cityId'],
                code=request.data['code'],
                name=request.data['name'],
                address=request.data.get('address'),
                contact_number=request.data.get('contactNumber'),
                is_active=request.data.get('isActive', True),
            )
        except IntegrityError:
            return error_response('Site code already exists', status.HTTP_409_CONFLICT)
        return success_response(data={'id': str(s.id), 'cityId': str(s.city_id), 'code': s.code, 'name': s.name}, status_code=status.HTTP_201_CREATED)


class SiteDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN')]

    def put(self, request, pk):
        s = Site.objects.filter(id=pk).first()
        if not s:
            return error_response('Site not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name'), ('address', 'address'), ('contact_number', 'contactNumber')]:
            if key in request.data:
                setattr(s, attr, request.data[key])
        if 'isActive' in request.data:
            s.is_active = bool(request.data['isActive'])
        s.save()
        return success_response(data={'id': str(s.id), 'code': s.code, 'name': s.name})

    def delete(self, request, pk):
        Site.objects.filter(id=pk).delete()
        return success_response(message='Site deleted')


class ZoneCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def post(self, request):
        try:
            z = WarehouseZone.objects.create(
                warehouse_id=request.data['warehouseId'],
                code=request.data['code'],
                name=request.data['name'],
                zone_type=request.data.get('zoneType') or 'STORAGE',
            )
        except IntegrityError:
            return error_response('Zone code already exists in this warehouse', status.HTTP_409_CONFLICT)
        return success_response(data={'id': str(z.id), 'code': z.code, 'name': z.name, 'zoneType': z.zone_type}, status_code=status.HTTP_201_CREATED)


class ZoneDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def put(self, request, pk):
        z = WarehouseZone.objects.filter(id=pk).first()
        if not z:
            return error_response('Zone not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name'), ('zone_type', 'zoneType')]:
            if key in request.data:
                setattr(z, attr, request.data[key])
        if 'isActive' in request.data:
            z.is_active = bool(request.data['isActive'])
        z.save()
        return success_response(data={'id': str(z.id), 'code': z.code, 'name': z.name})

    def delete(self, request, pk):
        WarehouseZone.objects.filter(id=pk).delete()
        return success_response(message='Zone deleted')


class RackCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def post(self, request):
        try:
            r = WarehouseRack.objects.create(
                zone_id=request.data['zoneId'],
                code=request.data['code'],
                name=request.data['name'],
                levels=int(request.data.get('levels') or 4),
            )
        except IntegrityError:
            return error_response('Rack code already exists in this zone', status.HTTP_409_CONFLICT)
        return success_response(data={'id': str(r.id), 'code': r.code, 'name': r.name, 'levels': r.levels}, status_code=status.HTTP_201_CREATED)


class RackDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def put(self, request, pk):
        r = WarehouseRack.objects.filter(id=pk).first()
        if not r:
            return error_response('Rack not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name')]:
            if key in request.data:
                setattr(r, attr, request.data[key])
        if 'levels' in request.data:
            r.levels = int(request.data['levels'])
        if 'isActive' in request.data:
            r.is_active = bool(request.data['isActive'])
        r.save()
        return success_response(data={'id': str(r.id), 'code': r.code, 'name': r.name})

    def delete(self, request, pk):
        WarehouseRack.objects.filter(id=pk).delete()
        return success_response(message='Rack deleted')


class BinCreateView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def post(self, request):
        try:
            b = WarehouseBin.objects.create(
                warehouse_id=request.data['warehouseId'],
                rack_id=request.data.get('rackId') or None,
                code=request.data['code'].strip(),
                name=request.data['name'].strip(),
                bin_type=request.data.get('binType') or 'STORAGE',
                max_weight=float(request.data['maxWeight']) if request.data.get('maxWeight') not in (None, '') else None,
                max_volume=float(request.data['maxVolume']) if request.data.get('maxVolume') not in (None, '') else None,
            )
        except IntegrityError:
            return error_response('Bin code already exists in this warehouse', status.HTTP_409_CONFLICT)
        return success_response(data=_serialize_bin(b), status_code=status.HTTP_201_CREATED)


class BinDetailView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def put(self, request, pk):
        b = WarehouseBin.objects.filter(id=pk).first()
        if not b:
            return error_response('Bin not found', status.HTTP_404_NOT_FOUND)
        for attr, key in [('code', 'code'), ('name', 'name'), ('bin_type', 'binType')]:
            if key in request.data:
                setattr(b, attr, request.data[key])
        if 'rackId' in request.data:
            b.rack_id = request.data['rackId'] or None
        if 'maxWeight' in request.data:
            b.max_weight = float(request.data['maxWeight']) if request.data['maxWeight'] not in (None, '') else None
        if 'maxVolume' in request.data:
            b.max_volume = float(request.data['maxVolume']) if request.data['maxVolume'] not in (None, '') else None
        if 'isActive' in request.data:
            b.is_active = bool(request.data['isActive'])
        b.save()
        return success_response(data=_serialize_bin(b))

    def delete(self, request, pk):
        b = WarehouseBin.objects.filter(id=pk).first()
        if not b:
            return error_response('Bin not found', status.HTTP_404_NOT_FOUND)
        total = StockBalance.objects.filter(bin=b).aggregate(total=Sum('on_hand_qty'))['total'] or 0
        if total > 0:
            return error_response(
                'Cannot delete bin with active stock balances. Transfer or clear inventory first.',
                status.HTTP_400_BAD_REQUEST,
            )
        b.delete()
        return success_response(message='Bin deleted')


class BinToggleStatusView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER')]

    def put(self, request, pk):
        b = WarehouseBin.objects.filter(id=pk).first()
        if not b:
            return error_response('Bin not found', status.HTTP_404_NOT_FOUND)
        b.is_active = not b.is_active
        b.save(update_fields=['is_active', 'updated_at'])
        return success_response(data=_serialize_bin(b))
