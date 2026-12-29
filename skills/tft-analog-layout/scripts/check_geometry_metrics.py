#!/usr/bin/env python3
"""Recompute matched path and equal-pair centroid metrics from geometry evidence CSV.
This validates report consistency and matching, not GDS polygons or foundry signoff.
"""
import argparse, ast, csv, json, math, sys
from collections import Counter, defaultdict
from pathlib import Path

def close(a,b,tol): return abs(a-b)<=tol+1e-9

def point(x):
    if not isinstance(x,(tuple,list)) or len(x)!=2: raise ValueError(f'not an XY point: {x!r}')
    p=tuple(float(v) for v in x)
    if not all(math.isfinite(v) for v in p): raise ValueError('nonfinite coordinate')
    return p

def point_close(a,b,t): return all(close(x,y,t) for x,y in zip(a,b))

def lit(s):
    if s is None or not s.strip(): raise ValueError('missing route/via record')
    try: return ast.literal_eval(s)
    except (SyntaxError,ValueError): return json.loads(s)

def route(raw,vraw,tol,allow_angled=False):
    rt=lit(raw); vias=[point(p) for p in lit(vraw)]
    if not rt: raise ValueError('empty route')
    lengths=defaultdict(float); layer_lengths=defaultdict(float); order=[]; orientations=[]; transitions=[]; prev=None; prevlayer=None
    for seg in rt:
        if len(seg)!=3: raise ValueError('segment must be layer,width,points')
        layer,width,points=seg; layer=str(layer); width=float(width)
        if not math.isfinite(width) or width<=0: raise ValueError('invalid trace width')
        pts=[point(x) for x in points]
        if len(pts)<2: raise ValueError('polyline needs at least two points')
        if prev is not None:
            if not point_close(pts[0],prev,tol): raise ValueError(f'discontinuous at {prev} → {pts[0]}')
            if layer!=prevlayer: transitions.append(pts[0])
        order.append((layer,width)); d=0.0
        for a,b in zip(pts,pts[1:]):
            dx,dy=b[0]-a[0],b[1]-a[1]
            if not allow_angled and abs(dx)>tol and abs(dy)>tol: raise ValueError('non-Manhattan segment; use --allow-angled for actual constant-width piecewise paths')
            if abs(dx)<=tol and abs(dy)<=tol: continue
            if allow_angled:
                length=math.hypot(dx,dy); d+=length
                orientations.append((dx/length,dy/length))
            else:
                d+=abs(dx)+abs(dy);orientations.append('H' if abs(dx)>abs(dy) else 'V')
        lengths[(layer,width)]+=d;layer_lengths[layer]+=d
        prev=pts[-1];prevlayer=layer
    if len(transitions)!=len(vias) or any(not point_close(a,b,tol) for a,b in zip(transitions,vias)):
        raise ValueError(f'via list differs from actual route transitions: expected {transitions}, provided {vias}')
    bends=sum((math.hypot(a[0]-b[0],a[1]-b[1])>1e-6 if allow_angled else a!=b) for a,b in zip(orientations,orientations[1:]))
    return {'lengths':dict(lengths),'layer_lengths':dict(layer_lengths),'order':order,'via_count':len(vias),'bends':bends}

def route_checks(rows,tol,allow_angled=False):
    results=[]; seen=set()
    for n,r in enumerate(rows,2):
        ident=' / '.join(r.get(x,'') for x in ['cell','branch','left','right'])
        errs=[]; delta={}
        try:
            if not all(r.get(x,'').strip() for x in ['cell','branch','left','right','left_net','right_net']): raise ValueError('missing path ID or endpoint/net name')
            if ident in seen: raise ValueError('duplicate matching path record')
            seen.add(ident)
            l=route(r['left_route'],r['via_L'],tol,allow_angled); rr=route(r['right_route'],r['via_R'],tol,allow_angled)
            if l['order']!=rr['order']: errs.append('layer and width order differs')
            if l['bends']!=rr['bends']: errs.append('bend count differs')
            if l['via_count']!=rr['via_count']: errs.append('via count differs')
            for key in sorted(set(l['lengths'])|set(rr['lengths'])):
                a,b=l['lengths'].get(key,0),rr['lengths'].get(key,0)
                delta[f'layer{key[0]} width{key[1]:g}'] = round(a-b,9)
                if not close(a,b,tol):errs.append(f'{key}: length differs {a:g}/{b:g} µm')
            for side,z in [('left',l),('right',rr)]:
                for layer,act in z['layer_lengths'].items():
                    k=f'L{layer}_{side}'
                    if r.get(k,'').strip() and not close(float(r[k]),act,tol): errs.append(f'{k}: exported length {r[k]} does not match polyline {act:g}')
            if r.get('delta_um','').strip() and not close(float(r['delta_um']),0,tol):errs.append('declared mismatch not zero')
            if r.get('via_each','').strip() and float(r['via_each'])!=l['via_count']:errs.append('declared via count differs')
            if r.get('bends_each','').strip() and float(r['bends_each'])!=l['bends']:errs.append('declared bend count differs')
        except (ValueError,KeyError,TypeError,SyntaxError,IndexError) as exc: errs.append(str(exc))
        results.append({'row':n,'path':ident,'pass':not errs,'deltas_um':delta,'errors':errs})
    return results

