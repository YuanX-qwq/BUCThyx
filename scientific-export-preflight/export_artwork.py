"""Run on a trusted make_figure module. Extend field mappings in a work copy."""
import io, json, math, re, runpy, shutil, subprocess, sys, tempfile, warnings
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib.text import Text
from PIL import Image, ImageChops

ALIASES = {"tif":"tiff", "grey":"l", "gray":"l", "grayscale":"l",
           "greyscale":"l", "lzw":"tiff_lzw", "none":"raw",
           "uncompressed":"raw", "deflate":"tiff_adobe_deflate",
           "zip":"tiff_adobe_deflate", "packbits":"packbits"}
def norm(v):
    s = str(v).strip().lower()
    return ALIASES.get(s, s)

def preview(image):
    im = image.convert("RGB")
    bg = Image.new("RGB", im.size, im.getpixel((0,0)))
    box = ImageChops.difference(im,bg).getbbox()
    return dict(rendered=True, nonblank=bool(box), ink_bbox_px=box,
                preview_px=im.size, edge_clear=bool(box and min(box[0],box[1],
                im.width-box[2],im.height-box[3])>0))

def mpl_strokes(path):
    """Conservative fallback for a single Matplotlib PDF content stream."""
    import zlib
    data=path.read_bytes()
    refs=re.findall(rb"/Contents\s+(\d+) 0 R",data)
    if len(refs)!=1: return None
    match=re.search(rb"(?m)^"+refs[0]+rb" 0 obj\s*<<(.*?)>>\s*stream\r?\n",data,re.S)
    if not match: return None
    stream=data[match.end():].split(b"endstream")[0]
    if b"FlateDecode" in match[1]: stream=zlib.decompress(stream)
    text=stream.decode("latin1")
    text=re.sub(r"\bBT\b.*?\bET\b","",text,flags=re.S)
    stack=[]; widths=[]; width=1.; scale=1.; args=[]
    for op in text.split():
        try:
            args.append(float(op)); continue
        except ValueError: pass
        if op=="q": stack.append((width,scale))
        elif op=="Q":
            if not stack: return None
            width,scale=stack.pop()
        elif op=="w" and args: width=args[-1]
        elif op=="cm":
            if len(args)<6: return None
            a,b,c,d=args[-6:-2]
            scale=scale*math.hypot(a,b) if scale is not None and abs(a*d-b*c)>0 and abs(a*c+b*d)<1e-7 and abs(a*a+b*b-c*c-d*d)<1e-7 else None
        elif op in ("S","s","B","B*","b","b*"):
            if scale is None: return None
            widths.append(width*scale)
        args=[]
    return min(widths,default=None) if not stack else None

