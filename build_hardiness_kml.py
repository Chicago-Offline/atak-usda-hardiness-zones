#!/usr/bin/env python3
"""Build an ATAK-friendly KMZ of the USDA Plant Hardiness Zone Map (2023).

Source: phzm_us_zones_shp_2023 (PRISM Climate Group / Oregon State for USDA-ARS),
republished as a vector FeatureServer on ArcGIS Online:
  https://services1.arcgis.com/rKbpcgHXWYYaP4pQ/arcgis/rest/services/phzm_us_zones_shp_2023_view/FeatureServer/0
Coverage: contiguous United States, half zones 3a-12a.

The service hands back one MultiPolygon per zone with every ring FLATTENED --
holes arrive as sibling rings, not as innerBoundaryIs.  Esri winding applies
(clockwise = outer, counter-clockwise = hole), so this script re-nests them.

The zone polygons are vectorised from an 800 m raster, so they carry ~2.25 M
vertices and >100 k single-pixel speckles nationwide.  That is unusable on a
tablet, so rings below AREA_MIN are dropped and the survivors are
Douglas-Peucker simplified at TOL degrees.
"""
import json, os, zipfile, html, urllib.request, urllib.parse, math

D = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(D, 'src', 'phzm2023')
LAYER = ('https://services1.arcgis.com/rKbpcgHXWYYaP4pQ/arcgis/rest/services/'
         'phzm_us_zones_shp_2023_view/FeatureServer/0')

# ---- tuning -----------------------------------------------------------------
AREA_MIN = 0.002   # deg^2, ~20 km^2 at CONUS latitudes: speckle floor
TOL      = 0.012   # deg, ~1.1 km: Douglas-Peucker tolerance
WATER_MIN = 0.05   # deg^2, ~500 km^2: an unfilled hole this big is a real lake or
# a genuine no-data void, so it stays punched out.  Anything smaller that nothing
# fills is a simplification artifact and gets filled -- see keep_hole() below.
# TOL must exceed the 800 m source pixel or DP keeps every staircase corner:
# 0.004 -> 1.11 M vertices / 3.2 MB KMZ, 0.012 -> ~0.33 M / ~1 MB, same 5370
# polygons.  Rings are simplified independently, so adjacent zones can disagree
# by up to TOL along a shared edge; invisible under a 40% fill at tablet zoom.
# -----------------------------------------------------------------------------

ZONES = ['3a','3b','4a','4b','5a','5b','6a','6b','7a','7b',
         '8a','8b','9a','9b','10a','10b','11a','11b','12a']

# Official USDA renderer RGB, read from the layer's drawingInfo.
RGB = {
    '3a': (217,154,225), '3b': (198,132,206), '4a': (198,132,206),
    '4b': (106,129,225), '5a': (124,162,237), '5b': (112,197,217),
    '6a': ( 75,185, 72), '6b': (114,195, 76), '7a': (171,215,106),
    '7b': (205,219,114), '8a': (235,217,131), '8b': (231,204, 91),
    '9a': (222,181, 75), '9b': (246,182,120), '10a':(235,156, 55),
    '10b':(230,120, 31), '11a':(231, 86, 34), '11b':(231,134,101),
    '12a':(212, 90, 79),
}
FILL_A, LINE_A = 0x66, 0x99   # fill ~40% opaque, outline ~60%


def fetch(zone):
    p = os.path.join(SRC, f'zone_{zone}.geojson')
    if not os.path.exists(p) or os.path.getsize(p) < 100:
        q = urllib.parse.urlencode({'where': f"zone='{zone}'",
                                    'outFields': 'zone,trange,zonetitle',
                                    'outSR': '4326', 'f': 'geojson'})
        print('fetch', zone)
        urllib.request.urlretrieve(f'{LAYER}/query?{q}', p)
    return json.load(open(p))


def shoelace(r):
    """>0 clockwise (Esri outer ring), <0 counter-clockwise (Esri hole)."""
    s = 0.0
    for (x1, y1), (x2, y2) in zip(r, r[1:]):
        s += (x2 - x1) * (y2 + y1)
    return s / 2.0


def bbox(r):
    xs = [p[0] for p in r]; ys = [p[1] for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def inside(pt, ring):
    x, y = pt; c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def dp(pts, tol):
    """Iterative Douglas-Peucker; recursion would blow the stack on these rings."""
    n = len(pts)
    if n < 3:
        return pts
    keep = [False] * n
    keep[0] = keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        ax, ay = pts[i]; bx, by = pts[j]
        dx, dy = bx - ax, by - ay
        den = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            if den == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * px - dx * py + bx * ay - by * ax) / den
            if d > best:
                best, bi = d, k
        if best > tol:
            keep[bi] = True
            stack.append((i, bi)); stack.append((bi, j))
    return [p for p, k in zip(pts, keep) if k]


