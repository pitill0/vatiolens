import os, pty, subprocess, tempfile, time, json, sys, signal
from pathlib import Path
binary=sys.argv[1]; raw=Path(sys.argv[2]).read_bytes()[2:]
with tempfile.TemporaryDirectory() as td:
 p=Path(td); link=p/'serial'; log=p/'stderr'; out=p/'stdout'
 m,s=pty.openpty(); link.symlink_to(os.ttyname(s))
 with log.open('wb') as err,out.open('wb') as stdout:
  proc=subprocess.Popen([binary,'live','-device',str(link),'-duration','15s'],stdout=stdout,stderr=err)
  try:
   def ready(token):
    until=time.monotonic()+5
    while time.monotonic()<until:
     if token in log.read_text():return
     if proc.poll() is not None:break
     time.sleep(.02)
    raise RuntimeError(log.read_text())
   ready('CONNECTED session=1 ')
   os.write(m,raw[:11]);time.sleep(.03);os.write(m,raw[11:50]);time.sleep(.15)
   os.close(m);os.close(s)
   m,s=pty.openpty();link.unlink();link.symlink_to(os.ttyname(s))
   ready('CONNECTED session=2 ')
   os.write(m,raw[50:100]);time.sleep(.15)
   proc.send_signal(signal.SIGTERM);assert proc.wait(timeout=3)==0
   rows=[json.loads(l) for l in out.read_text().splitlines()]
   assert [r['session'] for r in rows]==[1,1,2,2],rows
   assert [r['offset'] for r in rows]==[0,25,0,25],rows
   assert all(r['sign_convention']=='unverified' and r['timestamp_utc'] for r in rows)
   print(log.read_text());print('PTY_FRAGMENTATION_RECONNECT_SIGTERM=PASS')
  finally:
   if proc.poll() is None:proc.kill();proc.wait()
   os.close(m);os.close(s)
