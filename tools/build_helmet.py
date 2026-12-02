"""Build the original articulated helmet asset. Run with the project Python."""
import json
import struct
from collections import defaultdict
from pathlib import Path

import numpy as np


TARGET = Path(__file__).resolve().parents[1] / "holo/helmet/assets/helmet.glb"
MATERIALS = {
    "gasket": ((.017, .020, .024), .22, .68),
    "shell": ((.055, .060, .067), .67, .38),
    "trim": ((.092, .104, .116), .77, .32),
    "face": ((.58, .61, .64), .91, .29),
    "lens": ((.035, .45, .77), .12, .20),
    "emitter": ((.72, .95, 1.), .05, .15),
    "inset": ((.023, .027, .032), .38, .48),
}


# Horizontal sections of the three-quarter design drawing. Distances are pixels
# in a 512-square drawing: elevation, rear silhouette, nose silhouette, sagittal line.
SECTIONS = np.array([
    (32,231,235,234), (36,202,271,259), (47,172,308,289),
    (66,143,345,319), (90,120,375,347), (120,100,399,368),
    (160,86,421,385), (202,79,434,392), (237,79,438,393),
    (259,84,433,390), (286,93,426,386), (310,104,417,382),
    (336,125,408,378), (356,151,401,375), (375,185,396,373),
    (395,230,391,369), (414,270,385,365), (428,304,379,361),
    (435,328,366,354), (437,345,351,349)
], dtype=float)
YAW = np.radians(44.)
SIN_YAW, COS_YAW = np.sin(YAW), np.cos(YAW)
Y, LEFT, RIGHT, MIDLINE = SECTIONS.T
center = (LEFT+RIGHT)*.5
span = (RIGHT-LEFT)*.5
depth = (MIDLINE-center)/SIN_YAW
width = np.sqrt(span**2-((MIDLINE-center)**2))/COS_YAW
# Interpolate the squared radii so the crown closes with a rounded pole.
SECTION_VALUES = np.column_stack((width**2, depth**2, (center-253.)/SIN_YAW))
secants = np.diff(SECTION_VALUES,axis=0)/np.diff(Y)[:,None]
SLOPES = np.zeros_like(SECTION_VALUES)
SLOPES[0], SLOPES[-1] = secants[0], secants[-1]
same = secants[:-1]*secants[1:] > 0
np.divide(2*secants[:-1]*secants[1:], secants[:-1]+secants[1:],
          out=SLOPES[1:-1], where=same)


def _interpolate_sections(y):
    y = np.clip(y,Y[0],Y[-1])
    i = np.clip(np.searchsorted(Y,y)-1,0,len(Y)-2)
    delta = Y[i+1]-Y[i]
    t = (y-Y[i])/delta
    t, delta = t[...,None], delta[...,None]
    values = ((1+2*t)*(1-t)**2*SECTION_VALUES[i] + t*(1-t)**2*delta*SLOPES[i]
              + t**2*(3-2*t)*SECTION_VALUES[i+1] + t**2*(t-1)*delta*SLOPES[i+1])
    return values


# Fair the measured stations into a continuous die. Small tracing variations
# otherwise appear as horizontal bands when the chrome reflects a narrow light.
_HEIGHTS = np.linspace(Y[0],Y[-1],2026)
_values = _interpolate_sections(_HEIGHTS)
_offset = np.arange(-110,111)*.2
_kernel = np.exp(-.5*(_offset/8.)**2)
_kernel /= _kernel.sum()
_fair = np.column_stack([np.convolve(np.pad(v,(110,110),mode='edge'),_kernel,mode='valid')
                         for v in _values.T])
_blend = np.clip(np.minimum(_HEIGHTS-Y[0],Y[-1]-_HEIGHTS)/22.,0,1)[:,None]
_profile = _values+(_fair-_values)*_blend**2*(3.-2.*_blend)
_profile[:,:2] = np.sqrt(np.maximum(1,_profile[:,:2]))


