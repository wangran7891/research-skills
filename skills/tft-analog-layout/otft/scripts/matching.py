"""Reconstruct homologous paths from read-back origins, electrodes, buses, cut and pad locations."""
import json
import math
from collections import defaultdict

import klayout.db as K


def analyse(block):
    b = block
    f, s, r = (b.q(b.dim[key+"_wire_um"]) for key in ("gate","signal","return"))
    q2u = b.um

    def path(net, raw):
        data, via, previous, orientation = [], [], None, []
        lengths = defaultdict(int)
        for layer,width,pts in raw:
            pts=[p for j,p in enumerate(pts) if j==0 or p!=pts[j-1]]
            if len(pts)<2:
                continue
            if previous:
                tag,xy = previous
                b.check(xy==pts[0], "route discontinuity "+net)
                if tag!=layer:
                    cut = b.cuts.get(xy)
                    b.check(cut and {tag,layer}==set(b.p["stack"]["links"][cut]), "route cut "+net)
                    via.append([q2u(x) for x in xy])
            region = b.group(net,layer)
            for (x,y),(u,v) in zip(pts,pts[1:]):
                b.check(x==u or y==v,"non-Manhattan path")
                b.check(width%2==0,"trace off half-grid")
                pad=width//2
                # Gauge across each actual trace. Contact junctions are butt-ended.
                rect=K.Box(min(x,u)-(pad if x==u else 0),min(y,v)-(pad if y==v else 0),
                           max(x,u)+(pad if x==u else 0),max(y,v)+(pad if y==v else 0))
                b.check((K.Region(rect)-region).is_empty(),"insufficient route width on "+net)
                lengths[layer,width]+=abs(x-u)+abs(y-v)
                orientation.append("V" if x==u else "H")
            data.append([b.p["layers"][layer][0],q2u(width),[[q2u(x),q2u(y)] for x,y in pts]])
            previous = (layer,pts[-1])
        b.check(data,"no route")
        bends=sum(a!=z for a,z in zip(orientation,orientation[1:]))
        return data,via,dict(lengths),bends

    def compare(branch,left,right):
        a,aa,an,ab=left
        z,zz,zn,zb=right
        pa,va,la,ba=path(an,ab)
        pz,vz,lz,bz=path(zn,zb)
        b.check(la==lz and ba==bz and len(va)==len(vz) and [i[:2] for i in pa]==[i[:2] for i in pz],
                "route mismatch "+branch)
        b.run.paths.append(dict(cell=b.name,branch=branch,left=a+"."+aa,right=z+"."+zz,
              left_net=an,right_net=zn,left_route=json.dumps(pa),right_route=json.dumps(pz),
              via_L=json.dumps(va),via_R=json.dumps(vz),via_each=len(va),bends_each=ba,
              total_each_um=q2u(sum(la.values())),delta_um=0))

    def external(net,width):
        x,y,ax,ay=b.ports[net]
        layer="U" if b.p["stack"]["pad_mode"]=="upper" else "SD"
        return [(layer,width,[(ax,ay),(x,y)])]

    if b.kind=="amp":
        for a,z in [("OUTM","OUTP"),("INP","INM")]:
            for tag in ["G","SD","U"]:
                reflected=b.group(a,tag).transformed(K.Trans(K.Trans.M90))
                b.check((reflected ^ b.group(z,tag)).is_empty(),"mirror area mismatch "+tag+" "+a)
        for ii,jj,role in [("M1","M2","input"),("M3","M4","load")]:
            left=b.transistors[ii]
            right=b.transistors[jj]
            b.check(len(left["fingers"])==len(right["fingers"]),"unequal matched fingers")
            for m,(p,q) in enumerate(zip(left["fingers"],reversed(right["fingers"])),1):
                b.check(p["x"]==-q["x"] and p["y"]==q["y"], "asymmetric finger centers")
                routes=defaultdict(list)
                for idx,finger,dev,sign in [(ii,p,left,-1),(jj,q,right,1)]:
                    x,y=finger["x"],finger["y"]
                    center=dev["x"]
                    out="OUTM" if sign<0 else "OUTP"
                    _,_,ax,ay=b.ports[out]
                    bus=dev["lo"] if role=="input" else dev["hi"]
                    pin="D" if role=="input" else "S"
                    tx=finger[pin.lower()+"x"]
                    arr=[("SD",dev["tooth"],[(tx,y),(tx,bus)]),
                         ("SD",r,[(tx,bus),(center,bus)]),
                         ("SD",s,[(center,bus),(center,ay),(ax,ay)])]+external(out,s)
                    routes["to_output"].append((idx,pin,out,arr))
                    if role=="input":
                        gn="INP" if sign<0 else "INM"
                        _,_,px,py=b.ports[gn]
                        ex=center+sign*dev["gate_dx"]
                        gy=dev["gate_y"]
                        arr=[("G",finger["gate_width"],[(x,y),(x,gy)]),
                             ("G",f,[(x,gy),(ex,gy),(ex,y),(px,py)])]+external(gn,s)
                        routes["gate"].append((idx,"G",gn,arr))
                        tail=b.transistors["M5"]
                        sx=finger["sx"]
                        arr=[("SD",dev["tooth"],[(sx,y),(sx,dev["hi"])]),
                             ("SD",r,[(sx,dev["hi"]),(0,dev["hi"]),(0,tail["lo"])])]
                        routes["tail"].append((idx,"S","TAIL",arr))
                    else:
                        _,_,px,py=b.ports["VSS"]
                        dx=finger["dx"]
                        arr=[("SD",dev["tooth"],[(dx,y),(dx,dev["lo"])]),
                             ("SD",r,[(dx,dev["lo"]),(px,dev["lo"]),(px,py)])]+external("VSS",r)
                        routes["return"].append((idx,"D","VSS",arr))
                        cg=[(a,v) for (a,v),t in b.cuts.items() if t=="VG" and v==y and sign*a>0]
                        b.check(len(cg)==1,"load gate contact")
                        vx,vy=cg[0]
                        ex=center+sign*dev["gate_dx"]
                        gy=dev["gate_y"]
                        arr=[("G",finger["gate_width"],[(x,y),(x,gy)]),
                             ("G",f,[(x,gy),(ex,gy),(ex,y),(vx,vy)]),("U",s,[(vx,vy),(vx,dev["lo"])]),
                             ("SD",r,[(vx,dev["lo"]),(px,dev["lo"]),(px,py)])]+external("VSS",r)
                        routes["diode"].append((idx,"G","VSS",arr))
                for label,pair in routes.items():
                    compare(f"{role}_{m}_{label}",*pair)
    if b.kind=="centroid":
        locations={"A":[],"B":[]}
        for n in (1,2):
            pair=[]
            for side in ("A","B"):
                name=side+str(n)
                t=b.transistors[name]
                finger=t["fingers"][0]
                drain="D"+name
                _,_,x,y=b.ports[drain]
                dx=finger["dx"]
                arr=[("SD",t["tooth"],[(dx,finger["y"]),(dx,t["lo"])]),
                     ("SD",r,[(dx,t["lo"]),(x,t["lo"])]),
                     ("SD",s,[(x,t["lo"]),(x,y)])]+external(drain,s)
                pair.append((name,"D",drain,arr))
                b.check(x==finger["x"],"centroid branch moved")
                locations[side].append((finger["x"],finger["y"]))
                b.run.centroid.append(dict(cell=b.name,group="four_drain_coupon",side=side,finger=name,
                        x_um=q2u(finger["x"]),y_um=q2u(finger["y"]),w_um=finger["w"],l_um=finger["l"],
                        orientation="R90"))
            compare("drain_"+str(n),*pair)
        for j in (0,1):
            b.check(sum(v[j] for v in locations["A"])==sum(v[j] for v in locations["B"]),
                    "centroid mismatch")
        b.check("".join(k for _,k in sorted((v[0],k) for k,values in locations.items() for v in values))=="ABBA",
                "centroid sequence")
