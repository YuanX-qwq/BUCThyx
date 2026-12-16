"""Small, explicit statistical primitives. Pass audited finite observations only."""
import itertools, math
import numpy as np
from scipy import stats as st
from scipy.special import gammaln


def vector(x,n=1):
    a=np.asarray(x,dtype=float)
    if a.ndim!=1 or len(a)<n or not np.isfinite(a).all():
        raise ValueError("need finite one-dimensional observations, n >= "+str(n))
    return a


def describe(x,alpha=.05):
    a=vector(x)
    n=len(a)
    q=np.quantile(a,[0,.25,.5,.75,1],method="linear")
    iqr=q[3]-q[1]
    out=dict(n=n,mean=a.mean(),min=q[0],q1=q[1],median=q[2],q3=q[3],max=q[4],
             iqr=iqr,sd=None,se=None,mean_ci=None,shapiro=None,
             iqr_flags=int(np.sum((a<q[1]-1.5*iqr)|(a>q[3]+1.5*iqr))))
    if n>1:
        sd=a.std(ddof=1)
        out.update(sd=sd,se=sd/math.sqrt(n))
        if sd>0:
            out["mean_ci"]=list(st.t.interval(1-alpha,n-1,loc=a.mean(),scale=out["se"]))
    if 3<=n<=5000 and q[0]!=q[4]:
        w,p=st.shapiro(a)
        out["shapiro"]=dict(W=w,p=p)
    if n>=3 and q[0]!=q[4]: out["skew"]=st.skew(a,bias=False)
    return out


def holm(ps):
    p=vector(ps)
    if np.any((p<0)|(p>1)): raise ValueError("invalid p")
    order=np.argsort(p)
    result=np.empty_like(p)
    result[order]=np.minimum(1,np.maximum.accumulate(p[order]*np.arange(len(p),0,-1)))
    return result.tolist()


def contrast(a,b,kind="welch",alpha=.05):
    """Two-sided. Difference is first minus second, paired inputs already ID-aligned."""
    a,b=vector(a,2),vector(b,2)
    n,m=len(a),len(b)
    if not 0<alpha<1: raise ValueError("invalid alpha")
    diff=a.mean()-b.mean()
    if kind=="paired":
        if n!=m: raise ValueError("unmatched")
        delta=a-b
        diff=delta.mean()
        df=n-1
        scale=delta.std(ddof=1)
        se=scale/math.sqrt(n)
    elif kind in ("welch","pooled"):
        v,w=a.var(ddof=1),b.var(ddof=1)
        scale=math.sqrt(((n-1)*v+(m-1)*w)/(n+m-2))
        if kind=="pooled":
            df=n+m-2
            se=scale*math.sqrt(1/n+1/m)
        else:
            x,y=v/n,w/m
            if not x+y: raise ValueError("zero standard error")
            se=math.sqrt(x+y)
            df=(x+y)**2/(x*x/(n-1)+y*y/(m-1))
    else: raise ValueError("unknown test")
    if not se or not np.isfinite(se): raise ValueError("invalid standard error")
    t=diff/se
    p=2*st.t.sf(abs(t),df)
    hw=st.t.isf(alpha/2,df)*se
    ref=st.ttest_rel(a,b) if kind=="paired" else st.ttest_ind(a,b,equal_var=kind=="pooled")
    np.testing.assert_allclose([t,p,df],[ref.statistic,ref.pvalue,ref.df],rtol=1e-8,atol=1e-12)
    out=dict(method=kind,n_first=n,n_second=m,first_minus_second=diff,se=se,t=t,df=df,p=p,
             ci=[diff-hw,diff+hw],level=1-alpha,scale=scale)
    if kind=="paired": out.update(dz=diff/scale,difference_summary=describe(delta,alpha))
    else:
        k=n+m-2
        j=math.exp(gammaln(k/2)-.5*math.log(k/2)-gammaln((k-1)/2))
        out.update(cohen_d=diff/scale,hedges_g=j*diff/scale)
    return out


