#!/usr/bin/env python3
"""Verify usda-hardiness-zones-2023.kmz against the live source layer.

For each probe point, ask the FeatureServer which zone contains it, then ask the
built KMZ the same question by point-in-polygon.  Any mismatch is a build bug
(or an acceptable edge effect from simplification -- the report says which).
"""
import json, zipfile, os, sys, urllib.request, urllib.parse
import xml.etree.ElementTree as ET

D = os.path.dirname(os.path.abspath(__file__))
KMZ = os.path.join(D, 'usda-hardiness-zones-2023.kmz')
LAYER = ('https://services1.arcgis.com/rKbpcgHXWYYaP4pQ/arcgis/rest/services/'
         'phzm_us_zones_shp_2023_view/FeatureServer/0')
KNS = '{http://www.opengis.net/kml/2.2}'

PROBES = [
    ('Chicago',       41.8781,  -87.6298),
    ('Minneapolis',   44.9778,  -93.2650),
    ('Denver',        39.7392, -104.9903),
    ('Seattle',       47.6062, -122.3321),
    ('Portland OR',   45.5152, -122.6784),
    ('Phoenix',       33.4484, -112.0740),
    ('Miami',         25.7617,  -80.1918),
    ('Houston',       29.7604,  -95.3698),
    ('Atlanta',       33.7490,  -84.3880),
    ('Boston',        42.3601,  -71.0589),
    ('Bismarck ND',   46.8083, -100.7837),
    ('Park Ridge IL', 42.0111,  -87.8406),
    ('Crescent City', 41.7558, -124.2026),
    ('Bend OR',       44.0582, -121.3153),
]


def live_zone(lat, lon):
    q = urllib.parse.urlencode({
        'geometry': f'{lon},{lat}', 'geometryType': 'esriGeometryPoint',
        'inSR': '4326', 'spatialRel': 'esriSpatialRelIntersects',
        'outFields': 'zone', 'returnGeometry': 'false', 'f': 'json'})
    with urllib.request.urlopen(f'{LAYER}/query?{q}', timeout=60) as r:
        d = json.load(r)
    f = d.get('features') or []
    return f[0]['attributes']['zone'] if f else None


def parse_ring(text):
    pts = []
    for tok in text.split():
        x, y, *_ = tok.split(',')
        pts.append((float(x), float(y)))
    return pts


def inside(pt, ring):
    x, y = pt; c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def load_kmz():
    with zipfile.ZipFile(KMZ) as z:
        names = z.namelist()
        kml = z.read('doc.kml')
    root = ET.fromstring(kml)
    zones = {}
    stats = {'placemarks': 0, 'polygons': 0, 'holes': 0, 'verts': 0,
             'unclosed': 0, 'short': 0, 'outofbox': 0}
    for pm in root.iter(f'{KNS}Placemark'):
        stats['placemarks'] += 1
        name = pm.find(f'{KNS}name').text.replace('Zone ', '')
        polys = []
        for poly in pm.iter(f'{KNS}Polygon'):
            outer = poly.find(f'{KNS}outerBoundaryIs/{KNS}LinearRing/{KNS}coordinates')
            rings = [parse_ring(outer.text)]
            for ib in poly.findall(f'{KNS}innerBoundaryIs/{KNS}LinearRing/{KNS}coordinates'):
                rings.append(parse_ring(ib.text))
                stats['holes'] += 1
            stats['polygons'] += 1
            for r in rings:
                stats['verts'] += len(r)
                if r[0] != r[-1]:
                    stats['unclosed'] += 1
                if len(r) < 4:
                    stats['short'] += 1
                for x, y in r:
                    if not (-180 <= x <= -60 and 20 <= y <= 55):
                        stats['outofbox'] += 1
            polys.append(rings)
        zones[name] = polys
    return names, zones, stats


def kmz_zone(zones, lat, lon):
    hits = []
    for z, polys in zones.items():
        for rings in polys:
            if inside((lon, lat), rings[0]) and not any(
                    inside((lon, lat), h) for h in rings[1:]):
                hits.append(z)
                break
    return hits


def main():
    names, zones, st = load_kmz()
    print('entries   ', names)
    print('zones     ', len(zones), 'placemarks', st['placemarks'])
    print('polygons  ', st['polygons'], 'holes', st['holes'], 'verts', st['verts'])
    print('unclosed  ', st['unclosed'], ' short rings', st['short'],
          ' verts outside CONUS box', st['outofbox'])
    print('kmz bytes ', os.path.getsize(KMZ))
    bad = st['unclosed'] + st['short'] + st['outofbox']
    print()
    print(f'{"probe":<14} {"live":>5} {"kmz":>12}  result')
    mism = 0
    for nm, lat, lon in PROBES:
        live = live_zone(lat, lon)
        got = kmz_zone(zones, lat, lon)
        one = got[0] if len(got) == 1 else (','.join(got) or '-')
        if len(got) > 1:
            res = 'OVERLAP'
        elif (live or '-') == one:
            res = 'ok'
        else:
            res = 'MISMATCH'
            mism += 1
        print(f'{nm:<14} {str(live):>5} {one:>12}  {res}')
    print()
    print('geometry defects', bad, '| probe mismatches', mism)
    sys.exit(1 if (bad or mism) else 0)


if __name__ == '__main__':
    main()
