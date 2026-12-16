"""Synthetic invariants, not official cases."""
import sqlite3,tempfile,json
from pathlib import Path
import numpy as np
from scipy import stats
from analysis_core import contrast,describe,association,omnibus,holm,bootstrap
from source_check import audit

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    db=sqlite3.connect(p/"demo.db")
    db.execute('CREATE TABLE samples (id TEXT, arm TEXT, value INTEGER)')
    db.executemany("INSERT INTO samples VALUES (?,?,?)",
                   [(str(i),"AB"[i//3],v) for i,v in enumerate([1,2,3,3,4,5])])
    db.commit()
    groups={label:[r[0] for r in db.execute("select value from samples where arm=? order by id",(label,))]
            for label in "AB"}
    db.close()
    f=p/"raw.csv"
    f.write_text("id,arm,value\n0,A,1\n1,A,2\n2,A,3\n3,B,3\n4,B,4\n5,B,5\n")
    assert audit(p/"demo.db","samples",f)["comparison"]["exact"]
    f.write_text(f.read_text().replace("5,B,5","4,B,4"))
    bad=audit(p/"demo.db","samples",f)["comparison"]
    assert bad["sql_only"]==bad["snapshot_only"]==1 and not bad["exact"]
a,b=groups.values()
r=contrast(a,b)
np.testing.assert_allclose([r["first_minus_second"],r["df"],r["t"],r["cohen_d"]],[-2,4,-np.sqrt(6),-2])
np.testing.assert_allclose(r["ci"],stats.ttest_ind(a,b,equal_var=False).confidence_interval())
assert r["ci"][0]<0<r["ci"][1] and r["p"]>.05
print("two groups",r)
w=omnibus(groups)
np.testing.assert_allclose([w["F"],w["p"]],[r["t"]**2,r["p"]])
groups["C"]=[1,7,10,12]
g=omnibus(groups,"pooled")
np.testing.assert_allclose(g["F"],stats.f_oneway(*groups.values()).statistic)
assert len(g["pairwise_welch"])==3
np.testing.assert_allclose(holm([.03,.01,.02]),[.04,.03,.04])
np.testing.assert_allclose(contrast([3,6,9],[2,4,6],"paired")["dz"],2)
np.testing.assert_allclose(association([1,2,3,4],[2,4,6,8])["slope"],2)
assert describe([1])["sd"] is None
for x,y in [([1],[2]),([1,1],[2,2]),([1,np.nan],[2,3])]:
    try: contrast(x,y)
    except ValueError: pass
    else: raise AssertionError("bad input")
fx=lambda x,y: x.mean()-y.mean()
boot=bootstrap([a,b],fx,B=500)
assert boot==bootstrap([a,b],fx,B=500)
json.dumps([r,w,g,boot],allow_nan=False)
print("SQL, contrasts, Holm, association, bootstrap, failure tests passed")

