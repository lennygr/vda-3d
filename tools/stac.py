import json,urllib.request as u
q={"collections":["sentinel-2-l2a"],"bbox":[7.7,45.3,9.4,45.75],"datetime":"2019-05-01T00:00:00Z/2026-09-30T00:00:00Z","query":{"eo:cloud_cover":{"lt":4}},"limit":250}
r=u.Request("https://earth-search.aws.element84.com/v1/search",json.dumps(q).encode(),{"Content-Type":"application/json"})
d=json.load(u.urlopen(r,timeout=90)); s={}
for f in d["features"]:
    p=f["properties"]; g=p.get("grid:code","")[-5:]
    s.setdefault(p["datetime"][:10],{})[g]=(round(p["eo:cloud_cover"],1),round(p.get("s2:nodata_pixel_percentage",-1)),f["assets"]["visual"]["href"])
print(len(d["features"]))
for k in sorted(s):
    if len(s[k])>=2: print(k,json.dumps(s[k]))
