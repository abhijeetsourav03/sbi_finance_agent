"""Local prototype. Generated expressions are interpreted, never eval/exec'd."""
import ast, json, sqlite3, time, argparse, urllib.request, hashlib
from pathlib import Path
from decimal import Decimal
import pandas as pd
if __package__:
    from .experiment_tracker import Tracker
else:
    from experiment_tracker import Tracker

COLS=['sequence','source_file','excel_row','date','details','reference','debit','credit','balance','daily_txn_no','daily_source_count','transaction_id']
MODEL='qwen2.5-coder:3b'

def paise(v):
    if pd.isna(v): raise ValueError('Missing monetary value')
    n=Decimal(str(v))*100
    if not n.is_finite() or n!=n.to_integral_value(): raise ValueError('Invalid paise precision')
    return int(n)

def load(path):
    d=pd.read_excel(path,sheet_name='Master Transactions')
    if not set(COLS)<=set(d): raise ValueError('Master schema mismatch')
    d=d[COLS].copy(); d['date']=pd.to_datetime(d.date,errors='raise').dt.normalize()
    if d.date.isna().any() or d.transaction_id.isna().any() or d.transaction_id.duplicated().any(): raise ValueError('Invalid dates or IDs')
    for c in ['credit','debit','balance']: d[c+'_paise']=d[c].map(paise)
    if (d[['credit_paise','debit_paise']]<0).any().any(): raise ValueError('Negative credit/debit')
    return d

def synthetic():
    return pd.DataFrame({'date':pd.to_datetime(['2026-10-01','2026-10-02','2026-10-03','2026-11-01']), 'details':['SALARY DEMO','FOOD DEMO','FRIEND DEMO','FOOD DEMO'],'credit_paise':[5000000,0,80000,0],'debit_paise':[0,200000,0,300000],'balance_paise':[5000000,4800000,4880000,4580000],'transaction_id':['a','b','c','d']})

class Memory:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.execute('create table if not exists records (id integer primary key, kind text, payload text)'); self.db.commit()
    def add(self,kind,payload):
        self.db.execute('insert into records(kind,payload) values (?,?)',(kind,json.dumps(payload))); self.db.commit()
    def get(self,kind):
        return [json.loads(x[0]) for x in self.db.execute('select payload from records where kind=? order by id',(kind,))]

def classify(d,rules):
    d=d.copy(); d['category']='Unclassified'; d['treatment']='unclassified'
    for r in rules:
        mask=d.details.fillna('').astype(str).str.contains(r['contains'],case=False,regex=False)
        mask &= d[r['direction']+'_paise']>0
        if r.get('start'): mask &= d.date>=pd.Timestamp(r['start'])
        if r.get('end'): mask &= d.date<pd.Timestamp(r['end'])
        d.loc[mask,['category','treatment']]=[r['category'],r['treatment']]
    return d

class Runtime:
    def __init__(self,d): self.d=d; self.cols={'date','details','transaction_id','credit_paise','debit_paise','balance_paise','category','treatment'}
    def run(self,code):
        if len(code)>4000: raise ValueError('Expression too long')
        tree=ast.parse(code,mode='eval'); nodes=list(ast.walk(tree))
        if len(nodes)>150: raise ValueError('Expression too complex')
        def visit(n):
            if isinstance(n,ast.Constant) and type(n.value) in (str,int): return n.value
            if isinstance(n,ast.Name) and n.id=='df': return self.d
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and not n.keywords:
                f={'period':self.period,'contains':self.contains,'equal':self.equal,'total':self.total,'count':self.count,'group':self.group,'rows':self.rows}.get(n.func.id)
                if f: return f(*[visit(a) for a in n.args])
            raise ValueError('Unsupported expression')
        out=visit(tree.body)
        if isinstance(out,pd.DataFrame): raise ValueError('Use rows(), total(), count() or group()')
        return out
    def check(self,d,c):
        if not isinstance(d,pd.DataFrame) or c not in self.cols or c not in d: raise ValueError('Invalid table/column')
    def period(self,d,start,end):
        self.check(d,'date'); a,b=pd.Timestamp(start),pd.Timestamp(end)
        if a>=b: raise ValueError('Invalid date interval')
        return d[(d.date>=a)&(d.date<b)]
    def contains(self,d,c,s):
        self.check(d,c)
        if c not in {'details','category','treatment','transaction_id'} or not isinstance(s,str): raise ValueError('Invalid text filter')
        return d[d[c].fillna('').astype(str).str.contains(s,case=False,regex=False)]
    def equal(self,d,c,s):
        self.check(d,c); return d[d[c]==s]
    def total(self,d,c):
        self.check(d,c)
        if c not in {'credit_paise','debit_paise'}: raise ValueError('Only credit/debit flows may be summed')
        return {'amount_paise':sum(map(int,d[c])),'count':len(d),'column':c,'transaction_ids':d.transaction_id.astype(str).tolist()}
    def count(self,d):
        self.check(d,'transaction_id'); return {'count':len(d)}
    def group(self,d,key,c):
        self.check(d,key); self.check(d,c)
        if key not in {'category','treatment','date'}: raise ValueError('Unsupported group')
        return {str(k):self.total(g,c) for k,g in d.groupby(key)}
    def rows(self,d):
        self.check(d,'transaction_id'); return {'count':len(d),'rows':d[list(sorted(self.cols & set(d)))].head(30).astype(str).to_dict('records')}

def ask_model(prompt,model):
    req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps({'model':model,'stream':False,'messages':[{'role':'user','content':prompt}],'options':{'temperature':0,'num_ctx':4096,'num_predict':350}}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=180) as r: obj=json.load(r)
    return obj['message']['content'].strip(),{k:obj.get(k) for k in ['prompt_eval_count','eval_count','total_duration']}

