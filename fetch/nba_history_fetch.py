"""Download minute-by-minute Kalshi prices for every settled NBA game (public data, no login) into trader-bot-data/past_games/nba_history_1min.
Usage: python nba_history_fetch.py   Takes several minutes; run again to add new games."""
import sys,json,os,time,threading,urllib.request,urllib.parse,urllib.error,datetime as dt
from concurrent.futures import ThreadPoolExecutor
HERE=os.path.dirname(os.path.abspath(__file__));sys.path.insert(0,os.path.join(HERE,'..'))
from common import folder
OUT=folder('past_games','nba_history_1min')
from common import CTX,UA
K='https://api.elections.kalshi.com/trade-api/v2';lk=threading.Lock();nxt=[0.]
T=set('ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS'.split())
def get(p,**q):
    for i in range(7):
        with lk: s=max(time.time(),nxt[0]);nxt[0]=s+.13
        time.sleep(max(0,s-time.time()))
        try:
            with urllib.request.urlopen(urllib.request.Request(K+p+'?'+urllib.parse.urlencode(q),headers={'User-Agent':UA}),timeout=30,context=CTX) as r:return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code==404:return {}
        except Exception:pass
        time.sleep(2**i)
    return None
def allm(p,**q):
    c='';o=[]
    while 1:
        d=get(p,series_ticker='KXNBAGAME',limit=1000,**q,**({'cursor':c} if c else {}));o+=d.get('markets',[]);c=d.get('cursor')
        if not c or not d.get('markets'):return o
ep=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
ev={}
for src,l in(('H',allm('/historical/markets')),('L',allm('/markets',status='settled'))):
    for m in l: ev.setdefault(m['event_ticker'],{})[m['ticker'].rsplit('-',1)[1]]=(src,m)
def one(x):
    e,ms=x
    if len(ms)!=2 or not set(ms)<=T:return 'notnba'
    f=os.path.join(OUT,e+'.json')
    if os.path.exists(f):return 'ok'
    a,b=sorted(ms);src,m=ms[a];st=ep(m['expected_expiration_time'])-3*3600;en=ep(m['close_time'])
    if {ms[a][1]['result'],ms[b][1]['result']}!={'yes','no'}:return 'noresult'
    if not 6000<en-st<5*3600:return 'oddtime'
    p=f"/historical/markets/{m['ticker']}/candlesticks" if src=='H' else f"/series/KXNBAGAME/markets/{m['ticker']}/candlesticks"
    d=get(p,start_ts=int(st-3600),end_ts=int(en),period_interval=1)
    cs=(d or {}).get('candlesticks') or []
    if len(cs)<60:return 'nocandles'
    g=lambda o,k:o.get(k+'_dollars',o.get(k))
    rows=[[c['end_period_ts']]+[g(c[s],k) for s in('yes_bid','yes_ask') for k in('open','high','low','close')]+[c.get('volume_fp',c.get('volume'))] for c in cs]
    json.dump(dict(e=e,a=a,b=b,start=st,end=en,a_won=m['result']=='yes',src=src,rows=rows),open(f,'w'));return 'ok'
import collections
with ThreadPoolExecutor(8) as ex: print(len(ev),collections.Counter(ex.map(one,ev.items())))
