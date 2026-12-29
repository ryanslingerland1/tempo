"""Opt-in full controller benchmark: full Home versus selection-only redraws."""
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from install_device import RawREPL
from mac_helper import SerialConnection

connection=SerialConnection(sys.argv[1])
try:
    repl=RawREPL(connection); repl.enter()
    print(repl.execute('''
import gc, time, main
app=main.Tempo()
app.settings={'menu_font_size':12}
app.screen='home'
app.resume={'title':'The Example Book','progress':.21,'wpm':300}
app.index=1
gc.collect()
started=time.ticks_us()
app.render()
print('full Home us:',time.ticks_diff(time.ticks_us(),started))
samples=[]
for i in range(10):
 old=app.index
 app.index=2 if old==1 else 1
 started=time.ticks_us()
 app.render_selection(old)
 samples.append(time.ticks_diff(time.ticks_us(),started))
gc.collect()
print('selection us min/avg/max:',min(samples),sum(samples)//len(samples),max(samples),'free heap:',gc.mem_free())
'''),flush=True)
    for size in (10,14,16,12):
        print(repl.execute('''
app.settings['menu_font_size']=%d
app.index=0
gc.collect()
started=time.ticks_us()
app.render()
app.index=1
app.render_selection(0)
gc.collect()
print('menu size',%d,'full + tile transition us:',time.ticks_diff(time.ticks_us(),started),'free heap:',gc.mem_free())
''' % (size,size)),flush=True)
finally:
    connection.write(b'\x02'); time.sleep(.1); connection.write(b'\x04')
    connection.close()
