
import zipfile, re, math, sys
from collections import defaultdict

KMZ="/Users/muehlbucks/src/atak-usda-hardiness-zones/usda-hardiness-zones-2023.kmz"
kml=zipfile.ZipFile(KMZ).read("doc.kml").decode("utf-8")

def parse_ring(txt):
    pts=[]
    for tok in txt.split():
        a=tok.split(",")
        pts.append((float(a[0]),float(a[1])))
    return pts

def shoelace(r):
    s=0.0
    for (x1,y1),(x2,y2) in zip(r,r[1:]):
        s+=(x2-x1)*(y2+y1)
    return s/2.0

def bbox(r):
    xs=[p[0] for p in r]; ys=[p[1] for p in r]
    return min(xs),min(ys),max(xs),max(ys)

def inside(pt,ring):
    x,y=pt; c=False
    for (x1,y1),(x2,y2) in zip(ring,ring[1:]):
        if (y1>y)!=(y2>y) and x < (x2-x1)*(y-y1)/(y2-y1)+x1:
            c = not c
    return c

def rep_point(ring):
    """A point guaranteed inside the ring: scan a horizontal line at mid-y."""
    ys=[p[1] for p in ring]
    y=(min(ys)+max(ys))/2.0
    xs=[]
    for (x1,y1),(x2,y2) in zip(ring,ring[1:]):
        if (y1>y)!=(y2>y):
            xs.append((x2-x1)*(y-y1)/(y2-y1)+x1)
    xs.sort()
    if len(xs)>=2:
        return ((xs[0]+xs[1])/2.0, y)
    return (sum(p[0] for p in ring)/len(ring), y)

# ---- parse folders -> zone -> polygons ----
zones={}
for fm in re.finditer(r"<Folder><name>Zone ([0-9]+[ab]) .*?</Folder>", kml, re.S):
    zname=fm.group(1); body=fm.group(0)
    polys=[]
    for pm in re.finditer(r"<Polygon>.*?</Polygon>", body, re.S):
        pb=pm.group(0)
        o=re.search(r"<outerBoundaryIs><LinearRing><coordinates>(.*?)</coordinates>", pb, re.S)
        outer=parse_ring(o.group(1))
        holes=[parse_ring(h) for h in re.findall(r"<innerBoundaryIs><LinearRing><coordinates>(.*?)</coordinates>", pb, re.S)]
        polys.append((outer,holes))
    zones[zname]=polys

tot_poly=sum(len(v) for v in zones.values())
tot_hole=sum(len(h) for v in zones.values() for _,h in v)
print("zones %d  polygons %d  holes %d"%(len(zones),tot_poly,tot_hole))

# index shells for fast point-in-zone
shells=[]  # (zone, outer, holes, bbox)
for z,polys in zones.items():
    for o,hs in polys:
        shells.append((z,o,hs,bbox(o)))

def covered_by_other(pt, exclude_zone):
    for z,o,hs,bb in shells:
        if z==exclude_zone: continue
        if not (bb[0]<=pt[0]<=bb[2] and bb[1]<=pt[1]<=bb[3]): continue
        if inside(pt,o) and not any(inside(pt,h) for h in hs):
            return z
    return None

uncovered=[]
by_zone=defaultdict(int)
nh=0
for z,polys in zones.items():
    for o,hs in polys:
        for h in hs:
            nh+=1
            pt=rep_point(h)
            c=covered_by_other(pt,z)
            if c is None:
                a=abs(shoelace(h))
                uncovered.append((a,z,pt,len(h)))
                by_zone[z]+=1

uncovered.sort(reverse=True)
print()
print("=== HOLES NOT FILLED BY ANY OTHER ZONE  ->  these render as white dots ===")
print("uncovered %d of %d holes (%.1f%%)"%(len(uncovered),nh,100.0*len(uncovered)/max(nh,1)))
print()
print("by zone:", dict(sorted(by_zone.items(), key=lambda kv:-kv[1])))
print()
km2=lambda a: a*(111.0*111.0*math.cos(math.radians(40)))
print("largest 25 uncovered holes:")
print("  %-6s %-9s %-10s %-8s %s"%("zone","lon","lat","verts","approx km^2"))
for a,z,pt,n in uncovered[:25]:
    print("  %-6s %-9.3f %-10.3f %-8d %.0f"%(z,pt[0],pt[1],n,km2(a)))
tot_area=sum(a for a,_,_,_ in uncovered)
print()
print("total uncovered hole area ~ %.0f km^2"%km2(tot_area))
