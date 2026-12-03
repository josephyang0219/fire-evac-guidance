# pptxgenjs 寫的類別軸是 multiLvlStrRef；Google Slides 等檢視器會顯示成 1,2,3… → 改成單層 strRef
import zipfile,sys,re,shutil
src=sys.argv[1]; tmp=src+".tmp"; n=0
zin=zipfile.ZipFile(src); zout=zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED)
for it in zin.infolist():
    d=zin.read(it.filename)
    if re.match(r"ppt/charts/chart\d+\.xml$",it.filename):
        x=d.decode("utf-8")
        def rep(m):
            body=m.group(1)
            f=re.search(r"<c:f>.*?</c:f>",body).group(0)
            cnt=re.search(r'<c:ptCount val="\d+"/>',body).group(0)
            pts="".join(re.findall(r'<c:pt idx="\d+"><c:v>.*?</c:v></c:pt>',body))
            return f"<c:strRef>{f}<c:strCache>{cnt}{pts}</c:strCache></c:strRef>"
        x2,k=re.subn(r"<c:multiLvlStrRef>(.*?)</c:multiLvlStrRef>",rep,x,flags=re.S); n+=k
        d=x2.encode("utf-8")
    zout.writestr(it,d)
zout.close(); shutil.move(tmp,src); print("category refs fixed:",n)