PROMPT='''Return only one Python expression, no markdown. No imports, attributes, operators or assignments. Compose these functions: period(df,start,end_exclusive) dates YYYY-MM-DD; contains(df,column,text) literal case-insensitive; equal(df,column,value); total(df,credit_paise or debit_paise as quoted column); count(df); group(df,key,column) key category,treatment,date; rows(df). Columns date,details,transaction_id,credit_paise,debit_paise,balance_paise,category,treatment. Credit is not income; income requires treatment income, expense requires treatment expense. Unclassified is unknown. Do not approximate unsupported requests: return UNSUPPORTED. Example total(period(df,"2026-10-01","2026-11-01"),"credit_paise").'''

def main():
    p=argparse.ArgumentParser(); p.add_argument('--master',type=Path); p.add_argument('--model',default=MODEL); p.add_argument('--memory',default='.phase4_demo.sqlite'); p.add_argument('--tracking-dir',default='experiment_logs'); p.add_argument('--capture-raw',action='store_true'); a=p.parse_args()
    tracker=Tracker(a.tracking_dir,raw=a.capture_raw and not a.master)
    if a.master and a.memory=='.phase4_demo.sqlite': p.error('Use a separate --memory path for real data')
    d=load(a.master) if a.master else synthetic(); m=Memory(a.memory)
    print('MASTER read-only' if a.master else 'SYNTHETIC DEMO'); print('Commands: /rule <natural language>, /rules, /quit. Results are provisional; confirm meaning before saving skills.')
    while True:
        q=input('You> ').strip()
        if q=='/quit': break
        if not q: continue
        if q=='/rules': print(json.dumps(m.get('rule'),indent=2)); continue
        start=time.monotonic(); code=''; metrics=[]; skill=None
        run=tracker.start(q,a.model,'master' if a.master else 'synthetic'); print('Experiment:',run)
        status='interrupted'
        def model_call(prompt,model):
            t=time.monotonic()
            try:
                response,met=ask_model(prompt,model)
                tracker.detail(run,'model',**met,seconds=time.monotonic()-t,prompt=prompt,code=response)
                return response,met
            except Exception as exc:
                tracker.detail(run,'model',seconds=time.monotonic()-t,error=str(exc),failed=True); raise
        try:
            if q.startswith('/rule '):
                raw,met=model_call('Return JSON only with contains (nonempty literal substring), direction (credit/debit), category (user supplied), treatment (income/expense/transfer/loan/investment/reimbursement/other), optional start/end ISO dates (end exclusive). Do not invent details. If ambiguous return {}. Instruction: '+q[6:],a.model)
                r=json.loads(raw)
                if not isinstance(r,dict) or not isinstance(r.get('contains'),str) or not r['contains'].strip() or r.get('direction') not in ['credit','debit'] or not isinstance(r.get('category'),str) or not r['category'].strip() or r.get('treatment') not in ['income','expense','transfer','loan','investment','reimbursement','other']: raise ValueError('Ambiguous or invalid rule')
                for k in ['start','end']:
                    if r.get(k): pd.Timestamp(r[k])
                if r.get('start') and r.get('end') and pd.Timestamp(r['start'])>=pd.Timestamp(r['end']): raise ValueError('Invalid rule dates')
                print(r); print('Later approved rules override earlier matches. Reimbursement links not implemented.')
                approved=input('Approve rule? [y/N] ').lower()=='y'
                if approved: m.add('rule',r)
                tracker.detail(run,'rule',rule=r,approved=approved); status='rule_approved' if approved else 'rule_declined'
                continue
            rules=m.get('rule'); fingerprint=hashlib.sha256(json.dumps(rules,sort_keys=True).encode()).hexdigest(); rt=Runtime(classify(d,rules)); key=' '.join(q.lower().split()); skill=next((s for s in reversed(m.get('skill')) if s['question']==key and s['rules']==fingerprint),None)
            if skill: code=skill['code']; out=rt.run(code)
            else:
                prompt=PROMPT+'\nApproved categories/treatments: '+json.dumps(sorted(set((r['category'],r['treatment']) for r in rules)))+'\nQuestion: '+q
                for attempt in range(2):
                    code,met=model_call(prompt,a.model); metrics.append(met)
                    if code=='UNSUPPORTED': raise ValueError('Request outside prototype capability')
                    try: out=rt.run(code); break
                    except Exception as e:
                        tracker.detail(run,'repair_error',code=code,error=str(e),attempt=attempt+1)
                        if attempt: raise
                        prompt=PROMPT+'\nQuestion: '+q+'\nPrevious expression: '+code+'\nError: '+str(e)+'\nCorrect expression only.'
            print('Expression:',code); print(json.dumps(out,ensure_ascii=False,indent=2)); print('Provisional result; monetary amounts are integer paise. Unclassified rows are not assumed to be income or expense.')
            approved=not skill and input('Confirm this expression answers your question and save for exact reuse? [y/N] ').lower()=='y'
            if approved: m.add('skill',{'question':key,'rules':fingerprint,'code':code})
            tracker.detail(run,'execution',code=code,result=out,skill_approved=bool(approved),rules_hash=fingerprint); status='executed'
            m.add('execution',{'question':q,'code':code,'status':'executed','seconds':time.monotonic()-start,'model_metrics':metrics,'reused':bool(skill)})
        except Exception as e:
            status='error'; tracker.detail(run,'error',error=str(e),code=code); print('Unable to answer:',e); m.add('execution',{'question':q,'code':code,'status':'error','error':str(e),'seconds':time.monotonic()-start,'model_metrics':metrics})
        finally:
            tracker.event(run,'finish',status=status,seconds=round(time.monotonic()-start,3),reused=bool(skill))
            tracker.report()
if __name__=='__main__': main()
