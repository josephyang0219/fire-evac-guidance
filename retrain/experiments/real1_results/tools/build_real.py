# build real1 sources on PC: real/real1_train, real/real1_val (images resized to 576x320, YOLO labels)
import os,json,shutil
from PIL import Image
R=r"C:\Users\waipj\fire_retrain7\real\raw_20261202"
O=r"C:\Users\waipj\fire_retrain7\real"
SM=json.load(open(os.path.join(O,"smoke_keep.json"),encoding="utf-8"))
SETMAP={"s1":"通煙01 暗 障礙 1F","s2":"通煙02 暗 空 2F 打光","s3":"通煙03 暗 空 2F 打光"}
for sp in ("real1_train","real1_val"):
    shutil.rmtree(os.path.join(O,sp),ignore_errors=True)
    os.makedirs(os.path.join(O,sp,"images"));os.makedirs(os.path.join(O,sp,"labels"))
def put(sp,src_img,lab_lines,stem):
    Image.open(src_img).convert("RGB").resize((576,320),Image.BILINEAR).save(os.path.join(O,sp,"images",stem+".jpg"),quality=92)
    open(os.path.join(O,sp,"labels",stem+".txt"),"w").write("\n".join(lab_lines)+("\n" if lab_lines else ""))
n={"real1_train":0,"real1_val":0}
VAL={"障礙物-11","障礙物-12"}
for k,s in enumerate(sorted(os.listdir(R))):
    p=os.path.join(R,s)
    if not os.path.isdir(p) or s.startswith("通煙"): continue
    sp="real1_val" if s in VAL else "real1_train"
    for f in sorted(os.listdir(os.path.join(p,"images"))):
        st=f[:-4]; lab=[l.strip() for l in open(os.path.join(p,"labels",st+".txt")).read().splitlines() if l.strip()]
        put(sp,os.path.join(p,"images",f),lab,f"set{k:02d}_{st}"); n[sp]+=1
for key,boxes in SM.items():
    s,f=key.split("/")
    lab=[" ".join([str(int(b[0]))]+[f"{v:.5f}" for v in b[1:]]) for b in boxes]
    put("real1_train",os.path.join(R,SETMAP[s],"images",f),lab,f"smk_{s}_{f[:-4]}"); n["real1_train"]+=1
print(n)