def simplify_ring(ring, tol):
    """Simplify a closed ring; return None if it collapses."""
    out = dp(ring[:-1] + [ring[0]], tol)
    if out[0] != out[-1]:
        out.append(out[0])
    if len(out) < 4:
        return None
    if abs(shoelace(out)) < 1e-9:
        return None
    return out


def rep_points(ring, k=5):
    """Up to k points strictly inside the ring, on k different scan lines.

    One centroid is not enough: these rings are concave, so the centroid can sit
    outside the ring entirely.  Scan-line midpoints always land inside.
    """
    ys = [p[1] for p in ring]
    lo, hi = min(ys), max(ys)
    pts = []
    for i in range(1, k + 1):
        y = lo + (hi - lo) * i / (k + 1.0)
        xs = []
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y):
                xs.append((x2 - x1) * (y - y1) / (y2 - y1) + x1)
        xs.sort()
        if len(xs) >= 2:
            pts.append(((xs[0] + xs[1]) / 2.0, y))
    return pts


def keep_hole(hole, zone, index):
    """Should this hole stay punched out, or be filled in?

    The source is a complete tessellation of CONUS: a hole in one zone is only
    ever correct if a DIFFERENT zone is drawn inside it.  But every ring is
    filtered and simplified independently, twice -- once as this zone's hole and
    once as the neighbour's island -- so the two copies disagree.  AREA_MIN can
    clear one copy and not the other, and Douglas-Peucker can collapse one copy
    and not the other (same boundary, opposite winding, different start vertex).
    Whatever survives alone renders as a white dot on the map.

    So: keep the hole only if some other zone actually draws inside it.  If
    nothing does, fill it -- unless it is large enough to be real water.
    """
    if abs(shoelace(hole)) >= WATER_MIN:
        return True
    pts = rep_points(hole)
    if not pts:
        return False
    covered = 0
    for pt in pts:
        for z, ring, bb in index:
            if z == zone:
                continue
            if not (bb[0] <= pt[0] <= bb[2] and bb[1] <= pt[1] <= bb[3]):
                continue
            if inside(pt, ring):
                covered += 1
                break
    # Majority, not "any one point".  A hole that is only grazed by a neighbour
    # is mostly empty, and the empty part is exactly the white the operator saw.
    return covered * 2 >= len(pts)


def esc(s):
    return html.escape(str(s), quote=True)


def coords(ring):
    return ' '.join(f'{x:.4f},{y:.4f},0' for x, y in ring)


