"""tprobe.py repo cache latA lonA latB lonB [ext_m] [json_out]: build the anchor road tiles round A-B (anchor at the midpoint),
then drive a ghost car along the motorway carriageway through A toward B on the physics ground (graded terrain) and
every colliding mesh (decks, tunnels, barriers, cliffs). Reports walls (a surface > STEP over the car's within one step,
up to car height) and ground over the road. A wall is also a near-vertical face (a slab's edge, a parapet's end) the
lane's step crosses (zero area in plan: the top-face rays never see it). Env: ANCHOR=lat,lon (the game's anchor),
OFFS=a,b,.. lane offsets (m), MESHES=dmesh,tmesh,barrier_mesh[,rmesh], MINRANK, GRID=s0,s1 (the highest surface
over the lane |off|<=4 m), XS=s,.. cross-sections, VFONLY=1 (walls from vertical faces only), EDGE (m, default 1.0: a lane counts as on the drawn road where its line is
this far inside the edge of the piece it is on: a deck's spec width, tapered, about its lane shift / placement; a plan's
carriageway; walls carry on_road, each lane an on-road step line: the fixed OFFS sit off a one-lane ramp's 8.3 m deck,
or off a deck drawn 2 m beside its line, and read its neighbour's edge as a drop), TIEOLD=1 (the measured
ramp tie before TIE_OVERLAP_DZ_M)."""
import sys,os,queue,json,time
if __name__=="__main__":
    repo,cache=sys.argv[1:3]; la0,lo0,la1,lo1=map(float,sys.argv[3:7]); EXT=float(sys.argv[7]) if len(sys.argv)>7 else 250.
    OUT=sys.argv[8] if len(sys.argv)>8 else None
    sys.path.insert(0,os.path.join(repo,"server"))
import numpy as np
if os.environ.get("TIEOLD"):
    import roads as _r; _r.TIE_OVERLAP_DZ_M=_r.TIE_MEASURED_M
STEP=0.30; CAR_H=1.4; DS=0.5
# m round the run its tiles are loaded (TILEM): a wide deck's slab past a tile corner its line misses is drawn by the
# tile its line is in, beside the run's; on the run's own tiles alone the lanes fell 24.7 m at Fort Pitt's lower deck
# (midpoint anchor, s 183), the deck there in the game (2026-12-21)
TILE_MARGIN_M=20.0
def run_tiles(X,tile,margin):
    """Sorted (tx, ty) of every tile whose box comes within margin m (per axis) of a point of the run X (k, 2). Pure."""
    X=np.asarray(X,float)
    out=set()
    for x,y in X[:,:2]:
        for tx in range(int(np.floor((x-margin)/tile)),int(np.floor((x+margin)/tile))+1):
            for ty in range(int(np.floor((y-margin)/tile)),int(np.floor((y+margin)/tile))+1):
                out.add((tx,ty))
    return sorted(out)
def tris_of(mesh, origin):
    if mesh is None: return None
    P=np.asarray(mesh[0],float)+np.asarray(origin,float); T=np.asarray(mesh[1],np.int64).reshape(-1,3)
    return P[T]
class Ray:
    def __init__(self,tris,cell=8.):
        self.t=tris; self.c=cell; self.g={}
        lo=tris[:,:,:2].min(1); hi=tris[:,:,:2].max(1)
        i0=np.floor(lo/cell).astype(int); i1=np.floor(hi/cell).astype(int)
        for k in range(len(tris)):
            for a in range(i0[k,0],i1[k,0]+1):
                for b in range(i0[k,1],i1[k,1]+1): self.g.setdefault((a,b),[]).append(k)
    def zs(self,x,y):
        ks=self.g.get((int(np.floor(x/self.c)),int(np.floor(y/self.c))))
        if not ks: return np.zeros(0)
        t=self.t[ks]; a,b,c=t[:,0],t[:,1],t[:,2]
        v0=b[:,:2]-a[:,:2]; v1=c[:,:2]-a[:,:2]; v2=np.array([x,y])-a[:,:2]
        den=v0[:,0]*v1[:,1]-v1[:,0]*v0[:,1]
        ok=np.abs(den)>1e-12
        with np.errstate(all="ignore"):
            u=(v2[:,0]*v1[:,1]-v1[:,0]*v2[:,1])/den; v=(v0[:,0]*v2[:,1]-v2[:,0]*v0[:,1])/den
        m=ok&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)
        return (a[m,2]+u[m]*(b[m,2]-a[m,2])+v[m]*(c[m,2]-a[m,2]))
