"""Generate an invented demonstration in a new directory, never official output."""
import sqlite3,sys,csv
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from figure_qc import STYLE,COLORS,MARKS,xy,interval,matrix,export
from source_check import audit


def rejects(fn):
    try: fn()
    except (AssertionError,ValueError): return
    raise AssertionError("missed an intentional mismatch")


def main(out):
    out.mkdir(parents=True,exist_ok=False)
    data=[(i+1,g,x,y) for g,a in [("A",[3,6,5,8,9]),("B",[2,3,5,4,6])]
          for i,(x,y) in enumerate(zip([1,2,3,4,5],a))]
    with (out/"data.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow(["id","batch","time","signal"])
        w.writerows(data)
    db=sqlite3.connect(out/"data.db")
    db.execute("CREATE TABLE obs(id INTEGER,batch TEXT,time INTEGER,signal INTEGER, PRIMARY KEY(batch,id))")
    db.executemany("INSERT INTO obs VALUES(?,?,?,?)",data)
    db.commit()
    if not audit(out/"data.db","obs",out/"data.csv")["comparison"]["exact"]: raise ValueError("snapshot")
    fig,axes=plt.subplots(1,2,figsize=(7.05,2.8),layout="constrained",width_ratios=[1.4,1])
    ax,bx=axes
    checks=[]
    for i,g in enumerate(["A","B"]):
        rows=db.execute("SELECT time,signal FROM obs WHERE batch=? ORDER BY id",(g,)).fetchall()
        x,y=zip(*rows)
        label="Batch "+g
        obj=ax.scatter(x,y,facecolors="none" if i==0 else COLORS[i],edgecolors=COLORS[i],marker=MARKS[i],s=80 if i==0 else 24,label=label,lw=1.2)
        expected=np.array([r[2:] for r in data if r[1]==g])
        checks.append(xy(ax,obj,*expected.T,label))
        rejects(lambda: xy(ax,obj,x,np.array(y)+1,label))
    ax.set(xlabel="Time (s)",ylabel="Signal (mV)",xticks=[1,2,3,4,5],ylim=(1,10))
    ax.set_title("A   Individual readings",loc="left",weight="bold",pad=10)
    ax.legend(loc="upper left")
    means=np.array([r[0] for r in db.execute("SELECT avg(signal) FROM obs GROUP BY batch ORDER BY batch")])
    db.close()
    sd=np.array([np.std([r[3] for r in data if r[1]==g],ddof=1) for g in "AB"])
    bars=bx.errorbar([0,1],means,yerr=sd,fmt="o",color="#203D58",capsize=5,lw=1.3)
    bx.set(xticks=[0,1],xticklabels=["Batch A","Batch B"],xlim=(-.55,1.55),ylim=(1,10),ylabel="Signal (mV)")
    bx.set_title("B   Mean and spread",loc="left",weight="bold",pad=10)
    for axis in axes:
        axis.set_axisbelow(True)
        axis.grid(axis="y",color="#DDE4E9",lw=.6)
    c=np.array([6.2,4.0])
    s=np.sqrt([5.7,2.5])
    checks.append(interval(bars,[0,1],c,c-s,c+s))
    rejects(lambda: interval(bars,[0,1],c,c-s/2,c+s/2))
    report=export(fig,out,"demo","Synthetic signals. A: one reading per time and batch. At 3 s both batches measure 5 mV (triangle within ring). B: mean ± one sample SD across the five times per batch, not a confidence interval. No inference.",checks)
    print(report["warnings"],report["files"]["demo.png"])
    plt.close(fig)
    fig,ax=plt.subplots()
    a=np.array([[1,.25],[.25,1]])
    im=ax.imshow(a,vmin=-1,vmax=1,cmap="RdBu_r")
    bar=fig.colorbar(im)
    matrix(im,a,[-1,1],bar)
    rejects(lambda:matrix(im,a,[0,1],bar))
    plt.close(fig)
    fig,ax=plt.subplots()
    line,=ax.plot([1,2,3],[1,np.nan,3],label="gap")
    xy(ax,line,[1,2,3],[1,np.nan,3],"gap","line")
    rejects(lambda:xy(ax,line,[1,2,3],[1,2,3],"gap","line"))
    plt.close(fig)
    print("source, marks, intervals, limits and missing gaps checked")


if __name__=="__main__":
    with mpl.rc_context(STYLE):
        main(Path(sys.argv[1]))


