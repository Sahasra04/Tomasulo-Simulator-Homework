from simulator import simulate
from pathlib import Path
import json,csv
checks={'kernel':({'R1':0,'R2':20,'F20':6},{24:15,28:11,32:7}), 'rename':({'R1':9,'R2':18,'R3':18,'R0':0},{}),'branch':({'R2':8},{}),'forward':({'F3':7,'F4':9},{0:7,4:9}),'parallel':({'R6':6},{})}
rows=[]
for name,(regs,mem) in checks.items():
    baseline=None
    for w in range(1,5):
        r=simulate(f'tests/{name}.in',w)
        for k,v in regs.items():assert r['registers'][k]==v,(name,w,k,r['registers'][k],v)
        for k,v in mem.items():assert r['memory'].get(k,0)==v
        if name=='branch':assert not r['memory'] and r['mispredictions']==1
        state=(r['registers'],r['memory']);baseline=state if baseline is None else baseline;assert state==baseline
        from collections import Counter
        assert max(Counter(e['issue'] for e in r['instructions']).values())<=w
        assert all(e['commit'] is None for e in r['instructions'] if e['squashed'])
        Path(f'results/{name}_w{w}.json').write_text(json.dumps(r,indent=2))
        rows.append([name,w,r['cycles'],r['committed'],r['mispredictions'],r['forwarded']])
with open('results/summary.csv','w') as f:
    c=csv.writer(f);c.writerow(['test','width','cycles','committed','mispredictions','forwarded']);c.writerows(rows)
print('PASS:',len(rows),'runs')
