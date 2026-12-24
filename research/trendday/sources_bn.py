"""BANKNIFTY option minutes of 2024: the set the main test used (Kaggle) against a second one taken from a broker's expired-contract history (Upstox)."""
import duckdb
SP = "/lab/fresh"; c = duckdb.connect(); c.execute("SET threads=2")
c.execute(f"""CREATE TEMP TABLE a AS SELECT date::varchar d, strptime(regexp_extract(symbol,'^BANKNIFTY(\\d\\d[A-Z]{{3}}\\d\\d)',1),'%d%b%y')::date::varchar e, regexp_extract(symbol,'^BANKNIFTY\\d\\d[A-Z]{{3}}\\d\\d(\\d+)',1)::int k, right(symbol,2) r,
  (hour(time)*60+minute(time))::int m, close c, volume v FROM '{SP}/kg_mirror/banknifty_options_2024.parquet' WHERE close>0""")
c.execute(f"""CREATE TEMP TABLE b AS SELECT date d, expiry e, strike::int k, option_type r, (epoch(timestamp)::bigint % 86400 / 60)::int + 330 m, close c, volume v FROM '{SP}/rissin/BANKNIFTY_2024.parquet' WHERE close>0""")
print("first and last minute", c.execute("SELECT min(m),max(m) FROM a").fetchone(), c.execute("SELECT min(m),max(m) FROM b").fetchone(), "| days", c.execute("SELECT count(distinct d) FROM a").fetchone(), c.execute("SELECT count(distinct d) FROM b").fetchone())
for nm, w in (("all contracts at Rs 20 or more", "a.c>=20"), ("contracts traded that minute, Rs 20 or more", "a.c>=20 AND a.v>0 AND b.v>0")):
    print(nm, c.execute(f"""SELECT count(distinct a.d) AS nd, count(*) AS n, round(100*avg((abs(a.c-b.c)<.006)::int),1) AS same, round(100*avg((abs(a.c/b.c-1)<=.01)::int),1) AS w1, round(100*quantile_cont(abs(a.c/b.c-1),.99),2) AS p99, round(100*avg((a.v=b.v)::int),1) AS samev
      FROM a JOIN b USING (d,e,k,r,m) WHERE {w}""").fetchall())
