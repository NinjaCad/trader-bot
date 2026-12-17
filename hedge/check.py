import hedge as h, json, collections, sys
kg,pg=h.kalshi_games(),h.poly_games(); pairs=h.match(kg,pg)
L=lambda xs:dict(collections.Counter(xs))
print('kalshi',L(k['league'] for k in kg),'poly',L(p['league'] for p in pg),'matched',L(k['league'] for k,p,m in pairs))
print('winner mismatches',L(k['league'] for k,p,m in pairs if m[k['winner']]!=p['winner']))
for k,p,m in pairs[:3]+pairs[-3:]: print(k['id'],k['names'],'->',[p['outcomes'][j] for j in m],p['slug'],'winner',k['names'][k['winner']],p['outcomes'][p['winner']])
ids={k['id'] for k,_,_ in pairs}; sl={p['slug'] for _,p,_ in pairs}
for lg in('nba','nhl'):
    print(lg,'unmatched K',[k['id'].split('-')[1] for k in kg if k['league']==lg and k['id'] not in ids][:25])
    print(lg,'unmatched P',[p['slug'] for p in pg if p['league']==lg and p['slug'] not in sl][:25])
# clock lag: mean |K mid(t) - P(t+lag)| live
for res in (60,300):
    tot=collections.defaultdict(list)
    for k,p,m in pairs:
        raw=json.load(open(f"{h.PH}/{p['slug']}.json"))
        if max(x['res'] for x in raw)!=res or p['winner']!=m[k['winner']]: continue
        gk=h.grid_kalshi(k)
        for x in raw:
            if x['res']!=res or not p['start'] or not p['start']<x['t']<p['start']+7200: continue
            pa=x['p'] if m[0]==0 else 1-x['p']
            for lag in range(-300,361,60):
                g=gk.get(x['t']+lag)
                if g: tot[lag].append(abs((g[0]+g[2])/2-pa))
    print('bucket',res,'|diff| c by (Kalshi time - Poly stamp):',{l:round(100*sum(v)/len(v),2) for l,v in sorted(tot.items())},'n',len(tot.get(0,[])))