def inspect(path, fmt):
    m = dict(file_name=path.name, file_size_bytes=path.stat().st_size)
    if fmt=="tiff":
        with Image.open(path) as im:
            im.load()
            t=im.tag_v2
            scale={2:1,3:2.54}.get(t.get(296))
            m.update(format=im.format, color_mode=im.mode, compression=im.info.get("compression"),
                     width_px=im.width,height_px=im.height,bits_per_sample=t.get(258),
                     photometric=t.get(262),resolution_unit=t.get(296),
                     transparency="A" in im.getbands(),frames=im.n_frames,**preview(im))
            if scale and t.get(282) and t.get(283):
                x,y=float(t[282])*scale,float(t[283])*scale
                m.update(dpi=x,dpi_y=y,width_mm=25.4*im.width/x,height_mm=25.4*im.height/y)
    elif fmt=="pdf":
        try:
            import fitz
        except ImportError:
            def tool(*args):
                return subprocess.check_output([*args,str(path)],timeout=60).decode(errors="replace")
            m["min_linewidth_pt"]=mpl_strokes(path)
            info=tool("pdfinfo")
            dims=re.search(r"Page size:\s+([.0-9]+) x ([.0-9]+) pts",info)
            fonts=tool("pdffonts").splitlines()[2:]
            m.update(format="PDF" if path.read_bytes().startswith(b"%PDF-") else None,
                     width_mm=float(dims[1])*25.4/72,height_mm=float(dims[2])*25.4/72,
                     fonts=fonts,fonts_embedded=bool(fonts) and all(f.split()[-5]=="yes" for f in fonts),
                     type3=any("Type 3" in f for f in fonts))
            with tempfile.TemporaryDirectory() as tmp:
                prefix=str(Path(tmp)/"render")
                subprocess.run(["pdftoppm","-singlefile","-r","144","-png",str(path),prefix],check=True,timeout=60)
                with Image.open(prefix+".png") as im: m.update(preview(im))
                if shutil.which("pdftocairo"):
                    subprocess.run(["pdftocairo","-svg",str(path),prefix+".svg"],check=True,timeout=60)
                    svg=Path(prefix+".svg").read_text(encoding="utf-8")
                    widths=re.findall(r"stroke-width:\s*([.0-9]+)",svg)
                    m.update(vector=bool(widths),svg_stroke_widths=sorted(set(map(float,widths))),
                             stroke_note="SVG user units; confirm transform before comparing points")
            return m
        with fitz.open(path) as doc:
            page=doc[0]
            fonts=page.get_fonts(full=True)
            drawings=page.get_drawings()
            widths=[d["width"] for d in drawings if d.get("type") in ("s","fs") and d.get("width") is not None]
            pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
            m.update(format="PDF" if doc.is_pdf else None,pages=len(doc),
                     width_mm=page.rect.width*25.4/72,height_mm=page.rect.height*25.4/72,
                     fonts=[f[3] for f in fonts],font_types=[f[2] for f in fonts],
                     fonts_embedded=bool(fonts) and all(f[0]>0 and bool(doc.extract_font(f[0])[3]) for f in fonts),
                     type3=any("Type3" in f[2] for f in fonts),
                     vector=bool(drawings),paths=len(drawings),min_linewidth_pt=min(widths,default=None),
                     text_chars=len(page.get_text().strip()),
                     images=[{k:i[k] for k in ("width","height","bbox","cs-name") if k in i}
                             for i in page.get_image_info()],
                     **preview(Image.frombytes("RGB",(pix.width,pix.height),pix.samples)))
    else:
        raw=path.read_bytes().decode("latin1").replace("\r\n","\n")
        if not re.match(r"%!PS-Adobe-.*EPSF-",raw): raise ValueError("Invalid EPS")
        def bbox(tag):
            hit=re.search(r"(?m)^%%"+tag+r":\s*([-+.\d ]+)$",raw)
            return list(map(float,hit[1].split())) if hit else None
        b=bbox("HiResBoundingBox") or bbox("BoundingBox")
        codes=raw.split("%%EndProlog")[-1]
        types=re.findall(r"/FontType\s+(\d+)",re.sub(r"/FontType 3 def\s+/TrueState","",raw))
        m["type3_fallback"]="/TrueState" in raw
        widths=re.findall(r"(?m)^\s*([\d.]+)\s+setlinewidth\b",codes)
        m.update(format="EPS",bbox=b,integer_bbox=bbox("BoundingBox"),
                 width_mm=(b[2]-b[0])*25.4/72,height_mm=(b[3]-b[1])*25.4/72,
                 font_types=types,type3="3" in types, font_programs=raw.count("/sfnts"),
                 vector=bool(re.search(r"(?m)^\s*[-.\d]+\s+[-.\d]+\s+l\s*$",codes)),
                 min_linewidth_pt=min(map(float,widths),default=None))
        gs=shutil.which("gs") or shutil.which("gswin64c") or shutil.which("rungs")
        if gs:
            with tempfile.TemporaryDirectory() as tmp:
                png=Path(tmp)/"check.png"
                subprocess.run([gs,"-q","-dSAFER","-dBATCH","-dNOPAUSE","-dEPSCrop",
                    "-sDEVICE=png16m","-r144","-sOutputFile="+str(png),str(path)],check=True,timeout=90)
                with Image.open(png) as im: m.update(preview(im))
    return m