def omnibus(groups,kind="welch",alpha=.05):
    labels=list(groups)
    a=[vector(groups[k],2) for k in labels]
    k=len(a)
    if k<2: raise ValueError("need groups")
    n=np.array(list(map(len,a)),float)
    mu=np.array([v.mean() for v in a])
    var=np.array([v.var(ddof=1) for v in a])
    if not np.all(var>0): raise ValueError("degenerate group: inspect before inference")
    between=np.sum(n*(mu-np.average(mu,weights=n))**2)
    within=np.sum((n-1)*var)
    df1=k-1
    df2=n.sum()-k
    eta=between/(between+within)
    if kind=="pooled":
        f=between/df1/(within/df2)
        np.testing.assert_allclose(f,st.f_oneway(*a).statistic,atol=1e-11)
    elif kind=="welch":
        w=n/var
        z=np.sum((1-w/w.sum())**2/(n-1))
        df2=(k*k-1)/(3*z)
        f=np.sum(w*(mu-np.average(mu,weights=w))**2)/df1/(1+2*(k-2)*z/(k*k-1))
    else: raise ValueError(kind)
    dev=[np.abs(v-np.median(v)) for v in a]
    lev=None
    if any(np.ptp(d)>0 for d in dev):
        statistic,p=st.levene(*a,center="median")
        lev=dict(F=statistic,p=p)
    pairs=[]
    for i,j in itertools.combinations(range(k),2):
        r=contrast(a[i],a[j],"welch",alpha)
        r.update(first=labels[i],second=labels[j])
        pairs.append(r)
    for r,adj in zip(pairs,holm([r["p"] for r in pairs])):
        r["p_holm"]=adj
        h=st.t.isf(alpha/(2*len(pairs)),r["df"])*r["se"]
        r["ci_bonferroni"]=[r["first_minus_second"]+s*h for s in (-1,1)]
    return dict(method=kind,F=f,df1=df1,df2=df2,p=st.f.sf(f,df1,df2),
                descriptive_eta2=eta,ss_between=between,ss_within=within,
                brown_forsythe=lev,groups={k:describe(v,alpha) for k,v in zip(labels,a)},
                pairwise_welch=pairs)


def association(x,y,alpha=.05):
    x,y=vector(x,4),vector(y,4)
    if len(x)!=len(y) or min(np.ptp(x),np.ptp(y))==0: raise ValueError("check pairs and variance")
    r=st.pearsonr(x,y)
    slope=st.linregress(x,y)
    rho,p=st.spearmanr(x,y)
    h=st.t.isf(alpha/2,len(x)-2)*slope.stderr
    return dict(n=len(x),df=len(x)-2,pearson=r.statistic,p=r.pvalue,
                fisher_ci=list(r.confidence_interval(1-alpha)),spearman=rho,p_rank_asymptotic=p,
                slope=slope.slope,slope_ci=[slope.slope-h,slope.slope+h],
                intercept=slope.intercept,r_squared=r.statistic**2)


def bootstrap(groups,estimator,paired=False,B=5000,seed=314159,alpha=.05):
    """Percentile CI, independent rows within strata or aligned complete pairs."""
    a=[vector(g,2) for g in groups]
    if paired and len(set(map(len,a)))!=1: raise ValueError("unaligned")
    rng=np.random.default_rng(seed)
    vals=[]
    for _ in range(B):
        ix=rng.integers(len(a[0]),size=len(a[0]))
        samples=[g[ix] if paired or i==0 else rng.choice(g,size=len(g)) for i,g in enumerate(a)]
        vals.append(estimator(*samples))
    return dict(estimate=estimator(*a),ci=np.quantile(vector(vals),[alpha/2,1-alpha/2]).tolist(),
                B=B,seed=seed,paired=paired,level=1-alpha)