def centroid_checks(rows,tol):
    g=defaultdict(list)
    for n,r in enumerate(rows,2):
        try:
            cell,group,side,uid=(r[k].strip() for k in ['cell','group','side','finger'])
            if not all([cell,group,uid]) or side not in ('A','B'): raise ValueError('need nonempty IDs and side A/B')
            x,y=point([r['x_um'],r['y_um']]); w,l=float(r['w_um']),float(r['l_um']); orientation=r['orientation'].strip()
            if not all(math.isfinite(v) and v>0 for v in [w,l]) or not orientation: raise ValueError('invalid W/L or orientation')
            g[(cell,group)].append((side,uid,x,y,w,l,orientation))
        except (ValueError,KeyError,TypeError) as exc:
            return [{'row':n,'pass':False,'errors':[str(exc)]}]
    results=[]
    for (cell,group),rs in g.items():
        errors=[]; rec={}
        if len(set(t[1] for t in rs))!=len(rs): errors.append('duplicate finger ID')
        if len(set((t[2],t[3]) for t in rs))!=len(rs):errors.append('multiple active fingers at identical center')
        for side in ('A','B'):
            fs=[t for t in rs if t[0]==side]
            if not fs:errors.append(f'{side}: missing fingers');continue
            area=sum(t[4]*t[5] for t in fs)
            rec[side]={'count':len(fs),'centroid_um':[sum(t[2]*t[4]*t[5] for t in fs)/area,sum(t[3]*t[4]*t[5] for t in fs)/area], 'area_um2':area,'units':Counter((t[4],t[5],t[6]) for t in fs)}
        if len(rec)==2:
            if rec['A']['units']!=rec['B']['units']: errors.append('unit W/L/orientation histogram differs')
            a,b=rec['A']['centroid_um'],rec['B']['centroid_um']; delta=[a[0]-b[0],a[1]-b[1]]
            if abs(delta[0])>tol or abs(delta[1])>tol: errors.append('area-weighted centroid mismatch')
        else:delta=None
        for v in rec.values():v['units']=[{'W_um':w,'L_um':l,'orientation':o,'count':n} for (w,l,o),n in sorted(v['units'].items())]
        results.append({'cell':cell,'group':group,'pass':not errors,'centroid_delta_um':delta,'sides':rec,'errors':errors})
    return results

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['routes','centroid']);ap.add_argument('file',type=Path);ap.add_argument('--tolerance',type=float,default=0.01);ap.add_argument('--json',type=Path,help='Optional result file; leave stdout when omitted');ap.add_argument('--allow-angled',action='store_true',help='Euclidean piecewise constant-width paths; does not prove taper coverage/spacing')
    args=ap.parse_args()
    if not math.isfinite(args.tolerance) or args.tolerance<0:ap.error('invalid tolerance')
    with args.file.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    if not rows:ap.error('empty evidence CSV: no pass possible')
    if args.allow_angled and args.mode!='routes':ap.error('--allow-angled applies only to route checks')
    rs=route_checks(rows,args.tolerance,args.allow_angled) if args.mode=='routes' else centroid_checks(rows,args.tolerance)
    n=sum(not r['pass'] for r in rs);out={'scope':'Exported geometry evidence consistency only; NOT independent GDS, DRC, LVS, or PEX','mode':args.mode,'length_geometry':'euclidean' if args.allow_angled else 'manhattan','tolerance_um':args.tolerance,'evidence':str(args.file),'checked':len(rs),'failed':n,'rows':rs}
    data=json.dumps(out,indent=2,ensure_ascii=False)
    if args.json:args.json.write_text(data+'\n',encoding='utf-8'); print(f'{args.mode}: {len(rs)} checked, {n} failed; {args.json}')
    else:print(data)
    return 1 if n else 0

if __name__=='__main__':sys.exit(main())
