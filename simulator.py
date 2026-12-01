"""Extended stage-based Tomasulo model; original teaching code preserved in original/."""
import re, argparse, json
from dataclasses import dataclass, field
from pathlib import Path
from collections import deque

@dataclass
class Entry:
    tag:int; pc:int; op:str; args:list; issue:int; unit:str
    dest:str=None; operands:list=field(default_factory=list); ex:list=field(default_factory=list)
    mem:list=field(default_factory=list); wb:int=None; commit:int=None
    address:int=None; value:float=None; ready:bool=False; predicted:int=None; end:int=None; squashed:bool=False

def parse(path):
    cfg={'int':[4,1,1], 'fp':[3,4,1], 'mul':[2,15,1], 'ls':[5,1,1], 'memory':5,'rob':64,'width':1}
    regs={f'{k}{i}':0 for k in 'RF' for i in range(32)}; memory={}; program=[]
    for raw in Path(path).read_text().splitlines():
        s=raw.split('#')[0].strip(); low=s.lower()
        if not s:continue
        for label,unit in [('integer adder','int'),('fp adder','fp'),('fp multiplier','mul'),('load/store unit','ls')]:
            if low.startswith(label):
                n=list(map(int,re.findall(r'\d+',s))); cfg[unit]=[n[0],n[1],n[-1]]
                if unit=='ls':cfg['memory']=n[2]
                break
        else:
            if low.startswith('rob entries'):cfg['rob']=int(s.split('=')[1])
            elif low.startswith('issue width'):cfg['width']=int(s.split('=')[1])
            elif '=' in s:
                for k,v in re.findall(r'(R\d+|F\d+|Mem\[\d+\])\s*=\s*([-+\d.eE]+)',s,re.I):
                    if k.lower().startswith('mem'):memory[int(k[4:-1])]=float(v)
                    else:regs[k.upper()]=float(v) if k.upper().startswith('F') else int(v)
            else:
                parts=s.replace(',',' ').split(); op=parts[0].lower(); args=[a.upper() for a in parts[1:]]
                if op not in ('add','addi','sub','add.d','sub.d','mult.d','ld','sd','beq','bne'):raise ValueError(s)
                program.append((op,args,s))
    regs['R0']=0
    return cfg,regs,memory,program

