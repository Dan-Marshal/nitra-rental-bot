"""Reproduce tables, charts and assertions from a sanitized snapshot.
Run: python analyze.py (requires matplotlib).
No production database connection or credentials are required.
"""
import json, sqlite3, statistics
from collections import Counter
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'results'; OUT.mkdir(exist_ok=True)
rows=json.loads((ROOT/'snapshot.json').read_text())
db=sqlite3.connect(':memory:'); db.row_factory=sqlite3.Row
db.execute('CREATE TABLE listings(record_id INTEGER, source TEXT, housing_type TEXT, advertised_price_eur REAL, first_seen_date TEXT, restored_archive INTEGER, exclusion_reason TEXT, possible_duplicate_group TEXT)')
db.executemany('INSERT INTO listings VALUES (:record_id,:source,:housing_type,:advertised_price_eur,:first_seen_date,:restored_archive,:exclusion_reason,:possible_duplicate_group)',rows)
queries=(ROOT/'analysis.sql').read_text()
db.executescript(queries)
summary=[dict(r) for r in db.execute('SELECT * FROM price_summary ORDER BY housing_type')]
budgets=[dict(r) for r in db.execute('SELECT * FROM budget_summary ORDER BY housing_type,budget')]
sources=[dict(r) for r in db.execute('SELECT source,housing_type,COUNT(*) AS n,ROUND(AVG(advertised_price_eur),2) AS mean_eur FROM clean GROUP BY source,housing_type ORDER BY source,housing_type')]
clean=[dict(r) for r in db.execute('SELECT * FROM clean')]
assert len(clean)+sum(r['exclusion_reason']!='included' for r in rows)==len(rows)
for s in summary:
    vals=[r['advertised_price_eur'] for r in clean if r['housing_type']==s['housing_type']]
    assert s['n']==len(vals) and s['median_eur']==statistics.median(vals)
for b in budgets:
    vals=[r for r in clean if r['housing_type']==b['housing_type']]
    assert b['offers']==sum(r['advertised_price_eur']<=b['budget'] for r in vals)
    assert b['total']==len(vals)
duplicate_groups=Counter(r['possible_duplicate_group'] for r in rows)
results={'raw_n':len(rows),'analysis_n':len(clean),'exclusions':dict(Counter(r['exclusion_reason'] for r in rows)),
         'price_summary':summary,'budget_summary':budgets,'source_summary':sources,
         'potential_duplicate_groups':sum(n>1 for n in duplicate_groups.values()),
         'potential_duplicate_extra_records':sum(n-1 for n in duplicate_groups.values() if n>1),
         'restored_in_analysis':sum(r['restored_archive'] for r in clean),
         'archive_sensitivity':[dict(r) for r in db.execute('SELECT housing_type,restored_archive,COUNT(*) AS n,ROUND(AVG(advertised_price_eur),2) AS mean_eur FROM clean GROUP BY housing_type,restored_archive')],
         'dedup_sensitivity':[dict(r) for r in db.execute('SELECT housing_type,COUNT(*) AS n,ROUND(AVG(advertised_price_eur),2) AS mean_eur FROM (SELECT *,ROW_NUMBER() OVER (PARTITION BY possible_duplicate_group ORDER BY record_id) AS rn FROM clean) WHERE rn=1 GROUP BY housing_type')]}
(OUT/'summary.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False})
colors={'studio':'#247c83','apartment':'#334b75'}
labels={'studio':'Studio / one-room label','apartment':'Apartment label'}
fig,ax=plt.subplots(figsize=(9,5))
for t in ('studio','apartment'):
    values=[r['advertised_price_eur'] for r in clean if r['housing_type']==t]
    ax.hist(values,bins=range(0,1101,100),alpha=.6,label=f'{labels[t]} (n={len(values)})',color=colors[t])
ax.set(xlabel='Stored advertised price (EUR)',ylabel='Listing records',title='Advertised rental prices in the collected Nitra sample')
ax.legend(); fig.text(.01,.01,'Snapshot 18 Sep 2026 | Historical + recent records | Utilities not standardized',fontsize=9)
fig.tight_layout(rect=(0,.04,1,1));fig.savefig(OUT/'01_price_distribution.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(9,5))
for i,s in enumerate(summary):
    ax.bar(i,s['median_eur'],color=colors[s['housing_type']],width=.55)
    ax.text(i,s['median_eur']+15,f"EUR {s['median_eur']:g}\nn={s['n']}",ha='center')
ax.set_xticks(range(len(summary)),[labels[s['housing_type']] for s in summary]);ax.set(ylabel='Median stored price (EUR)',ylim=(0,1000),title='Median prices by the bot’s housing labels')
fig.text(.01,.01,'Labels are not fully validated dwelling types; these are not market-wide estimates.',fontsize=9)
fig.tight_layout(rect=(0,.04,1,1));fig.savefig(OUT/'02_median_prices.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(9,5))
for i,t in enumerate(('studio','apartment')):
    b=[r for r in budgets if r['housing_type']==t]
    x=[j+(-.19 if i==0 else .19) for j in range(3)]
    ax.bar(x,[r['share_pct'] for r in b],width=.36,label=labels[t],color=colors[t])
    for xx,r in zip(x,b): ax.text(xx,r['share_pct']+2,f"{r['share_pct']:.1f}%\n{r['offers']}/{r['total']}",ha='center',fontsize=9)
ax.set_xticks(range(3),['Up to EUR 300','Up to EUR 500','Up to EUR 700']);ax.set(ylabel='Share of included records (%)',ylim=(0,120),title='Budget thresholds within each housing label');ax.legend(loc='upper left')
fig.text(.01,.01,'Cumulative thresholds; advertised amounts may exclude utilities. Availability is unknown.',fontsize=9)
fig.tight_layout(rect=(0,.04,1,1));fig.savefig(OUT/'03_budget_shares.png',dpi=180);plt.close(fig)
print(json.dumps(results,indent=2))
