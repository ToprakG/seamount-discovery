"""Gaussian + sediment + trench checks for the review pool."""
from __future__ import annotations
import csv, json, math
from collections import Counter
import netCDF4
import numpy as np
from .state import DATA_DIR

def hav(a,b,c,d):
    R=6371; p1,p2=math.radians(a),math.radians(c); dp=p2-p1; dl=math.radians(d-b)
    h=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

def main():
    scan={}
    for line in open(DATA_DIR/'candidates'/'ocean_scan.jsonl',errors='ignore'):
        try: r=json.loads(line); scan[r['feature_id']]=r
        except Exception: pass
    rows=[]; seen=set()
    for r in csv.DictReader(open(DATA_DIR/'candidates'/'tier_a_review.csv')):
        if r['feature_id'] in seen: continue
        seen.add(r['feature_id']); rows.append({**r,'_source':'A'})
    for r in csv.DictReader(open(DATA_DIR/'candidates'/'expanded_review.csv')):
        if r['decision']!='credible' or r['feature_id'] in seen: continue
        seen.add(r['feature_id']); rows.append({**r,'_source':'B+'})
    gs=netCDF4.Dataset(DATA_DIR/'globsed'/'GlobSed-v3.nc')
    glon=gs.variables['lon']; glat=gs.variables['lat']; gz=gs.variables['z']
    glon0=float(glon[0]); glat0=float(glat[0]); dlon=float(glon[1]-glon[0]); dlat=float(glat[1]-glat[0])
    pb=json.load(open(DATA_DIR/'catalogs'/'plate_boundaries.geojson')); pv=[]
    for f in pb['features']:
        geo=f['geometry']; c=geo['coordinates']
        if geo['type']=='LineString': pv+=c
        elif geo['type']=='MultiLineString':
            for line in c: pv+=line
    out=[]
    for r in rows:
        lat,lng=float(r['lat']),float(r['lng']); fid=r['feature_id']; s=scan.get(fid,{})
        r2=float(s.get('r2') or r.get('r2') or 0); center=float(s.get('center_fraction') or 0)
        asp=float(s.get('aspect') or r.get('aspect') or r.get('shape_aspect') or 9)
        coh=float(s.get('coherence') or r.get('coherence') or 0)
        iy=int(round((lat-glat0)/dlat)); ix=int(round((lng-glon0)/dlon))
        self_m=float(gz[iy,ix]) if 0<=iy<gz.shape[0] and 0<=ix<gz.shape[1] else None
        pd=min(hav(lat,lng,la,lo) for lo,la in pv) if pv else None
        gauss = r2>=0.75 and center>=0.6 and asp<=1.5 and coh<=0.6
        out.append({'feature_id':fid,'source':r['_source'],'lat':lat,'lng':lng,
                    'r2':round(r2,3),'center':round(center,3),'aspect':round(asp,2),'coherence':round(coh,3),
                    'gaussian_hi':gauss,'sediment_m':None if self_m is None else round(self_m,1),
                    'plate_km':None if pd is None else round(pd,1),
                    'sediment_500':bool(self_m is not None and self_m>=500),
                    'sediment_1000':bool(self_m is not None and self_m>=1000),
                    'trench_50':bool(pd is not None and pd<50)})
    with open(DATA_DIR/'candidates'/'geophysical_checks.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    print('rows',len(out),'sources',Counter(r['source'] for r in out))
    print('gaussian_hi',sum(1 for r in out if r['gaussian_hi']))
    print('sediment>=500',sum(1 for r in out if r['sediment_500']),'>=1000',sum(1 for r in out if r['sediment_1000']))
    print('trench<50',sum(1 for r in out if r['trench_50']))
    print('pass all',sum(1 for r in out if r['gaussian_hi'] and not r['sediment_1000'] and not r['trench_50']))
    for r in out:
        if r['gaussian_hi'] and not r['sediment_1000'] and not r['trench_50']:
            print(r['source'],r['feature_id'],r['lat'],r['lng'],'r2',r['r2'],'sed',r['sediment_m'],'plate',r['plate_km'])

if __name__=='__main__': main()