def section(y):
    return tuple(np.interp(y,_HEIGHTS,col) for col in _profile.T)


def drawing(points):
    """Back-project the visible contour onto the shell. None marks the center seam."""
    y = np.array([p[1] for p in points], dtype=float)
    w,d,c = section(y)
    r = np.hypot(w*COS_YAW,d*SIN_YAW)
    u = np.array([0 if p[0] is None else p[0] for p in points])
    angle = np.arcsin(np.clip((u-253-c*SIN_YAW)/r,-.9999,.9999))-np.arctan2(d*SIN_YAW,w*COS_YAW)
    angle[[p[0] is None for p in points]] = 0.
    return np.column_stack([angle,(234.-y)/200.])


_cheek_crease = drawing([(259,237),(275,257),(302,284),(325,327),(339,359),(345,375)])
_crease_curve = np.polyfit(_cheek_crease[:,1],np.abs(_cheek_crease[:,0]),2)


def skin(uv, lift):
    angle, z = uv[...,0],uv[...,1]
    w,d,c = section(234.-z*200.)
    # Localized malar recess, below the metal and forward of the covered ear.
    pocket = np.exp(-((np.abs(angle)-.91)/.24)**2-((z+.45)/.23)**2)
    crease = np.polyval(_crease_curve,z)
    ridge = .016*np.exp(-((np.abs(angle)-crease)/.175)**2-((z+.39)/.34)**4)
    radial = lift-.051*pocket+ridge
    # Give the cup and headband their clearance at the sides and at the crown.
    # The extra width is localized behind the outer edges of the visor.
    cup = 1.+.115*np.sin(angle)**4*np.exp(-((z+.03)/.68)**4)
    top = .096*np.maximum(z-.30,0.)**1.4/.71**1.4
    return np.stack(((w/224.+radial)*np.sin(angle)*cup, z+top+lift*.35*z,
                     c/225.+(d/225.+radial)*np.cos(angle)), axis=-1)


def unit(v):
    lengths = np.linalg.norm(v,axis=-1,keepdims=True)
    return np.divide(v,lengths,out=np.zeros_like(v),where=lengths>1e-12)


def normals(uv,lift):
    du = skin(uv+[.0006,0],lift)-skin(uv-[.0006,0],lift)
    dv = skin(uv+[0,.0004],lift)-skin(uv-[0,.0004],lift)
    return unit(np.cross(du,dv))


def rounded(path, radius, flush):
    """Fillet cut corners on the unwrapped surface before pressing the metal."""
    out = []
    for i,b in enumerate(path):
        to_a, to_c = path[i-1]-b, path[(i+1)%len(path)]-b
        la, lc = np.linalg.norm(to_a), np.linalg.norm(to_c)
        if min(la,lc)<1e-7:
            continue
        cut = min(radius, .38*la, .38*lc)
        if cut < .001 or (flush and abs(b[0])<1e-9):
            out.append(b)
            continue
        a, c = b+to_a*cut/la, b+to_c*cut/lc
        out.extend((a, .25*a+.5*b+.25*c, c))
    return np.array(out)