def _grid(rays,X,q,sA,ZP):
    T_=np.gradient(X,axis=0); T_/=np.hypot(*T_.T)[:,None]; N=np.c_[-T_[:,1],T_[:,0]]
    offs=np.arange(-4.0,4.11,0.25); worst=(0,0,0)
    0 and print("GRID off  "+" ".join("%5.2f"%o for o in offs))
    S0,S1=map(float,os.environ["GRID"].split(","))
    for sv in np.arange(S0,S1+0.01,1.0):
        k=int(np.argmin(np.abs(q-sA-sv))); row=[]
        for o in offs:
            P0=X[k]+N[k]*o; zz=[z for nm,r in rays if nm=="dmesh" for z in r.zs(*P0) if ZP[k]-0.6<z<ZP[k]+1.2]
            row.append(max(zz)-ZP[k] if zz else np.nan)
        for o,v in zip(offs,row):
            if np.isfinite(v) and v>worst[0]: worst=(v,sv,o)
        0 and print("GRID s %4.0f "%sv+" ".join("  ---" if not np.isfinite(v) else "%+5.2f"%v for v in row))
    print("LANESTEP max surface over the lane %.3f m at s %.0f off %+.2f"%worst)
def main():
    t0=time.time()
    import blockworker as bw,geodesy,roads,mapcells
    bw.init(cache,False,True,True,True,True,queue.Queue(),30,bw.AIRPORTS_POINTER,True)
    lam,lom=(la0+la1)/2,(lo0+lo1)/2; aid=7
    if os.environ.get("ANCHOR"): lam,lom=map(float,os.environ["ANCHOR"].split(","))
    fr=geodesy.EnuFrame(lam,lom,0.); g,_=bw._s.anchor(aid,lam,lom)
    A=np.array(fr.geodetic_to_enu(np.array([la0]),np.array([lo0]),0.))[:2,0]; B=np.array(fr.geodetic_to_enu(np.array([la1]),np.array([lo1]),0.))[:2,0]
    # the carriageway: rank>=118 plans and motorway deck parts, chained from the one nearest A toward B
    import deckseat
    W=EXT+300
    la,lo,_=fr.enu_to_geodetic(np.array([-W,W,-W,W]),np.array([-W,-W,W,W]),0.)
    keys=mapcells.cells_for_bbox(float(la.min()),float(lo.min()),float(la.max()),float(lo.max()))
    feats=[cd.layers.get("roads") for cd in mapcells.load_cells(bw._s.md,keys,("roads",))]
    pieces=[]; meta=[]      # meta: per piece (half width m, (k,) lateral shift m + left of its line or None)
    for p in g.plans(la,lo,roads_only=True):
        if p.rank>=int(os.environ.get('MINRANK','118')):
            pieces.append(("plan",np.asarray(p.xy,float)[:,:2],np.asarray(p.z,float),p.rid)); meta.append((float(p.road_half),None))
    el0=deckseat.tile_elev(fr,bw._s.dem.sample,16,g,bw.ground)
    shift_of=roads.deck_shift_fn(fr,feats); width_of=roads.deck_width_fn(fr,feats)
    for fid,spec,pxy,pz,_ in bw._bridges(None,fr,el0).parts(feats,(-W,-W,W,W)):
        pieces.append(("deck:"+str(getattr(spec,"cls",None)),np.asarray(pxy,float)[:,:2],np.asarray(pz,float),fid))
        try: sh=shift_of(fid,np.asarray(pxy,float)); ws=width_of(fid,np.asarray(pxy,float))
        except Exception as ex: print("deck shift/width",fid,type(ex).__name__,ex); sh=ws=None
        hw=float(spec.width)/2 if ws is None else np.asarray(ws,float)/2
        meta.append((hw,None if sh is None else np.asarray(sh,float)))
    for fid,spec,pxy,pz,_ in bw.tunnel_profiles(None,fr,el0,g).parts(feats,(-W,-W,W,W)):
        pieces.append(("tube:"+str(getattr(spec,"cls",None)),np.asarray(pxy,float)[:,:2],np.asarray(pz,float),fid)); meta.append((float(spec.width)/2,None))
    def dirn(e,j):
        j2=min(j+1,len(e)-1); j1=max(j-1,0); t=e[j2]-e[j1]; return t/max(np.hypot(*t),1e-9)
    dirAB=(B-A)/np.hypot(*(B-A))
    best=None
    for i,(kind,e,_z,_id) in enumerate(pieces):
        if kind!='plan' and not (os.environ.get('ANYDECK') or kind.endswith('motorway')): continue
        d=np.hypot(*(e-A).T); j=int(d.argmin())
        if d[j]>20 or dirn(e,j)@dirAB<0.3: continue
        if best is None or d[j]<best[0]: best=(d[j],i)
    assert best, "no carriageway at A"
    path=[pieces[best[1]][1]]; pz=[pieces[best[1]][2]]; used={best[1]}; kinds=[pieces[best[1]][0]]; pidx=[best[1]]
    for fwd in (True,False):
        for _ in range(40):
            end=path[-1][-1] if fwd else path[0][0]
            tin=(path[-1][-1]-path[-1][-2]) if fwd else (path[0][1]-path[0][0]); tin=tin/max(np.hypot(*tin),1e-9)
            cand=[]
            for i,(kind,e,_z,_id) in enumerate(pieces):
                if i in used: continue
                if kind!='plan' and not (os.environ.get('ANYDECK') or kind.endswith('motorway')): continue
                c=e[0] if fwd else e[-1]
                if np.hypot(*(c-end))>2.5: continue
                t=(e[1]-e[0]) if fwd else (e[-1]-e[-2]); t=t/max(np.hypot(*t),1e-9)
                if t@tin>0.85: cand.append((-(t@tin),i))
            if not cand: break
            i=min(cand)[1]; used.add(i)
            if fwd: path.append(pieces[i][1]); pz.append(pieces[i][2]); kinds.append(pieces[i][0]); pidx.append(i)
            else: path.insert(0,pieces[i][1]); pz.insert(0,pieces[i][2]); kinds.insert(0,pieces[i][0]); pidx.insert(0,i)
            L=sum(np.hypot(*np.diff(p,axis=0).T).sum() for p in path)
            P_=np.vstack(path)
            if fwd and np.hypot(*(P_[-1]-B))>EXT and np.hypot(*(P_-B).T).argmin()<len(P_)-1: break
            if not fwd and np.hypot(*(P_[0]-A))>EXT: break
    ids=kinds
    for pc in pieces:
        e=pc[1]; dd=np.hypot(*(e-(A+B)/2).T).min()
        if dd<150: print("PIECE",pc[0],pc[3],"near mid",round(float(dd)),"start",e[0].round(1),"z",pc[2][0].round(2),"end",e[-1].round(1),"z",pc[2][-1].round(2),"zmin",pc[2].min().round(2),"zmax",pc[2].max().round(2))
    xy=np.vstack([p if i==0 else p[1:] for i,p in enumerate(path)])
    zz=np.concatenate([z if i==0 else z[1:] for i,z in enumerate(pz)])
    # the drawn road's half width and lateral shift per vertex (a deck's spec width, tapered, and its lane shift /
    # placement, as build_tile draws it; a plan's carriageway half width): a lane off the drawn road is no lane
    def _pv(i,j):
        h,sh=meta[j]; n=len(path[i]); h=np.broadcast_to(np.asarray(h,float),(n,)); sh=np.zeros(n) if sh is None else sh
        return (h,sh) if i==0 else (h[1:],sh[1:])
    HV=np.concatenate([_pv(i,j)[0] for i,j in enumerate(pidx)]); SV=np.concatenate([_pv(i,j)[1] for i,j in enumerate(pidx)])
    s=np.r_[0,np.cumsum(np.hypot(*np.diff(xy,axis=0).T))]
    sA=s[np.hypot(*(xy-A).T).argmin()]; sB=s[np.hypot(*(xy-B).T).argmin()]
    q=np.arange(max(0,sA-EXT),min(s[-1],sB+EXT),DS)
    X=np.c_[np.interp(q,s,xy[:,0]),np.interp(q,s,xy[:,1])]; ZP=np.interp(q,s,zz)
    HQ=np.interp(q,s,HV); SQ=np.interp(q,s,SV)
    _b=np.cumsum([0]+[np.hypot(*np.diff(p,axis=0).T).sum() for p in path]); print("piece bounds s-sA",[round(float(v-s[np.hypot(*(xy-A).T).argmin()]),1) for v in _b],"z at bounds",[round(float(np.interp(v,s,zz)),2) for v in _b])
    print("path",ids,"len","len",round(s[-1]),"sA",round(sA),"sB",round(sB),"samples",len(q),flush=True)
    # tiles along the probed run
    tiles=run_tiles(X,roads.TILE,float(os.environ.get("TILEM",TILE_MARGIN_M)))
    print("tiles",tiles,flush=True)
    tris=[]; elev=None; grs=[]
    if os.environ.get("GRTRACE"):
        gx,gy=map(float,os.environ["GRTRACE"].split(","))
        def wrap(mod,name):
            f=getattr(mod,name)
            def w(*a,**k):
                out=f(*a,**k)
                rr=out[0] if isinstance(out,tuple) and out and isinstance(out[0],list) else out
                try:
                    for r in rr or []:
                        if abs(float(r[1])-gx)<2 and abs(float(r[2])-gy)<2: print("GRTRACE",name,[round(float(v),2) for v in r[:7]])
                except Exception as ex: pass
                return out
            setattr(mod,name,w)
        import guardrails as _g, medianbarriers as _m
        for nm in ("_median_rows","_drop_rows","_motesfri_rows","_kantstolpe_rows","_sign_rows"): wrap(bw,nm)
        wrap(_g,"forest_rows"); wrap(_m,"mapped_rows")
    for tx,ty in tiles:
        P=bw._tile_parts(lambda *a,**k:None,fr,(tx,ty),16,g,False,False,True,False,0.0,None,"US",None,(aid,lam,lom),(lam,lom))
        x0,y0=roads.tile_bbox(tx,ty)[:2]
        for nm in tuple(os.environ.get("MESHES","dmesh,tmesh,barrier_mesh").split(",")):
            t=tris_of(getattr(P,nm,None),(x0,y0,0.))
            if t is not None and len(t): tris.append((nm,t))
        cl=getattr(P,"cliff",None)
        if cl is not None:
            try:
                for k,m in (cl.items() if isinstance(cl,dict) else []):
                    t=tris_of(m,(x0,y0,0.)); 
                    if t is not None: tris.append(("cliff",t))
            except Exception as ex: print("cliff fmt",type(cl),ex)
            if not isinstance(cl,dict): print("cliff type",type(cl), getattr(cl,'_fields',None) or (len(cl) if hasattr(cl,'__len__') else ''))
        elev=P.elev
        gr=getattr(P,"guardrail_rows",None) or []
        if gr and os.environ.get("GRDUMP"): print("GR sample",type(gr[0]),repr(gr[0])[:600]); print("GR n",len(gr))
        grs.append(((x0,y0),gr))
        print("tile",tx,ty,"t",round(time.time()-t0),{nm:len(t) for nm,t in tris},flush=True)
    rays=[(nm,Ray(t)) for nm,t in tris]
    # vertical faces (a slab's edge, a deck's end, a wall: zero area in plan, which Ray.zs never finds): each near-
    # vertical triangle as its plan footprint (its longest horizontal extent) with its height range, crossed by a step
    # of a lane's line where it stands over the car's surface (> STEP) and starts under its roof (< CAR_H)
    VF=[]
    for nm,t in tris:
        n_=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]); nn=np.linalg.norm(n_,axis=1)
        v=(nn>1e-9)&(np.abs(n_[:,2])<0.3*np.maximum(nn,1e-12))
        for tri in t[v]:
            xy=tri[:,:2]; d=[(np.hypot(*(xy[a]-xy[b])),a,b) for a,b in ((0,1),(1,2),(0,2))]; L,a,b=max(d)
            if L<0.05: continue
            VF.append((nm,xy[a],xy[b],float(tri[:,2].min()),float(tri[:,2].max())))
    VG={}
    for i_,(nm,p0,p1,z0,z1) in enumerate(VF):
        lo_=np.floor(np.minimum(p0,p1)/8.).astype(int); hi_=np.floor(np.maximum(p0,p1)/8.).astype(int)
        for a in range(lo_[0],hi_[0]+1):
            for b in range(lo_[1],hi_[1]+1): VG.setdefault((a,b),[]).append(i_)
    def _cross(p,r,a,b):
        def o(u,v,w): return (v[0]-u[0])*(w[1]-u[1])-(v[1]-u[1])*(w[0]-u[0])
        return o(p,r,a)*o(p,r,b)<0 and o(a,b,p)*o(a,b,r)<0
    def vfaces(p,r,zc):
        ks=set(VG.get((int(np.floor(p[0]/8.)),int(np.floor(p[1]/8.))),[]))|set(VG.get((int(np.floor(r[0]/8.)),int(np.floor(r[1]/8.))),[]))
        for i_ in ks:
            nm,a,b,z0,z1=VF[i_]
            if z1>zc+STEP and z0<zc+CAR_H and _cross(p,r,a,b): return nm,z1
        return None
    print("vertical faces",len(VF))
    _grid(rays,X,q,sA,ZP) if os.environ.get("GRID") else None
    # guardrail / barrier Forest rows near the carriageway: lateral offset from the path's centre line
    rows=[r for _o,gr in grs for r in gr]
    gl=[]
    if rows:
        R_=np.array([[float(r[1]),float(r[2]),float(r[3]),float(r[6]) if len(r)>6 else 0.9,int(r[0])] for r in rows])
        Tc=np.gradient(X,axis=0); Tc/=np.hypot(*Tc.T)[:,None]
        for x_,y_,z_,h_,g_ in R_:
            d=np.hypot(X[:,0]-x_,X[:,1]-y_); k=int(d.argmin())
            if d[k]>12 or k in (0,len(X)-1): continue
            off=float((x_-X[k,0])*(-Tc[k,1])+(y_-X[k,1])*Tc[k,0])
            gl.append((float(q[k]-sA),off,z_,h_,int(g_),float(x_),float(y_)))
        gl.sort()
        inside=[r for r in gl if abs(r[1])<float(os.environ.get("GR_IN","4.5"))]
        print("guardrail rows near path %d, inside |off|<%s m: %d"%(len(gl),os.environ.get("GR_IN","4.5"),len(inside)))
        for r in inside[:int(os.environ.get("GR_N","40"))]: print("   GR s %7.1f off %+5.2f z %.2f h %.2f group %d at (%.1f,%.1f)"%r)
        res_gr=inside
    else: res_gr=[]
    halfw=7.0
    if os.environ.get("XS"):
        T0=np.gradient(X,axis=0); T0/=np.hypot(*T0.T)[:,None]; N0=np.c_[-T0[:,1],T0[:,0]]
        for sv in map(float,os.environ["XS"].split(",")):
            k=int(np.argmin(np.abs(q-sA-sv)))
            print("XS s=%.0f path z %.2f at %.1f %.1f"%(sv,ZP[k],X[k,0],X[k,1]))
            R_=float(os.environ.get("XSR","10")); D_=float(os.environ.get("XSD","0.5"))
            for off in np.arange(-R_,R_+0.01,D_):
                P0=X[k]+N0[k]*off; la_,lo_,_=fr.enu_to_geodetic(np.array([P0[0]]),np.array([P0[1]]),0.)
                zt0=float(np.asarray(elev(la_,lo_),float)[0])
                print("   off %+5.1f terrain %8.2f  meshes %s"%(off,zt0," ".join("%s:%.2f"%(nm[:2],z) for nm,r in rays for z in sorted(r.zs(*P0)))))
    offs=[float(v) for v in os.environ.get("OFFS","-5.25,-1.75,1.75,5.25").split(",")]
    EDGE=float(os.environ.get("EDGE","1.0"))   # m: a lane is on the drawn road where its line is this far inside the edge
    T_=np.gradient(X,axis=0); T_/=np.hypot(*T_.T)[:,None]; N=np.c_[-T_[:,1],T_[:,0]]
    res={"walls":[],"into_ground":[],"guardrails_inside":res_gr}
    for off in offs:
        Y=X+N*off
        la_,lo_,_=fr.enu_to_geodetic(Y[:,0],Y[:,1],0*Y[:,0])
        zt=np.asarray(elev(la_,lo_),float)
        cur=None; prof=[]
        onr=np.abs(off-SQ)<=HQ-EDGE
        for k in range(len(Y)):
            surf=[("terrain",zt[k])]+[(nm,z) for nm,r in rays for z in r.zs(*Y[k])]
            # (a lane coming onto the drawn road, where it widens or its line moves over: set down on it again, as at the
            # start; off the road it followed whatever was under it, and a fall there is no fall of the road's)
            if cur is None or (onr[k] and not onr[k-1]):
                cur=min((z for _,z in surf),key=lambda z:abs(z-ZP[k])) ; prof.append(cur); continue
            sup=[(nm,z) for nm,z in surf if z<=cur+STEP]
            hit=[(nm,z) for nm,z in surf if cur+STEP<z<=cur+CAR_H] if not os.environ.get("VFONLY") else []
            if not hit and k>0:
                vh=vfaces(Y[k-1],Y[k],cur)
                if vh: hit=[("vface:"+vh[0],vh[1])]
            if hit:
                nm,z=min(hit,key=lambda t:t[1]); res["walls"].append(dict(off=off,on_road=bool(onr[k]),s=float(q[k]-sA),what=nm,rise=float(z-cur),x=float(Y[k,0]),y=float(Y[k,1]),lat=float(la_[k]),lon=float(lo_[k])))
            if sup: nm,z=max(sup,key=lambda t:t[1]); 
            else: nm,z="fall",max(z for _,z in surf)  # nothing under: take what is there
            if nm!="terrain" and zt[k]>z+0.3 and zt[k]<=z+CAR_H+3: res["into_ground"].append(dict(off=off,s=float(q[k]-sA),over=float(zt[k]-z),lat=float(la_[k]),lon=float(lo_[k])))
            cur=z; prof.append(cur)
        prof=np.array(prof); d=np.diff(prof)
        h=int(2.5/DS); V=60.0
        acc=np.zeros(len(prof)); acc[h:-h]=V*V*(prof[2*h:]+prof[:-2*h]-2*prof[h:-h])/(2.5**2)/9.81
        res.setdefault("lanes",[]).append(dict(off=off,s=(q-sA).tolist(),z=prof.tolist(),zt=zt.tolist()))
        i1,i2=int(acc.argmax()),int(acc.argmin())
        print("lane off %+.2f: max step down %.2f at s %.0f, up %.2f at s %.0f | at 216 km/h: sag %.1f g at s %.0f, crest %.1f g at s %.0f | steps>=0.08m: %d"%(off,-d.min(),q[d.argmin()]-sA,d.max(),q[d.argmax()]-sA,acc[i1],q[i1]-sA,acc[i2],q[i2]-sA,int((np.abs(d)>=0.08).sum())))
        both=onr[1:]&onr[:-1]; dn=np.where(both,-d,0.0); up=np.where(both,d,0.0)
        print("   on the drawn road %.0f %% of the run (|off - shift| <= half width - %.1f m): max step down %.2f at s %.0f, up %.2f at s %.0f"%(100*onr.mean(),EDGE,dn.max(),q[1:][dn.argmax()]-sA,up.max(),q[1:][up.argmax()]-sA))
        res.setdefault("lane_stats",[]).append(dict(off=off,on_road_share=float(onr.mean()),on_road_step_dn=float(dn.max()),on_road_step_up=float(up.max()),step_dn=float(-d.min()),step_up=float(d.max()),sag_g=float(acc[i1]),crest_g=float(acc[i2]),s_sag=float(q[i1]-sA),s_crest=float(q[i2]-sA),nsteps=int((np.abs(d)>=0.08).sum())))
    # collapse wall hits into events (per lane, s within 3 m)
    for key in ("walls","into_ground"):
        ev=[]
        for r in sorted(res[key],key=lambda r:(r["off"],r["s"])):
            if ev and ev[-1]["off"]==r["off"] and ev[-1].get("on_road")==r.get("on_road") and r["s"]-ev[-1]["s1"]<=3: ev[-1]["s1"]=r["s"]; ev[-1]["n"]+=1; continue
            ev.append(dict(r,s1=r["s"],n=1))
        res[key+"_events"]=ev
        print(key,"events",len(ev))
        for e in ev[:40]: print("  ",{k:(round(v,2) if isinstance(v,float) else v) for k,v in e.items() if k not in("x","y")})
    onw=sum(1 for e in res["walls_events"] if e.get("on_road"))
    print("RESULT walls %d (on the drawn road %d) into_ground %d guardrails_inside %d  t %.0f"%(len(res["walls_events"]),onw,len(res["into_ground_events"]),len(res_gr),time.time()-t0))
    if OUT: json.dump(res,open(OUT,"w"),indent=0)
if __name__=="__main__":
    main()
