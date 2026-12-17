"""Paper-test betting strategies on past NBA games, last season and this season separately. No orders.
Usage: python nba_history_test.py   (run nba_history_fetch.py first). Profit per 100 contracts, after taker and maker fees.
Buys happen at the next minute's asking price; a resting bid only fills if the price trades through it."""
import json,glob,os,sys,math,statistics as st,collections
H=os.path.join(os.path.dirname(os.path.abspath(__file__)),'data','nba_history');G=[]
F=lambda x:None if x is None else float(x)
for f in sorted(glob.glob(os.path.join(H,'*.json'))):
    g=json.load(open(f));r=[]
    last=None
    for c in g['rows']:
        v=[F(x) for x in c[1:9]]
        if None in v or v[3]<=0 and v[7]>=1: continue
        # a: team A; b: other team. bid/ask o,h,l,c  ; B ask = 1-A bid
        bo,bh,bl,bc,ao,ah,al,ac=v
        r.append((c[0],dict(a=(ao,al,ac,bo,bh,bc,bl),b=(1-bo,1-bh,1-bc,1-ao,1-al,1-ac,1-ah))))  # (ask open, ask low, ask close, bid open, bid high, bid close, bid low)
    g['r']=r;G.append(g)
rd=lambda x:round(x,4);tk=lambda p:.07*p*(1-p);mk=lambda p:.0175*p*(1-p)
oth=dict(a='b',b='a')
class T:  # cash accounting, per contract
    def __init__(s):s.c=0;s.spent=0;s.pos=collections.Counter();s.pairs=0;s.n=0
    def buy(s,t,p,m=False):
        k=p+(mk if m else tk)(p);s.c-=k;s.spent+=k;s.pos[t]+=1;s.n+=1
    def sell(s,t,p):s.c+=p-tk(p);s.pos[t]-=1
    def end(s,g):
        w='a' if g['a_won'] else 'b';s.pairs=min(s.pos['a'],s.pos['b']);s.c+=s.pos[w];return s
def after(g,m):return [i for i,x in enumerate(g['r']) if x[0]>=g['start']+m*60]
ok=lambda p:.01<=p<=.99
def rest(r,i,t,L,j=None):
    """first index >= i where a resting bid L on t fills: ask must trade THROUGH (strict)"""
    for k in range(i,len(r) if j is None else min(j,len(r))):
        if r[k][1][t][1]<L-1e-9:return k
def base(g,L=.47,stop=None,late=None,lock=None,m0=10,gate=None,maxfirst=None,minfirst=None):
    ix=after(g,m0)
    if not ix:return
    i=ix[0];r=g['r']
    if gate:
        i=gate(g,i)
        if i is None:return
    while i<len(r):   # first leg: cheaper side with ask<=.50
        q=min('ab',key=lambda t:r[i][1][t][2])
        if r[i][1][q][2]<=.5:break
        i+=1
    else:return
    if i+1>=len(r):return
    x=T();p=r[i+1][1][q][0]      # execute at next minute's opening ask
    if minfirst and p<minfirst:return
    if p<=L+1e-9:x.buy(q,p);k=i+1
    else:
        k=rest(r,i+1,q,L)
        if k is None:return
        x.buy(q,L,True)
    y=oth[q]
    for j in range(k+1,len(r)):
        z=r[j][1]
        if lock is None:
            if z[y][1]<L-1e-9:x.buy(y,L,True);return x.end(g)
        else:
            a=r[j-1][1][y][2];a2=z[y][0]
            if a+tk(a)+x.spent<=1-lock and a2<=a+.01 and ok(a2):x.buy(y,a2);return x.end(g)
        if stop and p>stop+.05 and r[j-1][1][q][5]<=stop+1e-9 and z[q][3]>0: x.sell(q,z[q][3]);return x.end(g)
        if late and r[j][0]>=g['start']+late*60 and z[q][3]>0: x.sell(q,z[q][3]);return x.end(g)
    return x.end(g)
def cross(n,w):
    def f(g,i):
        r=g['r'];c=0;s=None;t0=r[i][0]
        while i<len(r) and r[i][0]<=t0+w*60:
            z=r[i][1]['a'];m=(z[2]+z[5])/2
            if m!=.5:
                q=m>.5
                if s is not None and q!=s:c+=1
                s=q
            i+=1
        return i if c>=n and i<len(r) else None
    return f
def both(g,L=.47):
    ix=after(g,10);r=g['r'];
    if not ix:return
    i=ix[0]+1;f={}
    for t in 'ab':
        # an ask already <= L at placement fills as taker
        if i<len(r) and r[i][1][t][0]<=L:f[t]=(i,r[i][1][t][0],False)
        else:
            k=rest(r,i,t,L)
            if k is not None:f[t]=(k,L,True)
    if not f:return
    x=T()
    for t,(k,p,m) in f.items():x.buy(t,p,m)
    return x.end(g)
