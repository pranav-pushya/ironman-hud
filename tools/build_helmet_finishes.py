"""Sample view-dependent metal response and surface grain from the design sheet.

Usage: python tools/build_helmet_finishes.py <two-column, three-row finish sheet>
The outputs contain a material lookup on a normal disk and a monochrome detail
map. Neither contains a view of the helmet or a picture of the wearer.
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

from build_helmet import COS_YAW, SIN_YAW, TARGET, normals, section, unit


def masks():
    face = np.zeros((512,512),np.uint8)
    def paint(loop, value=255):
        cv2.fillPoly(face,[np.int32(loop)],value)
    paint([(250,131),(283,116),(305,125),(353,166),(367,173),(411,174),
           (419,150),(432,189),(436,233),(428,240),(414,246),(376,244),
           (303,225),(290,235),(256,224),(268,207)])
    paint([(239,250),(246,236),(255,229),(286,240),(301,251),(323,257),
           (366,261),(375,251),(402,252),(410,262),(428,259),(424,286),
           (400,357),(342,359),(321,373),(301,356),(297,329),(285,298),(260,276)])
    paint([(311,396),(340,373),(395,371),(391,390),(346,390),(325,403)])
    return cv2.erode(face,np.ones((7,7),np.uint8))>0


def material_lookup(gray, mask, normal, fallback, size=192):
    xy=np.rint((normal[mask,:2]*[.5,-.5]+.5)*(size-1)).astype(int)
    ids=xy[:,1]*size+xy[:,0]
    count=np.bincount(ids,minlength=size**2).reshape(size,size).astype(np.float32)
    total=np.bincount(ids,weights=gray[mask],minlength=size**2).reshape(size,size).astype(np.float32)
    result=fallback
    for blur in (19.,9.,3.8):
        weights=cv2.GaussianBlur(count,(0,0),blur)
        values=cv2.GaussianBlur(total,(0,0),blur)/np.maximum(weights,.00001)
        confidence=np.clip(weights/(weights+.22),0,1)
        result=result*(1-confidence)+values*confidence
    return np.uint8(np.clip(result,0,255))


def build(silver, chrome, directory):
    yy,xx=np.indices((512,512))
    w,d,c=section(yy.astype(float))
    span=np.hypot(w*COS_YAW,d*SIN_YAW)
    projected=(xx-253.-c*SIN_YAW)/span
    angles=np.arcsin(np.clip(projected,-1.,1.))-np.arctan2(d*SIN_YAW,w*COS_YAW)
    uv=np.stack([angles,(234.-yy)/200.],axis=-1)
    n=unit(normals(uv,.028)/[224.,200.,225.])
    view=np.stack([n[:,:,0]*COS_YAW+n[:,:,2]*SIN_YAW,n[:,:,1],
                   -n[:,:,0]*SIN_YAW+n[:,:,2]*COS_YAW],axis=-1)
    grey=[cv2.cvtColor(im,cv2.COLOR_BGR2GRAY) for im in (silver,chrome)]
    metal=masks()&(projected<.986)&(view[:,:,2]>.06)
    shell=(abs(projected)<.972)&(yy>38)&(yy<333)&(grey[0]<77)&(view[:,:,2]>.08)
    row,col=np.indices((192,192))
    x,y=col/95.5-1,1-row/95.5
    z=np.sqrt(np.maximum(0,1-x*x-y*y))
    key=np.exp(-((x+.31)/.23)**2-((y-.26)/.55)**2)
    rim=np.exp(-((x-.85)/.14)**2-((y-.07)/.67)**2)
    silver_cap=material_lookup(grey[0],metal,view,49+45*z+29*y+96*key+65*rim)
    chrome_cap=material_lookup(grey[1],metal,view,13+10*y+12*z+154*key**1.8+100*rim)
    shell_cap=material_lookup(grey[0],shell,view,17+10*z+15*y+36*key+20*rim)
    shell_cap=cv2.GaussianBlur(shell_cap,(0,0),3.)
    assert cv2.imwrite(str(directory/'finish-response.png'),cv2.merge([shell_cap,chrome_cap,silver_cap]))

    # Transfer only the fine variations within the material. Remove cast
    # lighting, eyes and panel borders to prevent duplicating them in the UV map.
    g=grey[0].astype(np.float32)
    detail=np.clip(g-cv2.GaussianBlur(g,(0,0),2.2),-17,17)
    inside=cv2.distanceTransform(metal.astype(np.uint8),cv2.DIST_L2,3)
    detail*=np.clip(inside/5.,0,1)
    row,col=np.indices((768,512))
    y=32.+405.*row/767.
    theta=-np.pi*col/511.
    w,d,c=section(y)
    x=253.+w*np.sin(theta)*COS_YAW+(c+d*np.cos(theta))*SIN_YAW
    sample=cv2.remap(detail,x.astype('f4'),y.astype('f4'),cv2.INTER_LINEAR)
    sample[theta < -1.25]=0
    assert cv2.imwrite(str(directory/'face-grain.png'),np.uint8(np.clip(128+4*sample,0,255)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet",type=Path)
    args=parser.parse_args()
    sheet=cv2.imread(str(args.sheet))
    if sheet is None or sheet.shape[0]*2 != sheet.shape[1]*3:
        parser.error("Expected the original two-column, three-row square finish sheet")
    cell=sheet.shape[1]//2
    build(cv2.resize(sheet[:cell,:cell],(512,512)),cv2.resize(sheet[2*cell:,cell:],(512,512)),
          TARGET.parent)
