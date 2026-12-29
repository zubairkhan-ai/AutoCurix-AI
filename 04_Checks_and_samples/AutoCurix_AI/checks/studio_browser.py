"""Exercise the shipped UI in a disposable Chromium profile on an isolated server only."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phoenix.studio import Config, Handler, Server, Studio


def browser():
    for name in ('msedge', 'chrome', 'google-chrome', 'chromium'):
        if path := shutil.which(name):
            return path
    for base in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        for relative in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
            if os.getenv(base) and (path := Path(os.environ[base]) / relative).is_file():
                return str(path)
    raise SystemExit('UI check needs Microsoft Edge or Chrome on this computer.')


# Appended by this test server to the served JavaScript, never enabled by Studio.
PROBE = r"""
;(async function probe(){
 const wait=async check=>{
  for(let i=0;i<500;i++){
   if(check())return;
   await new Promise(resolve=>setTimeout(resolve,100));
  }
  throw Error('Timeout '+check+' '+document.body.innerText.slice(-580));
 };
 function hit(q){ document.querySelector(q).click(); }
 function layout(){
  if(document.documentElement.scrollWidth>innerWidth+2)throw Error('Overflow '+page);
 }
 let result='ok';
 try{
  await wait(()=>document.querySelectorAll('.starter').length===4);
  await wait(()=>document.querySelectorAll('.brand img,.hero img').length===2 &&
     [...document.querySelectorAll('.brand img,.hero img')].every(img=>img.complete&&img.naturalWidth>0));
  if(!document.title.includes('AutoCurix AI'))throw Error('Brand title missing');
  layout();
  hit('nav [data-page=Chat]');
  await wait(()=>$('#ask'));layout();
  if(!document.querySelector('aside [data-act=newchat]')||!$('#uMode').closest('.chatBox')||
     !document.querySelector('.chatBox [data-act=upload]'))throw Error('Chat controls misplaced');
  if(document.querySelectorAll('.starters9 [data-act=guide]').length!==4)throw Error('Missing domain selection');
  hit('.starters9 [data-key="0"]');
  await wait(()=>$('#guideFile'));
  $('#guideFile').value='sample.csv';
  $('#guideFile').dispatchEvent(new Event('change',{bubbles:true}));
  await wait(()=>$('#guideTarget'));
  $('#guideTarget').value='b';
  hit('#guide9 [data-key="2"]');
  if($('#ask').value!=='Analyze sample.csv then train a classifier with target b')throw Error('Target prompt missing');
  hit('#chatOptions summary');
  if(!$('#chatOptions').open)throw Error('Tools unavailable');
  hit('#chatOptions summary');
  $('#ask').value='Analyze sample.csv then draft a summary email';
  hit('[data-act=ask]');
  await wait(()=>$('#wfCheck')&&!posting);
  if($('#ask').getBoundingClientRect().bottom>innerHeight||$('#ask').getBoundingClientRect().top<0)throw Error('Composer out of view');
  if(!$('#assistReview').textContent.includes('3 execution steps'))throw Error('Assistant routing failed');
  layout();
  hit('#wfCheck');hit('[data-act=uRun]');
  await wait(()=>$('#messages')?.textContent.includes('3 of 3 steps checked')&&!document.querySelector('[data-act=wfStop]')&&!posting);
  layout();
  const search=$('#chatSearch');
  search.value='unmatched-query';
  search.dispatchEvent(new Event('input',{bubbles:true}));
  if(!$('#chatList button')?.hidden)throw Error('Search did not filter');
  search.value='';
  search.dispatchEvent(new Event('input',{bubbles:true}));
  if($('#chatList button').hidden)throw Error('Chat history missing');
  $('#ask').value='Profile it';
  hit('[data-act=ask]');
  await wait(()=>$('#wfCheck')&&!posting);
  if(!$('#assistReview').textContent.includes('sample.csv'))throw Error('Missing local follow-up');
  hit('[data-act=uDismiss]');
  $('#ask').value='Analyze sample.csv then train a classifier with target B';
  hit('[data-act=ask]');
  await wait(()=>$('#wfCheck')&&!posting);
  hit('#wfRisk');hit('#wfCheck');hit('[data-act=uRun]');
  await wait(()=>document.querySelector('[data-act=uRetry]')&&!posting);
  hit('[data-act=uRetry]');
  await wait(()=>$('#assistReview')?.textContent.includes('Recovery planner')&&!posting);
  if($('#wfCheck').checked)throw Error('Unexpected approval carry-over');
  layout();
  hit('[data-act=uDismiss]');
  $('#ask').value='Mere Python code calc.py mein error find karke fix karo';
  hit('[data-act=ask]');
  await wait(()=>$('#wfCheck')&&!posting);
  if(!$('#assistReview').textContent.includes('5 arithmetic examples'))throw Error('Missing tests');
  hit('#wfRisk');hit('#wfCheck');hit('[data-act=uRun]');
  await wait(()=>$('#messages')?.textContent.includes('Arithmetic examples passed: 5')&&!posting);
  if(!$('#messages').textContent.includes('return a + b'))throw Error('Missing corrected operator');
  layout();
  hit('nav [data-page=Agent]');
  await wait(()=>$('#goal'));layout();
  $('#goal').value='Analyze dataset marked.csv';
  hit('[data-act=discover]');await wait(()=>$('#jobRecovery')&&!agentWorking);
  if(!$('#consent .trace13')?.textContent.includes('UTF-32'))throw Error('Missing standalone recovery trace');
  hit('#jobRecovery');hit('#jobConfirm');hit('[data-act=execute]');
  await wait(()=>document.querySelector('main').textContent.includes('Standalone audit checked')&&!agentWorking);
  layout();
  $('#goal').value='Analyze dataset sample.csv';
  hit('[data-act=discover]');await wait(()=>$('#jobConfirm')&&!agentWorking);
  hit('#jobConfirm');hit('[data-act=execute]');
  await wait(()=>jobs[0]?.name==='sample.csv'&&jobs[0]?.status==='checked'&&document.querySelector('main').textContent.includes('numeric_mean')&&!agentWorking);
  layout();
  hit('nav [data-page=Workflows]');
  await wait(()=>$('#wfGoal'));layout();
  if($('#wfMode').value!=='concepts')throw Error('Studio 7 mode missing');
  if(!$('#wfSkills13').checked)throw Error('Studio 13 disabled');
  if(!$('#wfEnhanced').checked)throw Error('Studio 12 disabled');
  $('#wfGoal').value='Analyze separated.csv';
  hit('[data-act=wfPlan]');
  await wait(()=>$('.repair12')&&!flowBusy);
  if(!$('.trace13')?.textContent.includes('UTF-32'))throw Error('Missing planner trace');
  if($('#wfRiskLabel').hidden||!$('.repair12').textContent.includes('semicolon'))throw Error('Missing recovery review');
  layout();
  const beforeCSV=flowHistory[0]?.id;
  hit('#wfRisk');hit('#wfCheck');hit('[data-act=wfRun]');
  await wait(()=>flowHistory[0]?.id!==beforeCSV&&flowHistory[0]?.status==='checked'&&!flowBusy);
  if(!flowHistory[0].stages[0].recovery12)throw Error('Recovery evidence missing');
  $('#wfGoal').value='Analyze sample.csv then train a classifier with target B';
  hit('[data-act=wfPlan]');
  await wait(()=>$('#wfRisk')&&!flowBusy);
  if($('#wfRiskLabel').hidden||!$('#wfReview').textContent.includes('B → b'))throw Error('Prediction missing');
  layout();
  $('#wfGoal').value='Analyze sample.csv then draft a summary email';
  $('#wfGoal').dispatchEvent(new Event('input',{bubbles:true}));
  hit('[data-act=wfPlan]');
  await wait(()=>$('#wfCheck')&&!flowBusy);layout();
  const beforeSummary=flowHistory[0]?.id;
  hit('#wfCheck');hit('[data-act=wfRun]');
  await wait(()=>flowHistory[0]?.id!==beforeSummary&&flowHistory[0]?.status==='checked'&&!flowBusy);
  if(!flowHistory[0].stages[2].output.body.includes('missing'))throw Error('Missing upstream data');
  if(!$('#wfRecords [data-act=wfText]') || !$('#wfRecords').textContent.includes('Workflow report'))throw Error('Report missing');
  if(!$('#wfEval').textContent.includes('Mean step time'))throw Error('Performance missing');
  hit('#wfRecords [data-act=kgOpen]');
  await wait(()=>$('#kgMap g'));
  if(kgData.item.kind!=='workflow'||!kgData.nodes.some(n=>n.label==='sample.csv'))throw Error('Missing CSV node');
  layout();
  const canvas=$('#kgMap'), diagram=$('#kgMap svg');
  const bounds=()=>diagram.getBoundingClientRect();
  const original=bounds().width;
  if(original<180||bounds().height<200)throw Error('Graph constrained to icon size');
  hit('[data-act=kgIn]');
  if(bounds().width<original*1.2)throw Error('Graph did not zoom');
  hit('[data-act=kgFit]');
  if(bounds().width>canvas.clientWidth+1||bounds().height>canvas.clientHeight+1)
   throw Error('Graph does not fit the viewport');
  hit('[data-act=kgReset]');
  if(Math.abs(bounds().width-original)>1)throw Error('Reset failed');
  $('#kgMap g[data-key="2"]').dispatchEvent(new MouseEvent('click',{bubbles:true}));
  if(!$('#kgInfo').textContent.includes('sample.csv'))throw Error('Missing inspector');
  layout();
  hit('nav [data-page=Home]');await wait(()=>$('[data-act=sample]'));
  hit('[data-act=sample]');
  await wait(()=>$('#confirm')&&!posting);
  layout();
  hit('#confirm');hit('[data-act=start]');
  for(let i=0;i<4;i++){
   await wait(()=>!posting&&run.status==='review_required'&&!run.busy&&run.progress.calls===2*i+1);
   layout();
   hit('#confirm');hit('[data-act=accept]');
  }
  await wait(()=>run.status==='verified'&&run.progress.calls===8&&!posting);
  layout();
  hit('[data-act=related]');
  await wait(()=>document.querySelectorAll('.branch').length===4);
  layout();
  hit('.vertex summary');
  hit('[data-act=incidents]');
  await wait(()=>$('.trace g'));
  layout();
  $('.trace g').dispatchEvent(new MouseEvent('click',{bubbles:true}));
  hit('nav [data-page=Learning]');
  await wait(()=>$('#source'));
  if(sample){
   $('#source').value='active';
   $('#source').dispatchEvent(new Event('change',{bubbles:true}));
  }
  await wait(()=>$('#learning11'));
  if(!$('#neural13')?.textContent.includes('distinct inputs'))throw Error('Missing neural dashboard');
  if(!$('#skills13')?.textContent.includes('UTF-32'))throw Error('Missing shared skill metrics');
  if(!$('#recoveries12')?.textContent.includes('semicolon'))throw Error('Missing Studio 12 metrics');
  if(!$('#learning11').textContent.includes('Ranked recovery strategies'))throw Error('Missing learning dashboard');
  layout();
  if(!sample){
   $('#source').value='sample';
   $('#source').dispatchEvent(new Event('change',{bubbles:true}));
  }
  await wait(()=>$('progress'));
  layout();
  hit('nav [data-page=History]');
  await wait(()=>$('main .tile'));
  hit('main .tile');
  await wait(()=>page==='Archive'&&$('.timeline'));
  if($('#confirm'))throw Error('History has approval controls');
  hit('.new');await wait(()=>$('#prompt'));
  hit('#back');await wait(()=>$('.timeline'));
  layout();
 }catch(e){result=String(e);}
 await fetch('/probe',{method:'POST',headers:{'X-Studio':token},body:result});
})();
"""


class ProbeHandler(Handler):
    def send(self, status, body, mime='application/json'):
        if self.path == '/studio.js' and status == 200:
            body += PROBE.encode()
        return super().send(status, body, mime)

    def do_POST(self):
        if self.path != '/probe':
            return super().do_POST()
        if not self.local() or self.headers.get('X-Studio') != self.server.token:
            return self.send(403, {})
        self.server.verdict = self.rfile.read(min(1024, int(self.headers['Content-Length']))).decode()
        self.send(200, {})
        self.server.done.set()


def check(exe, width):
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        app = Studio(Config(Path(temp) / 'test'))
        (app.cfg.workspace/'sources/calc.py').write_text('def add(a,b): return a-b')
        (app.cfg.workspace/'datasets/marked.csv').write_bytes('~~~\na,b\n2,3\n~~~'.encode('utf-32'))
        (app.cfg.workspace/'datasets/separated.csv').write_bytes('a;b\n1;2\n'.encode('utf-32'))
        (app.cfg.workspace/'datasets/sample.csv').write_text('a,b\n1,2\n')
        with Server(app) as srv:
            srv.RequestHandlerClass = ProbeHandler
            srv.done = Event()
            thread = Thread(target=srv.serve_forever)
            thread.start()
            try:
                args = [exe, '--headless=new', '--disable-gpu', '--no-first-run',
                        '--no-default-browser-check', '--disable-background-networking',
                        '--user-data-dir='+str(Path(temp) / 'profile'),
                        f'--window-size={width},900', 'http://'+srv.host+'/']
                with subprocess.Popen(args) as proc:
                    try:
                        for _ in range(180):
                            if srv.done.wait(1):
                                break
                            if proc.poll() is not None:
                                raise RuntimeError('Browser exited before the UI test completed')
                        if not srv.done.is_set() or srv.verdict != 'ok':
                            raise RuntimeError(getattr(srv, 'verdict', 'UI timeout'))
                        print(f'PASS | Studio UI at requested width {width}, Studio 13.1 standalone and workflow UTF-32 recovery, neural status, metrics, four approved recoveries and local arithmetic repair')
                    finally:
                        if proc.poll() is None:
                            proc.terminate()
            finally:
                srv.shutdown()
                thread.join()
                app.close()


if __name__ == '__main__':
    exe = browser()
    for width in (1440, 390):
        check(exe, width)
