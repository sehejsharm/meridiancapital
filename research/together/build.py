import sys,glob,os; S="/lab"; sys.argv=["store.py","-",S+"/stN","NIFTY"]; sys.path.insert(0,S+"/val"); import store as s
IST=s.IST; idx=lambda p,a,b:f"SELECT strftime(timestamp AT TIME ZONE 'UTC' + {IST},'%Y-%m-%d') d,(hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m,open o,high h,low l,close c FROM '{p}' WHERE trading_day>='{a}' AND trading_day<='{b}'"
def index_rows():
    q=" UNION ALL ".join(f"({x})" for x in(idx(S+"/deep/d_before/index_NIFTY.parquet","2020-12-01","2021-05-23"),idx(S+"/data/index_NIFTY.parquet","2021-05-24","2026-05-27"),idx(S+"/deep/d_after/index_NIFTY.parquet","2026-05-28","2026-12-31")))
    return s.frame(f"SELECT d,m,last(o) o,last(h) h,last(l) l,last(c) c FROM ({q}) WHERE m>=555 AND m<=930 GROUP BY d,m ORDER BY d,m")
def option_sources():
    for p,a,b,nm in((S+"/deep/d_before","2020-12-29","2021-05-23","artist"),(S+"/data","2021-05-24","2026-05-27","main"),(S+"/deep/d_after","2026-05-28","2026-12-31","deep")):
        for f in sorted(glob.glob(p+"/options/**/*.parquet",recursive=True)):
            e=os.path.basename(f)[:10]
            if e<a: continue
            yield nm,e,f"SELECT trading_day d,'{e}' e,strike::INT k,option_type r,(hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m,open o,high h,low l,close c,volume v FROM '{f}' WHERE volume>0 OR trading_day<'2026-09-23'",a,b
s.index_rows=index_rows; s.option_sources=option_sources; s.main()
