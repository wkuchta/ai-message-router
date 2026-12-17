"""One isolated A/B test. Run on a Linux host with Docker Compose, from 0.6.0.
Usage: python3 scripts/rocky050.py /path/to/0.4.1
Requires unused port 18741/18742, no .env, disposable project, Internet for weights.
"""
import json, os, re, secrets, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

def available():
    return int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])//1024

def log(label,obj):
    data=json.dumps(obj,ensure_ascii=True,separators=(',',':'))
    (out/(version+'-'+label+'.json')).write_text(data+'\n')
    print('R050 '+version+' '+label+' '+data,flush=True)

def dc(*args,body='',limit=120,safe=False):
    global low
    with tempfile.TemporaryFile() as f, tempfile.TemporaryFile() as inp:
        inp.write(body.encode())
        inp.seek(0)
        start=time.monotonic()
        p=subprocess.Popen(cmd+list(args),stdin=inp,stdout=f,stderr=subprocess.STDOUT,env=env)
        try:
            while p.poll() is None:
                low=min(low,available())
                if (low<1024 and not safe) or time.monotonic()-start>limit:
                    raise RuntimeError('RAM limit or timeout: '+str(args[:2]))
                try: p.wait(timeout=1)
                except subprocess.TimeoutExpired: pass
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        f.seek(0)
        text=f.read().decode(errors='replace')
        if p.returncode:
            raise RuntimeError(str(args[:2])+' '+text[-1300:])
        return text.strip()

opener=build_opener(ProxyHandler({}))
def http(path,port=18741,body=None):
    req=Request('http://127.0.0.1:'+str(port)+path,body,{'Content-Type':'application/json'})
    with opener.open(req,timeout=10) as r:
        assert r.status==200
        return r.read()
def count():
    return len(json.loads(http('/api/v1/messages?limit=200',18742))['messages'] or [])
def load(name):
    return json.loads((base/'evaluation'/(name+'.json')).read_text(encoding='utf8'))

runner="""import json,time,sys,benchmark as b
for case in json.load(sys.stdin):
    start=time.monotonic()
    r=b.run_case(case)
    print('ROW',json.dumps([r['id'],r['actual'],r['api_ms'],round(1000*(time.monotonic()-start),1),r['error'],r['model']]),flush=True)
"""
def test():
    start=time.monotonic()
    if version=='0.6.0':
        dc('up','-d',limit=1800)
    else:
        dc('up','-d','--build',limit=1800)
    for i in range(60):
        try:
            ready=json.loads(http('/ready'))
            if ready['status']=='ready': break
        except OSError: pass
        time.sleep(1)
    else: raise RuntimeError('readiness')
    boot=round(1000*(time.monotonic()-start))
    assert json.loads(http('/api/v1/openapi.json'))['info']['version']==version
    for path in ['/health','/','/api/v1/docs']: assert http(path)
    assert count()==0 and http('/',18742)
    try: http('/api/v1/messages',body=b'{"email":"invalid","message":"test"}')
    except HTTPError as e: assert e.code==422
    else: raise RuntimeError('invalid email not rejected')
    assert count()==0
    init=dc('logs','--no-color','model-init')
    model=dc('exec','-T','ollama','ollama','list')
    log('start',dict(ready=ready,up_ms=boot,warmup=re.findall(r'WARMUP result=\w+ ms=\d+',init),
         digest=re.findall(r'qwen3:1.7b\s+(\w+)',model),mail=0,invalid=422,web=200))
    groups=[('examples',load('cases')[:2]),('holdout',load('holdout050')),
            ('control',[r for r in load('validation') if r['kind']=='injection'])]
    sent=0
    for label,group in groups:
        data=dc('exec','-T','api','python','-c',runner,body=json.dumps(group),limit=1200)
        rows=[json.loads(line[4:]) for line in data.splitlines() if line.startswith('ROW ')]
        assert [x[0] for x in rows]==[x['id'] for x in group]
        sent+=sum(x[4] is None for x in rows)
        log(label,[x[:5] for x in rows])
        assert all(x[5]==ready['model'] for x in rows if not x[4])
    tests=dc('exec','-T','api','python','-m','unittest','discover')
    state=[]
    for service in ['api','mailpit','ollama']:
        cid=dc('ps','-q',service)
        info=json.loads(subprocess.check_output(['docker','inspect',cid],env=env))[0]
        state.append([service,info['State']['Running'],info['State']['OOMKilled'],info['RestartCount'],
                      info['HostConfig']['Memory'],info['HostConfig']['NanoCpus']])
    tries=dc('logs','--no-color','api').count('decision attempt=2')
    log('finish',dict(delivered=count(),verified=sent,states=state,min_available_mib=low,
        tests=re.findall('Ran [0-9]+ tests',tests),retries=tries,ready=json.loads(http('/ready'))))
    assert sent==count()

if __name__=='__main__':
    os.umask(0o077)
    base=Path(__file__).resolve().parents[1]
    old=Path(sys.argv[1]).resolve()
    assert sys.flags.optimize==0 and old!=base and available()>3500 and shutil.disk_usage(base).free>6*1024**3
    assert all((root/'docker-compose.yml').is_file() and not (root/'.env').exists() for root in (old,base))
    for port in (18741,18742):
        with socket.socket() as sock: sock.bind(('127.0.0.1',port))
    project='wskz-050-'+secrets.token_hex(5)
    env={k:v for k,v in os.environ.items() if not k.startswith(('COMPOSE_','ROUTER_','OLLAMA_')) and k!='MODEL'}
    env.update(API_PORT='18741',MAILPIT_PORT='18742')
    out=base/'reports'/project
    out.mkdir(parents=True)
    print('PROJECT',project,flush=True)
    try:
        for version,root in [('0.6.0',base),('0.4.1',old)]:
            low=available()
            cmd=['docker','compose','-p',project,'-f',str(root/'docker-compose.yml')]
            dc('config','-q')
            try: test()
            except Exception:
                for service in ['model-init','api','ollama']:
                    print(dc('logs','--tail','5',service,safe=True)[-700:])
                raise
            if root==base: dc('down','--rmi','local',safe=True)
    finally:
        dc('down','--volumes','--rmi','local',safe=True)
        print('REMOVED',project,flush=True)
