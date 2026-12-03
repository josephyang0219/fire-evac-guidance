import zipfile,sys,re,shutil
src=sys.argv[1]; tmp=src+".tmp"
T=('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
   '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
   '<p:transition xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" spd="slow" p14:dur="900"><p159:morph option="byObject"/></p:transition>'
   '</mc:Choice><mc:Fallback><p:transition spd="slow"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>')
zin=zipfile.ZipFile(src); zout=zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED)
n=0
for it in zin.infolist():
    d=zin.read(it.filename)
    if re.match(r"ppt/slides/slide\d+\.xml$",it.filename) and it.filename!="ppt/slides/slide1.xml":
        x=d.decode("utf-8")
        if "<p:transition" not in x:
            if "<p:timing" in x: x=x.replace("<p:timing",T+"<p:timing",1)
            else: x=x.replace("</p:sld>",T+"</p:sld>",1)
            n+=1
        d=x.encode("utf-8")
    zout.writestr(it,d)
zout.close(); shutil.move(tmp,src); print("morph on",n,"slides")