class Panels:
    def __init__(self):
        self.parts = defaultdict(list)

    def grid(self, part, mat, points, direction=None):
        if direction is None:
            dv,du = np.gradient(points,axis=(0,1))
            direction = unit(np.cross(du,dv))
        rows,cols = points.shape[:2]
        idx = np.arange(rows*cols).reshape(rows,cols)
        a,b,c,d = idx[:-1,:-1],idx[:-1,1:],idx[1:,1:],idx[1:,:-1]
        faces = np.stack([a,b,c,a,c,d],axis=-1).ravel()
        self.parts[part,mat].append((points.reshape(-1,3),direction.reshape(-1,3),faces))

    def stamp(self, part, mat, path, lift, *, radius=.022, bevel=.006, flush=False):
        # Positive winding in (longitude, height) points out of the helmet.
        ring = rounded(np.array(path),radius,flush)
        next_ring = np.roll(ring,-1,axis=0)
        if np.sum(ring[:,0]*next_ring[:,1]-ring[:,1]*next_ring[:,0]) < 0:
            ring = ring[::-1]
        edges = unit(np.roll(ring,-1,axis=0)-ring)
        inward = edges[:,[1,0]]*[-1,1]
        bisector = unit(inward+np.roll(inward,1,axis=0))
        inset = bevel*bisector / np.maximum(.45,(bisector*inward).sum(axis=1,keepdims=True))
        if flush:
            inset[np.abs(ring[:,0]) < 1e-8,0] = 0.
        inner = ring+inset
        # Slice at every contour vertex as well as at regular elevations.
        # This preserves the re-entrant cheek cutouts without fan triangles.
        heights = np.unique(np.round(np.r_[inner[:,1], np.arange(inner[:,1].min(),inner[:,1].max(),.052)],8))
        a,b = inner,np.roll(inner,-1,axis=0)
        for low,high in zip(heights,heights[1:]):
            if high-low < 1e-7:
                continue
            mid = (low+high)*.5
            crosses = (np.minimum(a[:,1],b[:,1])<mid)&(np.maximum(a[:,1],b[:,1])>mid)
            start, end = a[crosses],b[crosses]
            slope = (end[:,0]-start[:,0])/(end[:,1]-start[:,1])
            lower, upper = start[:,0]+slope*(low-start[:,1]), start[:,0]+slope*(high-start[:,1])
            order = np.argsort(lower+upper)
            for l,r in zip(order[::2],order[1::2]):
                lo,hi = min(lower[l],upper[l]),max(lower[r],upper[r])
                knots = np.r_[lo-1e-8, np.arange(np.ceil(lo/.055)*.055,hi,.055),hi+1e-8]
                uv = np.stack([np.column_stack([np.clip(knots,lower[l],lower[r]),np.full(len(knots),low)]),
                               np.column_stack([np.clip(knots,upper[l],upper[r]),np.full(len(knots),high)])])
                self.grid(part,mat,skin(uv,lift),normals(uv,lift))
                # The underside is visible while the rigid panels are in motion.
                self.grid(part,"inset",skin(uv[:,::-1],lift-.020),-normals(uv[:,::-1],lift-.020))
        # Rolled shoulders and a dark return lip follow every physical edge.
        for j in range(len(ring)):
            k = (j+1)%len(ring)
            if flush and abs(ring[j,0])+abs(ring[k,0]) < 1e-8:
                continue
            steps = max(2,1+int(np.ceil(np.linalg.norm(ring[k]-ring[j])/.032)))
            s = np.linspace(0,1,steps)[:,None]
            outer, top = ring[j]+s*(ring[k]-ring[j]),inner[j]+s*(inner[k]-inner[j])
            foot, edge, face = skin(outer,lift-.020),skin(outer,lift-bevel),skin(top,lift)
            self.grid(part,mat,np.stack([edge,face]))
            self.grid(part,"inset",np.stack([foot,edge]))

    def drawn(self, part, mat, points, lift, *, mirror=False, symmetric=False, **options):
        path = drawing(points)
        if symmetric:
            path = np.vstack([path,path[-2:0:-1]*[-1,1]])
        if mirror:
            path[:,0] *= -1
        self.stamp(part,mat,path,lift,**options)

