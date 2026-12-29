"""Opt-in renderer-only LCD benchmark (controller heap is checked in usb_smoke)."""
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from install_device import RawREPL
from mac_helper import SerialConnection

connection=SerialConnection(sys.argv[1])
try:
    repl=RawREPL(connection); repl.enter()
    result=repl.execute('''
import gc, time
import lcd
screen=lcd.Display()
gc.collect()
print('renderer free heap:',gc.mem_free())
for face in ('Helvetica','Courier','Georgia','Menlo'):
 for size in (26,42):
  screen.word('reading','Reading | 1000 WPM | 1/100',True,size=size,face=face)
  samples=[]
  for i in range(12):
   started=time.ticks_us()
   screen.word(('reading','through','the','window')[i%4],'Reading | 1000 WPM | %d/100' % i,True,size=size,face=face)
   samples.append(time.ticks_diff(time.ticks_us(),started))
  gc.collect()
  print(face,size,'us min/avg/max:',min(samples),sum(samples)//len(samples),max(samples),'free:',gc.mem_free())
''')
    print(result,flush=True)
finally:
    connection.write(b'\x02'); time.sleep(.1); connection.write(b'\x04')
    connection.close()
