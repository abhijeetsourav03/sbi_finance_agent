"""Local experiment journal; standard library only. Raw payloads are opt-in."""
import argparse, csv, hashlib, json, sqlite3, subprocess, time, uuid
from datetime import datetime, timezone
from pathlib import Path

def now(): return datetime.now(timezone.utc).isoformat()
def git(*args):
    try: return subprocess.check_output(['git',*args],cwd=Path(__file__).parent,stderr=subprocess.DEVNULL,text=True,timeout=5).strip()
    except (OSError,subprocess.SubprocessError): return None

class Tracker:
    def __init__(self, root, raw=False):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True); self.raw=raw
        self.db=sqlite3.connect(self.root/'experiments.sqlite')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, run TEXT, timestamp TEXT, kind TEXT, payload TEXT)'); self.db.commit()
    def event(self,run,kind,**payload):
        self.db.execute('INSERT INTO events(run,timestamp,kind,payload) VALUES (?,?,?,?)',(run,now(),kind,json.dumps(payload,default=str))); self.db.commit()
    def start(self,question,model,mode):
        run='EXP-'+uuid.uuid4().hex[:16]; self.event(run,'start',question=question if self.raw else None,question_hash=hashlib.sha256(question.encode()).hexdigest(),model=model,mode=mode,branch=git('branch','--show-current'),commit=git('rev-parse','HEAD'),dirty=git('status','--porcelain') not in ('',None),source_hash=hashlib.sha256(Path(__file__).with_name('agent.py').read_bytes()).hexdigest()); return run
    def detail(self,run,kind,**payload):
        self.event(run,kind,**{k:v for k,v in payload.items() if self.raw or k not in {'code','result','error','rule','prompt'}})
    def evaluate(self,run,expected,actual):
        if not self.db.execute("SELECT 1 FROM events WHERE run=? AND kind='start'",(run,)).fetchone(): raise ValueError('Unknown experiment')
        self.event(run,'evaluation',correct=type(expected)==type(actual) and expected==actual,expected=expected if self.raw else None,actual=actual if self.raw else None,method='manual supplied JSON comparison')
    def report(self):
        runs={}
        for run,ts,kind,p in self.db.execute('SELECT run,timestamp,kind,payload FROM events ORDER BY seq'):
            r=runs.setdefault(run,{'id':run,'timestamp':ts,'status':'incomplete','correct':'','model_calls':0,'tokens':0,'seconds':'','reused':''}); p=json.loads(p)
            if kind=='start': r.update(p)
            if kind=='model': r['model_calls']+=1; r['tokens']+=sum(p.get(k) or 0 for k in ('eval_count','prompt_eval_count'))
            if kind=='finish': r.update(p)
            if kind=='evaluation': r['correct']=p['correct']
        cols=['id','timestamp','status','correct','model','model_calls','tokens','seconds','reused','branch','commit','dirty','mode']
        with (self.root/'summary.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore'); w.writeheader(); w.writerows(runs.values())
        lines=['# Experiment report','','Accuracy includes only manually evaluated runs.','','| ID | Status | Correct | Calls | Tokens | Seconds |','|---|---|---|---:|---:|---:|']
        for r in runs.values(): lines.append('| '+' | '.join(str(r.get(k,'')) for k in ('id','status','correct','model_calls','tokens','seconds'))+' |')
        (self.root/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        return len(runs)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiment_logs'); p.add_argument('--raw',action='store_true'); s=p.add_subparsers(dest='action',required=True); s.add_parser('report'); e=s.add_parser('evaluate'); e.add_argument('run'); e.add_argument('--expected',required=True); e.add_argument('--actual',required=True); n=s.add_parser('note'); n.add_argument('run'); n.add_argument('text'); a=p.parse_args(); t=Tracker(a.root,a.raw)
    if a.action=='evaluate': t.evaluate(a.run,json.loads(a.expected),json.loads(a.actual))
    elif a.action=='note': t.event(a.run,'note',text=a.text)
    print('Runs:',t.report())
if __name__=='__main__': main()