def hold(side,lo,hi,m,maker=False):
    def f(g):
        ix=after(g,m)
        if not ix or ix[0]+1>=len(g['r']):return
        r=g['r'];i=ix[0];t=(max if side=='fav' else min)('ab',key=lambda t:r[i][1][t][2]);p=r[i][1][t][2];p2=r[i+1][1][t][0]
        if not lo<=p<hi or not ok(p2) or p2>p+.02:return
        x=T()
        if maker:
            L=rd(r[i][1][t][5]);k=rest(r,i+1,t,L,i+11)
            if k is None:return
            x.buy(t,L,True)
        else:x.buy(t,p2)
        return x.end(g)
    return f
def dip(pre,to,tp=None,stop=None,latest=110,maker=False):
    """favourite priced >=pre before tip drops to <=to in game: buy it"""
    def f(g):
        r=g['r'];b=[i for i,x in enumerate(r) if x[0]<=g['start']]
        ix=after(g,10)
        if not b or not ix:return
        z=r[b[-1]][1];t=max('ab',key=lambda t:z[t][5])
        if z[t][5]<pre:return
        i=ix[0]
        if maker:
            k=rest(r,i+1,t,to)
            if k is None or r[k][0]>g['start']+latest*60:return
            x=T();x.buy(t,min(to,max(.01,r[k][1][t][0])),True)
        else:
            while i+1<len(r) and r[i][1][t][2]>to:i+=1
            if i+1>=len(r) or r[i][0]>g['start']+latest*60 or not ok(r[i+1][1][t][0]):return
            x=T();x.buy(t,r[i+1][1][t][0]);k=i+1
        c=x.spent
        for j in range(k+1,len(r)):
            v=r[j][1][t]
            if tp and v[4]>tp+1e-9:x.c+=tp-mk(tp);x.pos[t]-=1;return x.end(g)
            if stop and r[j-1][1][t][5]<=stop and v[3]>0:x.sell(t,v[3]);return x.end(g)
        return x.end(g)
    return f
S={
'BASE hedge 47c':base,'BASE hedge 48c':lambda g:base(g,.48),
'a stop 30c':lambda g:base(g,stop=.30),'a stop 25c':lambda g:base(g,stop=.25),'a stop 20c':lambda g:base(g,stop=.20),
'b late exit 125min':lambda g:base(g,late=125),'b late exit 100min':lambda g:base(g,late=100),
'c lock >=1c any price':lambda g:base(g,.5,lock=.01),'c lock >=5c':lambda g:base(g,.5,lock=.05),'c lock >=10c':lambda g:base(g,.5,lock=.10),
'e two resting 47c':both,
'f choppy start x3 then hedge':lambda g:base(g,gate=cross(3,12)),'f choppy x1':lambda g:base(g,gate=cross(1,12)),
'g close games only (first 40-47c)':lambda g:base(g,minfirst=.40),
'h fav at tip 55-70, hold':hold('fav',.55,.70,10),'h fav at tip 70-85, hold':hold('fav',.70,.85,10),'h fav at tip 85+, hold':hold('fav',.85,.99,10),
'i dog at tip 30-45, hold':hold('dog',.30,.45,10),'i dog at tip 15-30, hold':hold('dog',.15,.30,10),
'j fav65 dips to 50, hold':dip(.65,.50),'j fav65 dips to 40, hold':dip(.65,.40),'j fav75 dips to 50, hold':dip(.75,.50),
'j fav65 dips 50, sell 65':dip(.65,.50,tp=.65),'j fav65 dips 40, sell 55':dip(.65,.40,tp=.55),'j fav65 dips 50 resting bid, hold':dip(.65,.50,maker=True),'j fav65 dips 40 resting bid,hold':dip(.65,.40,maker=True),
'k leader 80-95 at 110min, hold':hold('fav',.80,.95,110),'k leader 80-95 at 130min, hold':hold('fav',.80,.95,130),'k leader 60-80 at 110min':hold('fav',.60,.80,110),
'k trailer 5-20 at 110min':hold('dog',.05,.20,110),
'l fav tip 55-70 resting bid':hold('fav',.55,.70,10,True),'l fav tip 70-85 resting':hold('fav',.70,.85,10,True),
}
SPL=1790812800   # 2026-10-01: before = used to look for ideas, after = used to check them
sets=[('LAST SEASON',[g for g in G if g['start']<SPL]),('THIS SEASON',[g for g in G if g['start']>=SPL])]
def stats(gs,f):
    X=[(x.c,x.spent,x.pairs) for g in gs if (x:=f(g))]
    n=len(X)
    if n<2:return n,0,0,0,0,0
    p=[x[0] for x in X];m=st.mean(p);se=st.stdev(p)/math.sqrt(n)
    return n,sum(x[2]>0 for x in X),100*sum(p),100*m,100*se,100*sum(p)/sum(x[1] for x in X)
if __name__=='__main__':
    print([(a,len(b)) for a,b in sets]);print('%-36s'%'per 100 contracts'+''.join('| %-52s'%a for a,_ in sets))
    for n,f in S.items():
        s='%-36s'%n
        for _,gs in sets:
            a=stats(gs,f);s+='| n%5d pair%5d tot$%8.0f avg$%6.2f ±%5.2f ROI%6.1f%%'%(a[0],a[1],a[2],a[3],1.96*a[4],a[5])
        print(s)