def main(req, source, out):
    c=json.loads(Path(req).read_text(encoding="utf-8-sig"))
    out=Path(out); out.mkdir(exist_ok=True,parents=True)
    name=c["file_name"]
    if Path(name).name!=name: raise ValueError("file_name must be a basename")
    dst=out/name
    fmt=norm(c.get("format",dst.suffix[1:]))
    if fmt not in ("tiff","pdf","eps"): raise ValueError(fmt)
    dpi=float(c.get("dpi",c.get("resolution_dpi",300)))
    sys.path.insert(0,str(Path(source).resolve().parent))
    fig=runpy.run_path(source)["make_figure"]()
    w,h=fig.get_size_inches()
    W=c.get("width_mm"); H=c.get("height_mm")
    w,h=(W/25.4 if W else w*(H/25.4/h if H else 1)),(H/25.4 if H else h*(W/25.4/w if W else 1))
    if fmt=="tiff": w,h=[(round(v*dpi)+1e-6)/dpi for v in (w,h)]
    fig.set_size_inches(w,h,forward=True)
    mpl.rcParams.update({"pdf.fonttype":42,"ps.fonttype":42,"savefig.bbox":None,
                         "pdf.use14corefonts":False,"ps.useafm":False,"savefig.transparent":False})
    floor=c.get("min_linewidth_pt",c.get("min_line_width_pt",0))
    for a in fig.findobj():
        if isinstance(a,Text) and a.get_text():
            if c.get("font_family"): a.set_fontfamily(c["font_family"])
            if c.get("min_font_size_pt"): a.set_fontsize(max(a.get_fontsize(),c["min_font_size_pt"]))
        if floor and hasattr(a,"get_linewidth") and hasattr(a,"set_linewidth"):
            lw=a.get_linewidth()
            if isinstance(lw,(int,float)) and 0<lw<floor: a.set_linewidth(floor)
            elif hasattr(lw,"__iter__"): a.set_linewidth([max(x,floor) if x>0 else x for x in lw])
        if floor and hasattr(a,"get_markeredgewidth") and a.get_markeredgewidth():
            a.set_markeredgewidth(max(floor,a.get_markeredgewidth()))
    if floor:
        mpl.rcParams["xtick.major.width"]=max(mpl.rcParams["xtick.major.width"],floor)
        mpl.rcParams["ytick.major.width"]=max(mpl.rcParams["ytick.major.width"],floor)
        for ax in fig.axes:
            for axis in (ax.xaxis,ax.yaxis):
                for t in axis.get_major_ticks()+axis.get_minor_ticks():
                    for line in (t.tick1line,t.tick2line):
                        if line.get_markeredgewidth(): line.set_markeredgewidth(max(floor,line.get_markeredgewidth()))
    fig.canvas.draw()
    def overflow():
        r=fig.canvas.get_renderer()
        unused=set()
        for ax in fig.axes:
            for axis in (ax.xaxis,ax.yaxis):
                ticks=axis.get_major_ticks()+axis.get_minor_ticks()
                unused.update({x for t in ticks for x in (t.label1,t.label2)}
                              - {x for t in axis._update_ticks() for x in (t.label1,t.label2)})
        return [a.get_text() for a in fig.findobj(Text)
                if a not in unused and a.get_visible() and a.get_text().strip()
                and not all(fig.bbox.contains(*point) for point in a.get_window_extent(r).get_points())]
    if overflow() and not fig.get_layout_engine():
        fig.tight_layout(pad=1.1); fig.canvas.draw()
    clipped=overflow()
    opts=dict(dpi=dpi,bbox_inches=None)
    if fmt=="tiff":
        buf=io.BytesIO()
        mode=norm(c.get("color_mode",c.get("color_space","RGB"))).upper()
        fig.savefig(buf,format="png",transparent=mode=="RGBA",**opts)
        buf.seek(0)
        with Image.open(buf) as im:
            if mode!="RGBA":
                paper=Image.new("RGBA",im.size,"white")
                paper.alpha_composite(im.convert("RGBA"))
                im=paper.convert("RGB")
            im.convert(mode).save(dst,format="TIFF",compression=norm(c.get("compression","lzw")),dpi=(dpi,dpi))
    else:
        fig.savefig(dst,format=fmt,**opts)
    m=inspect(dst,fmt)
    checks={}
    def record(key,required,value,passed):
        checks[key]={"required":required,"measured":value,"pass":bool(passed)}
    record("format",fmt,m["format"],norm(m["format"])==fmt)
    for k,v in c.items():
        key={"resolution_dpi":"dpi","color_space":"color_mode","min_line_width_pt":"min_linewidth_pt",
             "embed_fonts":"fonts_embedded","preserve_vector":"vector","max_file_size_bytes":"file_size_bytes",
             "max_file_size_mb":"file_size_bytes","max_file_size_kb":"file_size_bytes"}.get(k,k)
        x=m.get(key)
        ok=x is not None and norm(x)==norm(v)
        if x is not None:
            if key in ("width_mm","height_mm"):
                ok=abs(x-v)<=c.get("tolerance_mm",12.7/dpi+1e-5 if fmt=="tiff" else .01)
            elif key=="dpi": ok=max(abs(x-v),abs(m["dpi_y"]-v))<.01
            elif k.startswith("max_file_size"):
                x=x/{"max_file_size_mb":1e6,"max_file_size_kb":1e3}.get(k,1)
                ok=x<=v
            elif key=="min_linewidth_pt": ok=x>=v-1e-6
        if k!="tolerance_mm": record(k,v,x,ok)
    for k in ("rendered","nonblank","edge_clear"):
        if k not in checks: record(k,True,m.get(k),m.get(k) is True)
    record("source_text_overflow",[],clipped,not clipped)
    return m,checks

if __name__=="__main__":
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("default")
        metrics,checks=main(*sys.argv[1:])
    notes=sorted(set(str(w.message) for w in caught))
    alerts=[s for s in notes if re.search("glyph|transparen|tight layout|collapsed",s,re.I)]
    checks["render_warnings"]={"required":[],"measured":alerts,"pass":not alerts}
    report=dict(file_name=metrics["file_name"],checks=checks,measurements=metrics,
                warnings=notes,all_pass=all(t["pass"] for t in checks.values()))
    (Path(sys.argv[3])/"preflight.json").write_text(json.dumps(report,ensure_ascii=False,
        allow_nan=False,indent=2),encoding="utf-8")
    print([k for k,t in checks.items() if not t["pass"]])
