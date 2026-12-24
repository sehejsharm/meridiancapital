import sys,duckdb,numpy as np
from datetime import date
D=sys.argv[1]; sym=sys.argv[2]; c=duckdb.connect(); c.execute("SET threads=2")
low=sym.lower(); yrs={"NIFTY":(2020,2021),"BANKNIFTY":(2020,2021,2022,2023,2024)}[sym]
print(c.execute(f"describe select * from '{D}/{low}_options_{yrs[0]}.parquet'").fetchall())
for y in yrs:
    f=f"{D}/{low}_options_{y}.parquet"
    q=c.execute(f"""with a as (select date::varchar d, strptime(regexp_extract(symbol,'^{sym}(\\d\\d[A-Z]{{3}}\\d\\d)',1),'%d%b%y')::date e, regexp_extract(symbol,'^{sym}\\d\\d[A-Z]{{3}}\\d\\d(\\d+)',1)::int k, time, close, volume from '{f}')
      select d, min(e)::varchar e0, count(distinct e) ne, count(distinct k) nk, count(*) n, min(time)::varchar t0, max(time)::varchar t1, sum((close<=0)::int) bad, date_diff('day', d::date, min(e)) dte from a group by d order by d""").fetchall()
    dte=np.array([r[8] for r in q]); print(sym,y,"sessions",len(q),q[0][0],q[-1][0],"| expiries a day",set(r[2] for r in q),"| strikes a day",int(np.median([r[3] for r in q])),"| days with 2-6 days to expiry",int(((dte>=2)&(dte<=6)).sum()),"| dte counts",dict(zip(*np.unique(dte,return_counts=True))),"| bad closes",sum(r[7] for r in q),"| hours",min(r[5] for r in q),max(r[6] for r in q))
    s=c.execute(f"select count(distinct date), min(date), max(date), min(open), max(open), count(*) from '{D}/{low}_spot_{y}.parquet'").fetchall(); print("   index",s)
