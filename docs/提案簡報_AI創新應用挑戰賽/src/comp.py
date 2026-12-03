import json,numpy as np
from PIL import Image,ImageDraw,ImageFont
U="/mnt/user-data/uploads/yolo_synth/_review/ppt/"
D={m:json.load(open(f"/mnt/user-data/uploads/yolo_synth/_review/smoke_eval/det_{m}.json")) for m in ("v6","real1")}
KEYS={"val0":"障礙物-12/1E_436C_1796196806815.jpg","val1":"障礙物-12/1S_336D_1796196800342.jpg","val2":"障礙物-11/1N_333A_1796196539808.jpg","val3":"障礙物-11/1W_436B_1796196548435.jpg",
      "smoke_2S_57":"通煙03 暗 空 2F 打光/2S_404B_1796205711087.jpg","smoke_2E_78":"通煙03 暗 空 2F 打光/2E_0280_1796205775097.jpg","smoke_2E_3":"通煙03 暗 空 2F 打光/2E_0280_1796205548546.jpg","smoke_2S_60":"通煙03 暗 空 2F 打光/2S_404B_1796205720180.jpg"}
NM=["櫃子","紙箱","桌椅","瓦礫","閘門","煙","人偶"]
COL=[(255,176,32),(255,120,40),(80,220,120),(190,120,255),(80,160,255),(255,255,255),(255,80,140)]
F=ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",34)
def draw(name,mode,gain=1.8,out=None,W=960):
    im=Image.open(U+name+".jpg").convert("RGB")
    a=np.asarray(im).astype(np.float32)*gain; im=Image.fromarray(np.clip(a,0,255).astype(np.uint8)).resize((W,W*3//4),Image.LANCZOS)
    g=ImageDraw.Draw(im); w,h=im.size
    if mode=="gt":
        boxes=[]
        for l in open(U+name+".txt"):
            c,cx,cy,bw,bh=l.split(); c=int(c); cx,cy,bw,bh=map(float,(cx,cy,bw,bh))
            boxes.append((c,None,cx-bw/2,cy-bh/2,cx+bw/2,cy+bh/2))
    else:
        boxes=[(x[0],x[1],x[2],x[3],x[4],x[5]) for x in D[mode][KEYS[name]] if x[1]>=0.4]
    for c,cf,x0,y0,x1,y1 in boxes:
        g.rectangle([x0*w,y0*h,x1*w,y1*h],outline=COL[c],width=6)
        t=NM[c]+(f" {cf:.2f}" if cf else "")
        tw=g.textlength(t,font=F); ty=max(0,y0*h-44)
        g.rectangle([x0*w,ty,x0*w+tw+10,ty+44],fill=COL[c]); g.text((x0*w+5,ty+1),t,font=F,fill=(0,0,0))
    im.save(out or f"{name}_{mode}.jpg",quality=88)
    return len(boxes)
for v in ("val0","val1","val2","val3"):
    print(v,[draw(v,m) for m in ("gt","v6","real1")])
for s in ("smoke_2S_57","smoke_2E_78","smoke_2E_3","smoke_2S_60"):
    print(s,[draw(s,m,gain=2.2) for m in ("v6","real1")])
