"""Cross-check candidates against the independent VGG_34 altimetry grid."""
from __future__ import annotations
import csv, json
import numpy as np
import netCDF4
from .state import DATA_DIR

def main():
    ds=netCDF4.Dataset(DATA_DIR/'curv_34.1.nc')
    lat=ds.variables['lat']; lon=ds.variables['lon']; z=ds.variables['z']
    lat0=float(lat[0]); lon0=float(lon[0]); dlat=float(lat[1]-lat[0]); dlon=float(lon[1]-lon[0])
    rows=[]
    seen=set()
    for path,source in [(DATA_DIR/'candidates'/'tier_a_review.csv','A'),(DATA_DIR/'candidates'/'expanded_review.csv','B+')]:
        for r in csv.DictReader(open(path)):
            if source=='B+' and r.get('decision')!='credible': continue
            fid=r['feature_id']
            if fid in seen: continue
            seen.add(fid)
            la,lo=float(r['lat']),float(r['lng'])
            iy=int(round((la-lat0)/dlat)); ix=int(round((lo-lon0)/dlon))
            n=int(round(0.3/abs(dlat)))
            y0,y1=max(0,iy-n),min(z.shape[0],iy+n+1); x0,x1=max(0,ix-n),min(z.shape[1],ix+n+1)
            patch=np.asarray(z[y0:y1,x0:x1],dtype=float)
            peak=float(np.nanmax(patch)); pi=np.unravel_index(np.nanargmax(patch),patch.shape)
            center=float(patch[min(patch.shape[0]-1,max(0,iy-y0)),min(patch.shape[1]-1,max(0,ix-x0))])
            off=((pi[0]+y0-iy)*dlat)**2+((pi[1]+x0-ix)*dlon)**2
            base=float(np.nanmedian(patch)); noise=1.4826*float(np.nanmedian(np.abs(patch-base)))
            rows.append({'feature_id':fid,'source':source,'lat':la,'lng':lo,
                         'v34_peak':round(peak,1),'v34_center':round(center,1),'v34_base':round(base,1),
                         'v34_snr':round((peak-base)/max(noise,1e-6),2),
                         'v34_center_ratio':round(center/max(peak,1e-6),2),
                         'v34_peak_offset_deg':round(float(np.sqrt(off)),3),
                         'cross_grid': bool(peak>=12 and np.sqrt(off)<=0.15)})
    with open(DATA_DIR/'candidates'/'cross_grid.csv','w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    from collections import Counter
    print('rows',len(rows),'cross_grid',Counter(r['cross_grid'] for r in rows))
    for r in rows:
        if not r['cross_grid']:
            print('  miss',r['source'],r['feature_id'],r['lat'],r['lng'],'peak',r['v34_peak'],'center',r['v34_center'])

if __name__=='__main__': main()
