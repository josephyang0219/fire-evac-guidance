import os,sys,json,numpy as np,cv2
from scipy import ndimage as ndi
def load(d,cam):
    fs=sorted(f for f in os.listdir(d) if f.startswith(cam))
    ims=np.stack([cv2.imread(os.path.join(d,f)).astype(np.float32) for f in fs])
    return fs,ims
def analyze(d,cam,K=15,pct=25,k_noise=4.0,absmin=7.0,minpix=300):
    fs,ims=load(d,cam)
    N=len(fs)
    small=np.stack([cv2.resize(im,(16,12),interpolation=cv2.INTER_AREA).ravel() for im in ims])
    lum=ims.max(axis=3)  # brightness via max channel
    lumb=np.stack([cv2.GaussianBlur(l,(0,0),2.0) for l in lum])
    out=[]
    for i in range(N):
        dist=np.abs(small-small[i]).mean(1); dist[i]=1e9
        nb=np.argsort(dist)[:K]
        # prefer neighbours far in time too (to avoid same smoke) : drop within +-1
        bg=np.percentile(lumb[nb],pct,axis=0)
        diff=lumb[i]-bg
        off=np.median(diff); diff-=off
        noise=1.4826*np.median(np.abs(diff-np.median(diff)))+1e-3
        thr=max(absmin,k_noise*noise)
        m=diff>thr
        m=ndi.binary_opening(m,iterations=1)
        lab,n=ndi.label(ndi.binary_dilation(m,iterations=6))
        lab=lab*m
        boxes=[]
        if n:
            sizes=ndi.sum(m,lab,range(1,n+1))
            for j,s in enumerate(sizes):
                if s<minpix: continue
                ys,xs=np.where(lab==j+1)
                peak=float(np.percentile(diff[ys,xs],95)); sat=float((lum[i][ys,xs]>245).mean())
                x0,x1=np.percentile(xs,[1,99]);y0,y1=np.percentile(ys,[1,99])
                boxes.append(dict(b=[float(x0),float(y0),float(x1),float(y1)],pix=int(s),peak=peak,mean=float(diff[ys,xs].mean()),sat=sat))
        out.append(dict(f=fs[i],noise=float(noise),off=float(off),nbdist=float(dist[nb].mean()),boxes=boxes))
    return out
if __name__=="__main__":
    d,cam,o=sys.argv[1:4]
    json.dump(analyze(d,cam),open(o,"w"))
