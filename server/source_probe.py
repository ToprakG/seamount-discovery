"""Probe NOS single-beam, CSB lines and GA regional bathymetry for credible B+ rows."""
from __future__ import annotations
import csv, json, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from .state import DATA_DIR
UA={"User-Agent":"Mozilla/5.0 (compatible; ABYSS-seamount/0.4)"}
NOS="https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/NOS_Hydro_Surveys/FeatureServer/0/query"
CSB="https://gis.ngdc.noaa.gov/arcgis/rest/services/csb/MapServer/1/query"
GA="https://services.ga.gov.au/gis/rest/services/Bathymetry_Topography/MapServer/identify"
def get(u,timeout=20):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=timeout) as r: return json.loads(r.read())
def probe(r):
    lat,lng=float(r['lat']),float(r['lng']); d=0.2
    box=f"{lng-d},{lat-d},{lng+d},{lat+d}"
    out={'feature_id':r['feature_id'],'lat':lat,'lng':lng,'provider':r['provider'],'nos':None,'csb':None,'ga_m':None}
    try:
        p={"where":"1=1","geometry":box,"geometryType":"esriGeometryEnvelope","inSR":"4326","spatialRel":"esriSpatialRelIntersects","returnCountOnly":"true","f":"json"}
        out['nos']=int(get(NOS+'?'+urllib.parse.urlencode(p)).get('count',0))
    except Exception: pass
    try:
        p={"where":"1=1","geometry":box,"geometryType":"esriGeometryEnvelope","inSR":"4326","spatialRel":"esriSpatialRelIntersects","returnCountOnly":"true","f":"json"}
        out['csb']=int(get(CSB+'?'+urllib.parse.urlencode(p)).get('count',0))
    except Exception: pass
    if -50<=lat<=-5 and 100<=lng<=170:
        try:
            p={"geometry":f"{lng},{lat}","geometryType":"esriGeometryPoint","sr":"4326","layers":"all","tolerance":"2","mapExtent":f"{lng-0.5},{lat-0.5},{lng+0.5},{lat+0.5}","imageDisplay":"400,400,96","returnGeometry":"false","f":"json"}
            res=get(GA+'?'+urllib.parse.urlencode(p)).get('results') or []
            if res:
                attrs=res[0].get('attributes') or {}
                raw=attrs.get('Stretch.Pixel Value')
                out['ga_m']=float(raw) if raw not in (None,'') else None
        except Exception: pass
    return out
def main():
    rows=[r for r in csv.DictReader(open(DATA_DIR/'candidates'/'expanded_review.csv')) if r['decision']=='credible']
    print('probing',len(rows),flush=True)
    out=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i,r in enumerate(pool.map(probe,rows),1):
            out.append(r)
            if i%25==0: print(f'  {i}/{len(rows)}',flush=True)
    with open(DATA_DIR/'candidates'/'source_coverage.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    print('NOS hits',sum(1 for r in out if (r['nos'] or 0)>0),'CSB hits',sum(1 for r in out if (r['csb'] or 0)>0),'GA hits',sum(1 for r in out if r['ga_m'] is not None))
    for r in out:
        if (r['nos'] or 0)>0 or (r['csb'] or 0)>0 or r['ga_m'] is not None:
            print(r['feature_id'],r['lat'],r['lng'],'NOS',r['nos'],'CSB',r['csb'],'GA',r['ga_m'])
if __name__=='__main__': main()