def design():
    p = Panels()
    az, el = np.meshgrid(np.linspace(-np.pi,np.pi,121),np.linspace((234.-437)/200.,(234.-32)/200.,105))
    uv = np.stack([az,el],axis=-1)
    p.grid("inner_shell","gasket",skin(uv,0.),normals(uv,0.))
    for at_top in (False, True):
        edge = skin(uv[-1 if at_top else 0],0.)
        center = edge.mean(axis=0)
        tip = center+(edge-center)*.0001
        p.grid("inner_shell","gasket",np.stack([edge,tip] if at_top else [tip,edge]))

    # The black crown reaches down between the two horns of the removable visor.
    p.drawn("crown","shell",[(None,52),(251,51),(216,55),(191,67),(178,83),(178,93),
            (234,107),(255,121),(280,110),(296,116),(321,134),(354,165),
            (366,171),(None,172)],.021,symmetric=True,radius=.037)
    p.drawn("crown","shell",[(None,71),(302,70),(274,84),(257,99),(258,112),
            (284,104),(306,119),(339,145),(356,161),(None,162)],.034,symmetric=True)
    p.drawn("crown","shell",[(None,90),(324,88),(335,103),(358,139),(None,143)],
            .043,symmetric=True,bevel=.004)
    # The bridge and brow are a single pressing. A compact socket is cut into
    # each side; a smooth bridge spans between the illuminated optics.
    p.drawn("faceplate","face",[(None,174),(363,172),(353,166),(329,143),
            (304,123),(284,116),(279,118),(292,155),(300,189),(303,217),
            (295,226),(303,226),(338,235),(366,241),(373,246),(None,248)],
            .040,symmetric=True,radius=.014,bevel=.004)
    # Sides of the lower visor meet on exactly the same die. Its finish and
    # surface normal run through the center joint when the two carriers latch.
    lower = [(None,251),(374,249),(366,259),(343,258),(317,254),(302,249),
             (292,241),(284,237),(255,227),(242,240),(238,251),(243,262),
             (265,278),(282,295),(293,316),(298,336),(299,356),(321,376),
             (338,364),(348,361),(None,361)]
    for side, mirror, sign in (("right",False,-1),("left",True,1)):
        def panel(name,mat,points,lift,**kwargs):
            p.drawn(side+"_"+name,mat,points,lift,mirror=mirror,**kwargs)
        panel("nasal","face",lower,.038,radius=.020,bevel=.004,flush=True)
        panel("cheek","face",[(250,135),(253,129),(277,118),(291,156),(299,190),
              (301,218),(285,235),(255,224),(269,207)],.032,radius=.013,bevel=.005)
        # Terminating cuts at the crown key and eye lock are just wide enough
        # to catch light. Each follows the part that actually carries the lock.
        for part,outline,depth in [
            ("faceplate",[(281,118),(286,118),(294,127),(286,131),(280,123)],.0418),
            ("faceplate",[(350,160),(354,163),(362,182),(354,177),(361,180)],.0416),
            ("faceplate",[(366,211),(368,213),(377,233),(374,243),(375,233)],.0416),
            (side+"_nasal",[(367,260),(369,260),(372,272),(366,279),(371,272)],.0398),
        ]:
            p.drawn(part,"inset",outline,depth,mirror=mirror,radius=.002,bevel=.0009)
        # The eye has a raised black lip, a bevelled lens and a smaller emitter.
        for mat, contour, lift in [
            ("inset",[(285,236),(296,225),(308,227),(363,240),(373,244),
                      (368,257),(356,260),(315,255),(302,251)],.019),
            ("lens", [(294,235),(302,228),(313,231),(365,243),(360,254),
                      (344,254),(313,249),(300,244)],.027),
            ("emitter",[(299,235),(304,231),(315,234),(360,244),(356,251),
                        (345,251),(314,246),(304,242)],.031),
        ]:
            p.drawn("optics",mat,contour,lift,mirror=mirror,radius=.006,bevel=.0018)

        # Single smooth circumaural cover, bordered by temple and occipital
        # plates. There is no second circular cap stacked above the earcup.
        panel("ear_guard","shell",[(84,247),(97,231),(116,218),(135,212),
              (149,216),(166,231),(185,252),(202,264),(215,270),(210,282),
              (187,311),(169,324),(150,328),(129,323),(109,308),(96,283)],
              .025,radius=.067,bevel=.007)
        panel("temple","shell",[(140,209),(143,175),(152,142),(163,139),
              (188,149),(207,169),(220,192),(225,210),(213,223),(208,244),
              (211,263),(193,255),(174,237),(154,217)],.022,radius=.041)
        panel("temple","shell",[(162,135),(166,108),(179,83),(203,82),(225,90),
              (244,102),(257,117),(244,131),(260,203),(251,216),(230,209),
              (222,184),(203,159),(183,145)],.030,radius=.025)
        panel("temple","trim",[(228,213),(250,219),(260,210),(266,204),(255,222),
              (238,244),(234,257),(211,245),(215,226)],.018,radius=.011)
        panel("crown_wing","shell",[(94,150),(103,119),(124,87),(143,75),(171,69),
              (177,73),(165,95),(155,125),(150,139),(140,167),(113,158)],
              .023,radius=.052)
        panel("crown_wing","shell",[(144,70),(169,48),(200,37),(225,34),(250,35),
              (254,43),(227,47),(202,56),(178,72),(170,68)],.025,radius=.022)
        panel("crown_wing","shell",[(81,198),(86,172),(94,153),(113,161),
              (139,170),(135,209),(117,216),(98,231),(90,216)],.017,radius=.032)
        panel("yoke","shell",[(233,252),(242,267),(265,284),(281,305),
              (292,332),(296,358),(279,370),(249,348),(239,330),(232,301),
              (241,281)],.021,radius=.027)
        panel("yoke","shell",[(211,281),(228,287),(234,310),(239,343),
              (275,372),(271,395),(249,389),(205,366),(180,345),(172,325)],
              .017,radius=.035)
        panel("yoke","shell",[(299,361),(320,378),(307,391),(283,379),
              (280,373)],.023,radius=.010)
        for a,z in [(246,251),(251,201),(237,133),(229,229)]:
            pos = drawing([(a,z)])[0]
            pos[0] *= -1 if mirror else 1
            rivet = side+("_nasal" if z==251 else "_temple")
            for mat,r,h in [("inset",.014,.043),("trim",.008,.044)]:
                theta = np.linspace(0,2*np.pi,13)[:-1]
                ring = pos + r*np.stack([np.cos(theta)*1.4,np.sin(theta)],axis=1)
                p.stamp(rivet,mat,ring,h,radius=0,bevel=.0007)
        # Panels continue around the hidden hemisphere; the right and left
        # pieces meet at the nape with the same shell thickness as the near side.
        for lo,hi,a in [(-.88,-.52,106),(-.51,-.08,108),(-.07,.32,115),
                        (.33,.68,107),(.69,.91,92),(.92,1.007,72)]:
            arc = np.array([(a,lo+.045),(129,lo),(179.9,lo+.015),
                            (179.9,hi),(132,hi-.014),(a+3,hi-.06)])
            arc[:,0] = sign*np.radians(arc[:,0])
            p.stamp(side+"_rear","shell",arc,.016,radius=.020,bevel=.004)

    p.drawn("jaw","inset",[(None,362),(347,363),(339,368),(322,380),(327,389),
            (347,377),(None,373)],.018,symmetric=True,radius=.010,bevel=.002)
    p.drawn("jaw","face",[(None,371),(345,372),(321,384),(311,397),(325,405),
            (344,393),(357,390),(None,390)],.030,symmetric=True,radius=.013,bevel=.003)
    p.drawn("jaw","shell",[(None,393),(357,393),(345,395),(328,406),(307,408),
            (301,421),(322,431),(None,433)],.023,symmetric=True,radius=.019)
    # Three overlapping neck lames recede behind the forward chin. Their top
    # edge rides higher at the nape, as it does on the reference helmet.
    phi = np.linspace(-np.pi,np.pi,101)
    for band in (-1,0,1,2):
        q = np.array([0,.07,.20,.77,.96,1.])[:,None]
        level = q if band < 0 else (band+q*.98)/3
        front = (1.+np.cos(phi))*.5
        bottom = -1.125+.20*front**2
        z = bottom + level*(-.48-.37*front-bottom)
        shoulder = -.014 if band < 0 else .006*np.sin(np.pi*q)+.005*(1-q)
        rx = .397-.016*level+shoulder
        rz = .390+.035*level+shoulder
        collar = np.stack([rx*np.sin(phi),z,rz*np.cos(phi)-.079],axis=-1)
        p.grid("collar","inset",collar)
    return p


