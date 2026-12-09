"""Expand the review set: 8 second-tier survivors + 166 Tier B+."""
from __future__ import annotations
import csv, json, math
from pathlib import Path
from seamount_pipeline.dedup import CatalogIndex
from .crossmatch import load_sdust
from .state import DATA_DIR

def hav(a,b,c,d):
    R=6371; p1,p2=math.radians(a),math.radians(c); dp=p2-p1; dl=math.radians(d-b)
    h=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

def main():
    idx,tab=load_sdust()
    g=json.load(open(DATA_DIR/'catalogs'/'gebco_names.geojson')); glon=[];glat=[];gnames=[]
    for f in g['features']:
        geo=f['geometry']
        if geo.get('type')!='Point': continue
        x,y=geo['coordinates'][:2]; glon.append(float(x)); glat.append(float(y)); gnames.append(f['properties'].get('NAME',''))
    gidx=CatalogIndex(glon,glat) if glon else None
    pb=json.load(open(DATA_DIR/'catalogs'/'plate_boundaries.geojson')); pv=[]
    for f in pb['features']:
        geo=f['geometry']; c=geo['coordinates']
        if geo['type']=='LineString': pv+=c
        elif geo['type']=='MultiLineString':
            for line in c: pv+=line
    b=list(csv.DictReader(open(DATA_DIR/'candidates'/'tier_b_sonar.csv')))
    bplus=[]
    for r in b:
        lat,lng=float(r['lat']),float(r['lng'])
        n=idx.nearest(lng,lat); i=n.index; ch=float(tab['height'][i] or 0); h=float(r['height_m'] or 0); ratio=h/ch if ch else 0
        gd=9999.0; gname=''
        if gidx is not None:
            gn=gidx.nearest(lng,lat); gd=float(gn.distance_km); gname=gnames[gn.index]
        pd=min(hav(lat,lng,la,lo) for lo,la in pv) if pv else 9999
        base=float(r['sonar_base_m'] or 0); asp=float(r['aspect'] or 9); rad=float(r['radius_km'] or 0); off=float(r['offset'] or 9); gap=float(r['catalog_gap_km'] or 0)
        prov=r['provider']
        shape_ok=asp<=1.8 and rad>=1.5 and off<=0.06
        setting='intraplate' if pd>100 else ('near_boundary' if pd<50 else 'transitional')
        offset_risk=float(n.distance_km)<30 and 0.5<=ratio<=2.0
        if base<1500 or gap<20 or float(r['sonar_relief_m'] or 0)<300:
            decision='reject'; note='shelf / small gap / low relief'
        elif shape_ok and not offset_risk and setting=='intraplate' and not (gname and gd<=50):
            decision='credible'; note='clean shape + intraplate + catalog/GEBCO clear'
        else:
            decision='second_tier'; note='offset/boundary/shape caveat'
        bplus.append({'source':'B+','feature_id':r['feature_id'],'lat':lat,'lng':lng,'height_m':h,'provider':prov,'relief_m':r['sonar_relief_m'],'base_m':base,'aspect':asp,'radius_km':rad,'offset':off,'catalog_gap_km':gap,'catalog_km':round(float(n.distance_km),1),'height_ratio':round(ratio,2),'gebco_name':gname if gd<=50 else '','gebco_km':round(gd,1),'plate_km':round(pd,1),'setting':setting,'decision':decision,'note':note})
    # 8 second-tier survivors from final_context not in final_15
    final_ids={r['feature_id'] for r in csv.DictReader(open(DATA_DIR/'candidates'/'final_15.csv'))}
    ctx=[r for r in csv.DictReader(open(DATA_DIR/'candidates'/'final_context.csv')) if r['feature_id'] not in final_ids]
    second=[]
    for r in ctx:
        second.append({'source':'A-second','feature_id':r['feature_id'],'lat':float(r['lat']),'lng':float(r['lng']),'height_m':float(r['height_m']),'provider':'ncei','relief_m':'','base_m':'','aspect':'','radius_km':'','offset':'','catalog_gap_km':r['catalog_km'],'catalog_km':r['catalog_km'],'height_ratio':r['height_ratio'],'gebco_name':r['gebco_50'],'gebco_km':r['gebco_km'],'plate_km':r['plate_km'],'setting':r['setting'],'decision':'second_tier','note':r['catalog_risk']})
    rows=bplus+second
    with open(DATA_DIR/'candidates'/'expanded_review.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    from collections import Counter
    print('B+',len(bplus),Counter(r['decision'] for r in bplus))
    print('second-tier A',len(second))
    print('total credible',sum(1 for r in rows if r['decision']=='credible'))
    for r in [x for x in bplus if x['decision']=='credible'][:12]:
        print(r['feature_id'],r['lat'],r['lng'],'rel',r['relief_m'],'gap',r['catalog_gap_km'],'prov',r['provider'],'plate',r['plate_km'])

if __name__=='__main__': main()
