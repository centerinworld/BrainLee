"""Per-stock share-count line charts (2026-12-24, user order: flat stocks first, then read filing content for changed stocks).
usage: share_timeline_charts_20261224.py nochange|changed  (read-only PostgreSQL; env POSTGRES_DATABASE_URL)
Basis: KRX security_share_history = ordinary-class issued shares; DART points use only 보통주 rows (합계 rows include preferred and are never mixed in); rows with issued>1e11 are dropped as unit defects.
Lines: blue = KRX issued, orange dots = DART ordinary issued, green x = outstanding (issued - treasury), red verticals = corporate action events.
Output: codex_tmp/SHARE_CHARTS_20261224/<mode>/<code>.png and _index.csv."""
import os,re,sys,csv,glob,collections,datetime,json
import psycopg,matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
plt.rcParams['font.family']='Apple SD Gothic Neo';plt.rcParams['axes.unicode_minus']=False
csv.field_size_limit(10**9)
MODE=sys.argv[1]  # nochange | changed
OUT=f'/Volumes/Realtek_NVME/stock_dashboard/codex_tmp/SHARE_CHARTS_20261224/{MODE}'
os.makedirs(OUT,exist_ok=True)
cur=psycopg.connect(re.sub(r'\+\w+','',os.environ['POSTGRES_DATABASE_URL'],count=1)).cursor()
def q(s,a=None):
    cur.execute(s,a);return cur.fetchall()
def D(x):
    x=str(x)[:10]
    return datetime.date.fromisoformat(x) if '-' in x else datetime.date(int(x[:4]),int(x[4:6]),int(x[6:8]))
S=[r[0] for r in q("select distinct stock_code from financial_data where report_type='CFS' and year>=2022 and bps is not null")]
names=dict(q("select stock_code,stock_name from stock_universe"))
ser=collections.defaultdict(list)
for c,d,s in q("select stock_code,effective_from,shares_issued from security_share_history where effective_from>='2021-12-01' order by 1,2"):ser[c].append((D(d),float(s)))
ev=collections.defaultdict(list)
for c,d,t in q("select stock_code,event_date,event_type from corporate_action_events where event_date>='2021-12-01'"):ev[c].append((D(d),t))
for c,d,t in q("select stock_code,event_date,reason_name from security_share_change_event where event_date>='2021-12-01'"):ev[c].append((D(d),t or 'seibro'))
for c,d,t in q("select stock_code,rcept_dt,event_type from dart_equity_issue_events where rcept_dt>='20211201'"):ev[c].append((D(d),t))
B='/Volumes/Realtek_NVME/stock_dashboard/codex_tmp/'
anc=collections.defaultdict(dict);allc=collections.defaultdict(dict)
files=glob.glob(B+'anchors_1224_fixed*.csv')+glob.glob(B+'research_outputs/SHARE_FETCH_FULL_1224/anchors_1224_fixed_incr_*.csv')+[B+'research_outputs/SHARE_FETCH_FULL_PARSE_1223/anchors.csv']
for f in files:
    if 'counts' in f:continue
    try:
        for x in csv.DictReader(open(f)):
            se=(x.get('se') or '');kind=x.get('row_kind','')
            tot=(kind=='total' or se=='합계')
            if tot:
                try:allc[x['stock_code']][D(x['period_end_date'])]=float(x['issued'])
                except:pass
                continue
            if not(se.startswith('보통주') or kind=='ordinary'):continue
            try:iss=float(x['issued']);out=float(x['outstanding']) if x.get('outstanding') else None
            except:continue
            if iss>1e11:continue
            anc[x['stock_code']][D(x['period_end_date'])]=(iss,out)
    except Exception as e:print('skip',f,e)
for c in list(ser):
    ser[c].append((datetime.date(2026,12,24),ser[c][-1][1]))
def flat(c):
    v=[s for _,s in ser[c]]
    if not(v and max(v)<=min(v)*1.001):return False
    lvl=v[0]
    return all(abs(a[d][0]-lvl)<=0.001*lvl for d in anc.get(c,{}) for a in [anc[c]])
rows=[]
for c in S:
    if c not in ser:continue
    isflat=flat(c)
    if (MODE=='nochange')!=isflat:continue
    xs=[d for d,_ in ser[c]];ys=[s for _,s in ser[c]]
    fig,ax=plt.subplots(figsize=(9,3.8))
    ax.step(xs,ys,where='post',lw=1.6,color='#1f4e79',label='KRX 발행주식수(DB)')
    a=anc.get(c,{})
    ai=sorted(a);
    if ai:
        ax.scatter(ai,[a[d][0] for d in ai],s=16,color='#d95f02',zorder=3,label='DART 보통주 발행주식수(공시)')
        o=[(d,a[d][1]) for d in ai if a[d][1]]
        if o:ax.scatter([d for d,_ in o],[v for _,v in o],s=14,marker='x',color='#2e7d32',zorder=3,label='DART 유통주식수(발행−자기주식)')
    evs=sorted(set(ev.get(c,[])))
    for d,t in evs[:30]:ax.axvline(d,color='#b00020',lw=0.6,alpha=0.5)
    mism=sum(1 for d in ai if any(abs(a[d][0]-s)>0.001*s for dd,s in [max([x for x in ser[c] if x[0]<=d] or [(None,0)],key=lambda z:z[0] if z[0] else datetime.date.min)] if s))
    ax.set_title(f'{c} {names.get(c,"")}  [{ "변동없음" if isflat else "변동있음"}] 공시점 {len(ai)}개, KRX와 불일치 {mism}, 사건 {len(evs)}건',fontsize=10)
    ax.ticklabel_format(axis='y',style='plain');ax.grid(alpha=.3);ax.legend(fontsize=7,loc='best')
    fig.autofmt_xdate();fig.tight_layout();fig.savefig(f'{OUT}/{c}.png',dpi=80);plt.close(fig)
    rows.append([c,names.get(c,''),'flat' if isflat else 'changed',min(ys),max(ys),len(ai),mism,len(evs),';'.join(f'{d}:{t}' for d,t in evs[:8])])
    if len(rows)%100==0:print('progress',len(rows),flush=True)
w=csv.writer(open(f'{OUT}/_index.csv','w',newline='',encoding='utf-8-sig'));w.writerow(['stock_code','name','type','krx_min','krx_max','dart_points','dart_mismatch_vs_krx','event_count','events_first8']);w.writerows(rows)
print('done',MODE,len(rows))