def write_glb(panels, path):
    """Emit a self-contained glTF 2.0 mesh with a named node per moving part."""
    doc = {"asset":{"version":"2.0","generator":"IronMan helmet authoring tool"},
           "scene":0, "scenes":[{"nodes":[]}], "nodes":[], "meshes":[],
           "bufferViews":[], "accessors":[], "materials":[]}
    binary = bytearray()
    def accessor(data, kind, component):
        binary.extend(bytes((-len(binary)) % 4))
        views, accessors = doc["bufferViews"], doc["accessors"]
        views.append({"buffer":0,"byteOffset":len(binary),"byteLength":data.nbytes})
        binary.extend(data.tobytes())
        acc = {"bufferView":len(views)-1,"componentType":component,"count":len(data),"type":kind}
        if kind == "VEC3":
            acc.update(min=data.min(axis=0).tolist(), max=data.max(axis=0).tolist())
        accessors.append(acc)
        return len(accessors)-1
    for name,(color,metal,rough) in MATERIALS.items():
        mat = {"name":name,"pbrMetallicRoughness":{"baseColorFactor":[*color,1],
               "metallicFactor":metal,"roughnessFactor":rough}}
        if name in ("lens","emitter"):
            mat["emissiveFactor"] = list(color)
        doc["materials"].append(mat)
    parents = {}
    for (part,material), patches in panels.parts.items():
        if part not in parents:
            parents[part] = len(doc["nodes"])
            doc["scenes"][0]["nodes"].append(parents[part])
            doc["nodes"].append({"name":part,"children":[]})
        positions, normals, elements = [], [], []
        offset = 0
        for points, directions, idx in patches:
            elements.append(idx + offset)
            positions.append(points)
            normals.append(directions)
            offset += len(points)
        attrs = {key:accessor(np.concatenate(values).astype("<f4"),"VEC3",5126)
                 for key,values in [("POSITION",positions),("NORMAL",normals)]}
        if material == "face":
            x,z,f = np.concatenate(positions).T
            # Undo the extra headband clearance to recover the die coordinates.
            raw = z.copy()
            for _ in range(4):
                raw = z-.096*np.maximum(raw-.30,0.)**1.4/.71**1.4
            y = 234.-200.*raw
            w,d,c = section(y)
            theta = np.arctan2(x/(w/224.+.035), (f-c/225.)/(d/225.+.035))
            uv = np.column_stack([np.abs(theta)/np.pi,np.clip((y-32.)/405.,0,1)])
            attrs["TEXCOORD_0"] = accessor(uv.astype("<f4"),"VEC2",5126)
        idx = accessor(np.concatenate(elements).astype("<u4"),"SCALAR",5125)
        name = f"{part}_{material}"
        doc["nodes"][parents[part]]["children"].append(len(doc["nodes"]))
        doc["nodes"].append({"name":name,"mesh":len(doc["meshes"])})
        doc["meshes"].append({"name":name,"primitives":[{"attributes":attrs,
                              "indices":idx,"material":list(MATERIALS).index(material)}]})
    doc["buffers"] = [{"byteLength":len(binary)}]
    metadata = json.dumps(doc, separators=(",",":")).encode()
    metadata += b" " * ((-len(metadata)) % 4)
    binary.extend(bytes((-len(binary)) % 4))
    length = 28 + len(metadata) + len(binary)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sII",b"glTF",2,length) +
                     struct.pack("<I4s",len(metadata),b"JSON") + metadata +
                     struct.pack("<I4s",len(binary),b"BIN\x00") + binary)


if __name__ == "__main__":
    write_glb(design(), TARGET)