def build_zone(zone):
    """-> (list of polygons [outer, *holes], stats dict)"""
    feats = fetch(zone)['features']
    attrs = feats[0]['properties']
    outers, holes = [], []
    for ft in feats:
        g = ft['geometry']
        polys = [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']
        for poly in polys:
            for ring in poly:
                a = shoelace(ring)
                if abs(a) < AREA_MIN:
                    continue
                (outers if a > 0 else holes).append((abs(a), ring))

    raw_outers = len(outers)
    outers.sort(key=lambda t: -t[0])
    shells = [{'ring': r, 'area': a, 'bbox': bbox(r), 'holes': []} for a, r in outers]

    # Re-nest: smallest containing shell wins.
    orphan = 0
    for a, hr in holes:
        hb = bbox(hr); pt = hr[0]; best = None
        for s in shells:
            sb = s['bbox']
            if sb[0] <= hb[0] and sb[1] <= hb[1] and sb[2] >= hb[2] and sb[3] >= hb[3]:
                if (best is None or s['area'] < best['area']) and inside(pt, s['ring']):
                    best = s
        if best is None:
            orphan += 1
        else:
            best['holes'].append(hr)

    polys, vtx = [], 0
    for s in shells:
        o = simplify_ring(s['ring'], TOL)
        if o is None:
            continue
        rings = [o]
        for h in s['holes']:
            sh = simplify_ring(h, TOL)
            if sh is not None:
                rings.append(sh)
        vtx += sum(len(r) for r in rings)
        polys.append(rings)

    return polys, attrs, {'raw_outers': raw_outers, 'raw_holes': len(holes),
                          'kept': len(polys), 'orphan_holes': orphan, 'vtx': vtx}


def main():
    os.makedirs(SRC, exist_ok=True)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           '<name>USDA Plant Hardiness Zones (2023)</name>',
           '<description><![CDATA[USDA Plant Hardiness Zone Map, 2023 revision '
           '(PRISM Climate Group, Oregon State University, for USDA-ARS). '
           'Half zones 3a-12a, contiguous US. Zone = average annual extreme '
           'minimum winter temperature, 1991-2020 normals, 5 F per half zone.<br/>'
           f'Rings under {AREA_MIN} deg^2 dropped; geometry simplified at {TOL} deg '
           '(~400 m). Reference only - do not use for siting decisions at '
           'sub-kilometre scale.]]></description>']

    # No <IconStyle> on purpose.  ATAK's KML parser turns one into an icon style
    # on the polygon feature itself (even at scale 0), and the renderer then uses
    # the default point icon as the FILL texture: every zone comes out as white
    # dots with black outlines, stretched and tiled across the polygon.
    for z in ZONES:
        r, g, b = RGB[z]
        bgr = f'{b:02x}{g:02x}{r:02x}'
        out.append(f'<Style id="z{z}">'
                   f'<LabelStyle><scale>0</scale></LabelStyle>'
                   f'<LineStyle><color>{LINE_A:02x}{bgr}</color><width>1.0</width></LineStyle>'
                   f'<PolyStyle><color>{FILL_A:02x}{bgr}</color><fill>1</fill>'
                   f'<outline>1</outline></PolyStyle></Style>')

    # Pass 1: build every zone before emitting any of them.  The hole filter
    # below is cross-zone, so it cannot run until all 19 are in hand.
    stats, built = {}, {}
    for z in ZONES:
        polys, attrs, st = build_zone(z)
        stats[z] = st
        built[z] = (polys, attrs)
        print(f'{z:>3}  outers {st["raw_outers"]:>5} -> {st["kept"]:>5}  '
              f'holes {st["raw_holes"]:>5} (orphan {st["orphan_holes"]})  '
              f'verts {st["vtx"]:>6}')

    # Pass 2: drop holes that nothing fills.  Index every surviving outer ring
    # once; bbox-prefiltered point-in-ring against ~5.4 k rings is cheap enough.
    index = [(z, rings[0], bbox(rings[0]))
             for z, (polys, _) in built.items() for rings in polys]
    filled = 0
    for z, (polys, _) in built.items():
        for i, rings in enumerate(polys):
            kept = [h for h in rings[1:] if keep_hole(h, z, index)]
            filled += len(rings) - 1 - len(kept)
            polys[i] = [rings[0]] + kept
    print(f'holes filled (nothing drawn inside them): {filled}')

    for z in ZONES:
        polys, attrs = built[z]
        tr = attrs.get('trange', '')
        geoms = []
        for rings in polys:
            body = ('<Polygon><tessellate>1</tessellate>'
                    f'<outerBoundaryIs><LinearRing><coordinates>{coords(rings[0])}'
                    '</coordinates></LinearRing></outerBoundaryIs>')
            for h in rings[1:]:
                body += ('<innerBoundaryIs><LinearRing><coordinates>'
                         f'{coords(h)}</coordinates></LinearRing></innerBoundaryIs>')
            geoms.append(body + '</Polygon>')
        desc = (f'USDA hardiness zone {esc(z)}<br/>'
                f'Average annual extreme minimum: {esc(tr)} &#176;F<br/>'
                f'{len(polys)} areas')
        out.append(f'<Folder><name>Zone {esc(z)} ({esc(tr)} &#176;F)</name><open>0</open>'
                   f'<Placemark><name>Zone {esc(z)}</name><styleUrl>#z{z}</styleUrl>'
                   f'<description><![CDATA[{desc}]]></description>'
                   f'<MultiGeometry>{"".join(geoms)}</MultiGeometry>'
                   '</Placemark></Folder>')

    out.append('</Document></kml>')
    kml = '\n'.join(out)
    dest = os.path.join(D, 'usda-hardiness-zones-2023.kmz')
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as z:
        # Pinned timestamp -> byte-reproducible KMZ (sha256 stable across rebuilds)
        zi = zipfile.ZipInfo('doc.kml', date_time=(2026, 11, 29, 13, 0, 0))
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = 0o600 << 16
        z.writestr(zi, kml)
    print('kml bytes', len(kml), '-> kmz', os.path.getsize(dest))
    print('total kept polys', sum(s['kept'] for s in stats.values()),
          'verts', sum(s['vtx'] for s in stats.values()))


if __name__ == '__main__':
    main()
