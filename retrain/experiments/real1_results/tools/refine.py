import os,json,cv2,numpy as np
from scipy import ndimage as ndi
REG={("s2","2E"):{8:"a1-c3",10:"a1-c3",12:"a1-c3",14:"a1-c3",16:"c1-e2",28:"a1-d3",30:"a1-c3",34:"b1-d2",48:"d1-f4",56:"a1-b3",60:"c1-e2",62:"f1-h3",64:"a1-d2",70:"c2-e3",72:"e2-f3"},
     ("s2","2W"):{8:"f1-h3",12:"f1-h3",26:"e2-g4",28:"f2-h4"},
     ("s3","2E"):{52:"d1-g2",54:"d1-g2",60:"f2-h3",62:"a1-c2",76:"c1-d3",78:"a1-d2",82:"c1-d2",84:"c1-d3",94:"f2-h3",100:"a1-c2"}}
def cell(r):
    a,b=r.split("-");x0=(ord(a[0])-97)*40;y0=(int(a[1])-1)*40;x1=(ord(b[0])-97+1)*40;y1=int(b[1])*40;return x0,y0,x1,y1
out={};vis=[]
for (s,c),reg in REG.items():
    fs=sorted(f for f in os.listdir(f"sm/{s}") if f.startswith(c))
    ims=np.stack([cv2.imread(f"sm/{s}/{f}").astype(np.float32).max(2) for f in fs])
    ims=np.stack([cv2.GaussianBlur(i,(0,0),2) for i in ims])
    bg=np.percentile(ims,20,axis=0)  # lighting mostly stable in these cams
    for i0,r in reg.items():
        for i in (i0,i0+1):
            if i>=len(fs): continue
            x0,y0,x1,y1=cell(r)
            d=ims[i]-bg; d-=np.median(d)
            noise=1.4826*np.median(np.abs(d))+1e-3
            m=np.zeros_like(d,bool); sub=d[y0:y1,x0:x1]>max(5,3*noise); m[y0:y1,x0:x1]=ndi.binary_opening(sub)
            ys,xs=np.where(m)
            if len(xs)<150: continue
            bx=[np.percentile(xs,2),np.percentile(ys,2),np.percentile(xs,98)+1,np.percentile(ys,98)+1]
            if (bx[2]-bx[0])<12 or (bx[3]-bx[1])<12: continue
            out[f"{s}/{fs[i]}"]=[[5,(bx[0]+bx[2])/640,(bx[1]+bx[3])/480,(bx[2]-bx[0])/320,(bx[3]-bx[1])/240]]
            vis.append((s,fs[i],bx,len(xs)))
json.dump(out,open("smoke_labels.json","w"));print(len(out))
W,H,C=320,240,4;rows=(len(vis)+C-1)//C;sh=np.zeros((rows*H,C*W,3),np.uint8)
for k,(s,f,b,n) in enumerate(vis):
    im=np.clip(cv2.imread(f"sm/{s}/{f}").astype(np.float32)*2.5,0,255).astype(np.uint8)
    cv2.rectangle(im,(int(b[0]),int(b[1])),(int(b[2]),int(b[3])),(0,255,0),2);cv2.putText(im,f"{k} {s}{f[:2]} {n}",(4,230),0,0.45,(0,255,255),1)
    sh[(k//C)*H:(k//C+1)*H,(k%C)*W:(k%C+1)*W]=im
cv2.imwrite("refine.jpg",sh,[cv2.IMWRITE_JPEG_QUALITY,85]);print(sh.shape)
