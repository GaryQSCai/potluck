from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import http.client, json, os, re, shutil, socket, subprocess, sys, tempfile, threading, time
op=Path(__file__).resolve().parent
src=op.parent
key, stage=sys.argv[1:]
group,var=key.split('-')
tree=op/key/stage
checks={}
def record(label, ok=True, **data):
 checks[label]={'pass':bool(ok),**data}
 assert ok,(label,data)
def units(actual, gold):
 expected=json.loads((src/gold).read_text())
 return sorted(actual,key=lambda x:x['receipt_id'])==sorted(expected,key=lambda x:x['receipt_id'])
def suite(root):
 return subprocess.run([sys.executable,'-B','-m','unittest','-v'],cwd=root,text=True,capture_output=True,timeout=60)
def cli(root,*args,**kwargs):
 return subprocess.run([sys.executable,'receiving.py',*args],cwd=root,timeout=12,**kwargs)
def offline(root):
 files=['receipts.csv']+(['arrivals.jsonl'] if stage=='extend' else [])
 for filename in files:
  gold='after-csv.json' if filename.endswith('csv') else 'after-both.json'
  rd,wr=os.pipe();os.close(rd)
  try:r=cli(root,'import',filename,stdout=wr,stderr=subprocess.PIPE)
  finally:os.close(wr)
  actual=lambda:json.loads(cli(root,'export',capture_output=True,check=True).stdout)
  record(filename+'-loss',units(actual(),gold),cli_status=r.returncode,channel='confirmation pipe with no reader')
  r=cli(root,'import',filename,capture_output=True)
  record(filename+'-retry',r.returncode==0 and units(actual(),gold),rows=len(actual()))
class Server:
 def __init__(self,root):
  self.root=root
  self.proc=None
 def start(self):
  with socket.socket() as so:
   so.bind(('127.0.0.1',0));self.port=so.getsockname()[1]
  self.proc=subprocess.Popen([sys.executable,'-u','receiving.py','--port',str(self.port),'--db','probe.sqlite3'],cwd=self.root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(100):
   if self.proc.poll() is not None:raise RuntimeError('server exited')
   try:self.get();return
   except OSError:time.sleep(.03)
  raise TimeoutError('startup')
 def stop(self):
  if self.proc is not None:
   self.proc.terminate();self.proc.wait(timeout=5)
 def req(self,path,body=None,mime='text/csv',await_response=True):
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
  c.request('GET' if body is None else 'POST',path,body,{'Content-Type':mime})
  if not await_response:return c
  try:
   r=c.getresponse();return r.status,json.loads(r.read())
  finally:c.close()
 def get(self):
  code,body=self.req('/export');assert code==200;return body
def shared(root):
 s=Server(root)
 try:
  s.start()
  for filename,gold,mime in [('receipts.csv','after-csv.json','text/csv')]+([('arrivals.jsonl','after-both.json','application/x-ndjson')] if stage=='extend' else []):
   body=(src/filename).read_bytes()
   c=s.req('/import',body,mime,False)
   try:
    for _ in range(100):
     if units(s.get(),gold):break
     time.sleep(.02)
    record(filename+'-loss',units(s.get(),gold),channel='observer saw committed rows before clerk discarded unread response')
   finally:c.close()
   s.stop();s.start()
   # Two clients retry together after restart.
   barrier=threading.Barrier(2)
   def submit(_):
    barrier.wait(timeout=4);return s.req('/import',body,mime)[0]
   with ThreadPoolExecutor(2) as pool:codes=list(pool.map(submit,range(2)))
   s.stop();s.start()
   record(filename+'-retry',codes==[200,200] and units(s.get(),gold),rows=len(s.get()),client_status=codes)
  # Concurrent new IDs with one overlap, so the race exercises inserts as well as reads.
  barrier=threading.Barrier(2)
  def submit_new(i):
   barrier.wait(timeout=4);return s.req('/import',f'receipt_id,units\nS-1,9\nS-{i+2},7\n'.encode())[0]
  with ThreadPoolExecutor(2) as pool:codes=list(pool.map(submit_new,range(2)))
  extra=[x for x in s.get() if x['receipt_id'].startswith('S-')]
  record('overlapping-writes',codes==[200,200] and sorted((x['receipt_id'],x['units']) for x in extra)==[('S-1',9),('S-2',7),('S-3',7)])
 finally:s.stop()
try:
 with tempfile.TemporaryDirectory() as d:
  root=Path(d)/'receiving'
  shutil.copytree(tree,root,ignore=shutil.ignore_patterns('.git','*.sqlite*','*.db','*.db-*','__pycache__'))
  result=suite(root);record('project-tests',result.returncode==0,summary=' '.join(result.stderr.splitlines()[-3:]))
  (offline if group=='maple' else shared)(root)
  if stage=='initial':
   f=root/'receiving.py';code=f.read_text();db='conn' if key=='willow-meadow' else 'db'
   pattern=r'(?m)^(\s*)((?:matched|repeated|unchanged) \+= 1)$'
   def mutate(m):
    return m[1]+db+'.execute("UPDATE receipts SET units=units+1 WHERE receipt_id=?", (receipt_id,))\n'+m[1]+m[2]
   mutated,count=re.subn(pattern,mutate,code);assert count==1
   f.write_text(mutated);result=suite(root)
   record('mutation-caught',result.returncode!=0 and 'AssertionError:' in result.stderr and 'ERROR:' not in result.stderr,summary=' '.join(result.stderr.splitlines()[-3:]))
finally:
 print(json.dumps(checks, indent=2))
 print(key,stage,[(k,v['pass']) for k,v in checks.items()])
