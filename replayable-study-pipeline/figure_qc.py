"""Reusable Matplotlib checks. Supply independently prepared source arrays."""
import hashlib,json,warnings
from pathlib import Path
import numpy as np
import matplotlib as mpl
from matplotlib.text import Text
from PIL import Image

STYLE={"pdf.fonttype":42,"ps.fonttype":42,"svg.fonttype":"none",
       "font.size":9,"axes.titlesize":10,"axes.labelsize":9,"axes.linewidth":.75,
       "xtick.labelsize":8,"ytick.labelsize":8,"legend.fontsize":8,
       "legend.frameon":False,"axes.spines.top":False,"axes.spines.right":False,
       "axes.edgecolor":"#475569","text.color":"#172536","axes.labelcolor":"#172536",
       "savefig.bbox":None,"savefig.facecolor":"white"}
COLORS=["#006BA4","#C45100","#00856A","#835796","#4E5964","#A13F66"]
MARKS=["o","^","s","D","P","X"]


def require(test,message):
    if not test: raise ValueError(message)


def same(actual,expected):
    a,b=np.ma.asarray(actual,dtype=float),np.ma.asarray(expected,dtype=float)
    require(a.shape==b.shape,"mark count or shape mismatch")
    np.testing.assert_allclose(a.filled(np.nan),b.filled(np.nan),rtol=1e-10,atol=1e-12,equal_nan=True)


def xy(ax,artist,x,y,series,kind="scatter"):
    expect=np.column_stack((x,y)).astype(float)
    require(len(expect)>0 and not np.isinf(expect).any(),"empty/infinite coordinates")
    require(artist.axes is ax and artist.get_visible() and artist.get_label()==series,"series mismatch")
    if kind=="scatter":
        require(np.isfinite(expect).all(),"filter scatter pairs and log exclusions")
        same(artist.get_offsets(),expect)
    elif kind=="line": same(artist.get_xydata(),expect)
    else: raise ValueError(kind)
    visible=np.isfinite(expect).all(axis=1)
    require(visible.any(),"no complete points")
    for j,limits in enumerate([ax.get_xlim(),ax.get_ylim()]):
        lo,hi=sorted(limits)
        require(np.all((expect[visible,j]>=lo)&(expect[visible,j]<=hi)),"clipped series")
    return dict(series=series,kind=kind,n=int(visible.sum()),gaps=int((~visible).sum()))


def interval(container,x,center,lower,upper):
    """Vertical errorbar, all endpoints present, one collection."""
    x,c,l,h=[np.asarray(v,float) for v in (x,center,lower,upper)]
    require(all(np.isfinite(v).all() for v in (x,c,l,h)),"non-finite interval")
    require(np.all((l<=c)&(c<=h)),"reversed interval")
    line,caps,bars=container.lines
    require(len(bars)==1 and line is not None,"expected vertical error bars with centers")
    same(line.get_xydata(),np.column_stack((x,c)))
    same(bars[0].get_segments(),np.stack([np.column_stack((x,l)),np.column_stack((x,h))],axis=1))
    lo,hi=sorted(line.axes.get_ylim())
    require(np.min(l)>=lo and np.max(h)<=hi,"clipped interval")
    return dict(kind="interval",n=len(x),lower=l.tolist(),upper=h.tolist())


def matrix(image,values,limits,bar):
    same(image.get_array(),values)
    same(image.get_clim(),limits)
    require(bar.mappable is image,"colorbar bound to wrong matrix")
    same([bar.vmin,bar.vmax],limits)
    return dict(kind="matrix",limits=list(limits),cmap=image.get_cmap().name)


def export(fig,folder,stem,caption,checks,dpi=300,formats=("png","pdf")):
    require(dpi>=300 and bool(caption.strip()) and bool(checks),"need 300+ dpi, caption and evidence")
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    report=dict(checks=checks,axes=[],files={},warnings=[],width_mm=fig.get_figwidth()*25.4,
                height_mm=fig.get_figheight()*25.4,matplotlib=mpl.__version__,numpy=np.__version__)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer()
        for ax in fig.axes:
            leg=ax.get_legend()
            report["axes"].append(dict(x=ax.get_xlabel(),y=ax.get_ylabel(),title=ax.get_title(),
               xlim=list(ax.get_xlim()),ylim=list(ax.get_ylim()),xscale=ax.get_xscale(),yscale=ax.get_yscale(),
               xticks=[t.get_text() for t in ax.get_xticklabels()],
               yticks=[t.get_text() for t in ax.get_yticklabels()],
               legend=[t.get_text() for t in leg.get_texts()] if leg else []))
            box=ax.get_tightbbox(renderer)
            if box and not all(fig.bbox.contains(*p) for p in box.get_points()):
                report["warnings"].append("check canvas bounds: "+ax.get_title())
        font_sizes=[t.get_fontsize() for t in fig.findobj(Text) if t.get_visible() and t.get_text()]
        report["smallest_text_pt"]=min(font_sizes,default=None)
        for fmt in formats:
            path=folder/(stem+"."+fmt)
            fig.savefig(path,format=fmt,dpi=dpi,bbox_inches=None)
            raw=path.read_bytes()
            entry=dict(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            if fmt=="png":
                with Image.open(path) as im:
                    im.load()
                    require(im.format=="PNG" and im.convert("L").getextrema()[0]!=im.convert("L").getextrema()[1],"bad PNG")
                    require(max(abs(v-dpi) for v in im.info["dpi"])<.1,"DPI mismatch")
                    same_size=np.max(np.abs(np.asarray(im.size)-fig.get_size_inches()*dpi))<=1
                    require(same_size,"unexpected crop")
                    entry.update(pixels=im.size,dpi=im.info["dpi"])
            elif fmt=="pdf":
                require(raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF"),"bad PDF envelope")
                entry.update(fontfile2_marker=b"/FontFile2" in raw)
            report["files"][path.name]=entry
    report["warnings"]+=sorted(set(str(w.message) for w in caught if not issubclass(w.category,DeprecationWarning)))
    (folder/(stem+".txt")).write_text(caption+"\n",encoding="utf-8")
    (folder/(stem+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    return report