def simulate(path,width=None,byte_offsets=False,max_cycles=100000):
    cfg,regs,memory,program=parse(path); width=cfg['width'] if width is None else width
    if width not in range(1,5) or cfg['rob']<1 or cfg['memory']<1 or any(min(cfg[u])<1 for u in ('int','fp','mul','ls')):raise ValueError('Invalid configuration')
    rob=[]; rat={}; history=[]; pc=0; cycle=0; block=0; btb=[None]*8; mispred=0; forwarding=0; memjob=None; results=[]
    def operand(r):
        if r not in regs:return (None,int(r))
        tag=rat.get(r)
        if tag is None:return (None,regs[r])
        e=history[tag];return (None,e.value) if e.ready else (tag,None)
    def val(o):return o[1] if o[0] is None else history[o[0]].value
    def ready(o):return o[0] is None or history[o[0]].ready
    def address(a):
        if not 0<=a<256 or a%4:raise ValueError(f'Invalid word address {a}')
        return a
    while rob or 0<=pc<len(program):
        cycle+=1
        if cycle>max_cycles:raise RuntimeError('Cycle limit exceeded')
        # ISSUE: allocate sequentially, stopping at first structural hazard.
        if cycle>=block:
            for _ in range(width):
                if not 0<=pc<len(program) or len(rob)>=cfg['rob']:break
                op,args,_text=program[pc]; unit='ls' if op in ('ld','sd') else 'mul' if op=='mult.d' else 'fp' if op.endswith('.d') else 'int'
                if sum(e.unit==unit and (not e.ex or (unit=='ls' and (e.op=='sd' or not e.ready))) for e in rob)>=cfg[unit][0]:break
                e=Entry(len(history),pc,op,args,cycle,unit)
                if unit=='ls':
                    m=re.fullmatch(r'(-?\d+)\((R\d+)\)',args[1]); e.operands=[operand(m[2]),(None,int(m[1]))]
                    if op=='sd':e.operands.append(operand(args[0]))
                    else:e.dest=args[0]
                elif op in ('beq','bne'):
                    e.operands=[operand(args[0]),operand(args[1])]; hit=btb[pc%8]; e.predicted=hit[2] if hit and hit[0]==pc and hit[1] else pc+1
                else:e.dest=args[0];e.operands=[operand(args[1]),operand(args[2])]
                history.append(e);rob.append(e)
                if e.dest and e.dest!='R0':rat[e.dest]=e.tag
                pc=e.predicted if e.predicted is not None else pc+1
        # EX: launch at most configured FU count; integer/address units unpipelined.
        for unit in ('int','fp','mul','ls'):
            _,lat,count=cfg[unit]; active=sum(e.unit==unit and e.end is not None and e.end>=cycle for e in rob)
            slots=count if unit in ('fp','mul') else max(0,count-active)
            for e in rob:
                if slots<=0:break
                if e.unit!=unit or e.ex or e.issue>=cycle or not all(ready(o) for o in e.operands[:2]):continue
                e.ex=[cycle,cycle+lat-1];e.end=e.ex[-1];slots-=1
        for e in list(rob):
            if e not in rob or e.end!=cycle:continue
            a,b=map(val,e.operands[:2]);op=e.op
            if e.unit=='ls':e.address=int(a+b)
            elif op in ('beq','bne'):
                taken=(a==b) if op=='beq' else (a!=b); off=int(e.args[2]);off=off//4 if byte_offsets else off
                actual=e.pc+1+off if taken else e.pc+1;btb[e.pc%8]=(e.pc,taken,e.pc+1+off);e.ready=True
                if actual!=e.predicted:
                    mispred+=1; younger=[x for x in rob if x.tag>e.tag]
                    for x in younger:x.squashed=True
                    rob[:]=[x for x in rob if x.tag<=e.tag];results[:]=[x for x in results if not x.squashed]
                    if memjob and memjob[0].squashed:memjob=None
                    rat.clear()
                    for x in rob:
                        if x.dest and x.dest!='R0':rat[x.dest]=x.tag
                    pc=actual;block=cycle+2
            else:
                e.value=a*b if op=='mult.d' else a-b if op in ('sub','sub.d') else a+b;results.append(e)
        # MEM: one port, youngest matching older store; unresolved older stores conservatively stall.
        if memjob and memjob[1]==cycle:
            e,_=memjob;e.value=memory.get(address(e.address),0);results.append(e);memjob=None
        for e in rob:
            if e.op!='ld' or e.address is None or e.mem or e.end>=cycle:continue
            older=[x for x in rob if x.tag<e.tag and x.op=='sd']
            if any(x.address is None for x in older):continue
            matches=[x for x in older if x.address==e.address]
            if matches:
                x=matches[-1]
                if ready(x.operands[2]):e.value=val(x.operands[2]);e.mem=[cycle,cycle];results.append(e);forwarding+=1
            elif memjob is None and not any(x.op=='sd' and x.mem and not x.ready for x in rob):
                e.mem=[cycle,cycle+cfg['memory']-1]
                if cfg['memory']==1:e.value=memory.get(address(e.address),0);results.append(e)
                else:memjob=(e,e.mem[-1])
        # WB: one common data bus; results produced this cycle become visible next cycle.
        eligible=[e for e in results if (e.mem[-1] if e.mem else e.end)<cycle]
        if eligible:
            e=min(eligible,key=lambda x:x.tag);results.remove(e);e.wb=cycle;e.ready=True
        # COMMIT: single in-order retirement; stores use the memory port and write only at retirement.
        if rob:
            e=rob[0]
            if e.op=='sd' and e.address is not None and e.end<cycle and ready(e.operands[2]):
                if not e.mem and memjob is None:e.mem=[cycle,cycle+cfg['memory']-1]
                if e.mem and cycle>=e.mem[-1]:memory[address(e.address)]=val(e.operands[2]);e.ready=True
            if e.ready and (e.wb is None or e.wb<cycle) and e.end<cycle:
                e.commit=cycle;rob.pop(0)
                if e.dest and e.dest!='R0':
                    regs[e.dest]=e.value
                    if rat.get(e.dest)==e.tag:rat.pop(e.dest)
    return {'width':width,'cycles':cycle,'committed':sum(e.commit is not None for e in history),'mispredictions':mispred,'forwarded':forwarding,'registers':regs,'memory':{k:v for k,v in memory.items() if v},'instructions':[vars(e) for e in history]}

def main():
    p=argparse.ArgumentParser();p.add_argument('input',nargs='?',default='tests/kernel.in');p.add_argument('--width',type=int);p.add_argument('--byte-offsets',action='store_true');p.add_argument('--json');a=p.parse_args();r=simulate(a.input,a.width,a.byte_offsets)
    print('Instruction                    ISSUE EX MEM WB COMMIT')
    for e in r['instructions']:
        if not e['squashed']:print(f"{e['op']+' '+','.join(e['args']):30} {e['issue']} {e['ex']} {e['mem']} {e['wb']} {e['commit']}")
    print('REGISTER VALUES',r['registers']);print('NON-ZERO MEMORY VALUES',r['memory']);print('Cycles:',r['cycles'])
    if a.json:Path(a.json).write_text(json.dumps(r,indent=2))
if __name__=='__main__':main()
