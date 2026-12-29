"""Back up, upload and verify the isolated Tempo firmware via MicroPython raw REPL."""
import argparse
import base64
import glob
import json
import os
from pathlib import Path
import select
import subprocess
import time

from mac_helper import SerialConnection

ROOT = Path(__file__).resolve().parent


class RawREPL:
    def __init__(self, connection):
        self.connection = connection
        self.pending = b''

    def until(self, marker, timeout=8):
        deadline = time.monotonic() + timeout
        while marker not in self.pending:
            if time.monotonic() > deadline:
                raise TimeoutError('No response from MicroPython raw REPL')
            if select.select([self.connection.fd], [], [], .05)[0]:
                self.pending += os.read(self.connection.fd, 4096)
        output, _, self.pending = self.pending.partition(marker)
        return output

    def enter(self):
        self.connection.write(b'\r\x03\x03')
        time.sleep(.2)
        self.connection.write(b'\r\x01')
        self.until(b'raw REPL; CTRL-B to exit\r\n>')
        # Empty Ctrl-D soft-resets in raw mode, freeing the prior app's heap.
        self.connection.write(b'\x04')
        self.until(b'raw REPL; CTRL-B to exit\r\n>')

    def execute(self, code):
        data = code.encode()
        for start in range(0, len(data), 128):
            self.connection.write(data[start:start + 128])
            time.sleep(.005)
        self.connection.write(b'\x04')
        self.until(b'OK')
        output = self.until(b'\x04')
        error = self.until(b'\x04')
        self.until(b'>')
        if error:
            raise RuntimeError(error.decode(errors='replace'))
        return output.decode().strip()

    def read_file(self, name):
        code = ("import binascii\ntry:\n f=open(%r,'rb')\n while True:\n  chunk=f.read(512)\n  if not chunk: break\n  print(binascii.b2a_base64(chunk).decode().strip())\n f.close()\nexcept OSError:\n print('MISSING')" % name)
        result = self.execute(code)
        return None if result == 'MISSING' else b''.join(base64.b64decode(line) for line in result.splitlines())

    def write_file(self, name, data):
        if self.read_file(name) == data:
            return
        self.execute("f=open(%r,'wb'); f.close()" % name)
        for start in range(0, len(data), 384):
            encoded = base64.b64encode(data[start:start + 384]).decode()
            self.execute("import binascii\nf=open(%r,'ab'); f.write(binascii.a2b_base64(%r)); f.close()" % (name, encoded))
        if self.read_file(name) != data:
            raise RuntimeError('Upload verification failed: ' + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port')
    args = parser.parse_args()
    ports = glob.glob('/dev/cu.usbmodem*')
    if not args.port and len(ports) != 1:
        parser.error('Specify --port. Found: ' + ', '.join(ports))
    port = args.port or ports[0]
    busy = subprocess.run(['lsof', '-t', port], capture_output=True, text=True)
    if busy.stdout.strip():
        parser.error('USB port is busy. Close Thonny and the Mac helper first.')
    backup = ROOT / 'device_backups' / time.strftime('%Y%m%d-%H%M%S')
    backup.mkdir(parents=True)
    connection = SerialConnection(port)
    repl = RawREPL(connection)
    try:
        repl.enter()
        print('Board:', repl.execute('import os; print(os.uname())'))
        repl.execute('import gc; gc.collect()')
        fonts = sorted((ROOT / 'device' / 'fonts').glob('*.bin'))
        if len(fonts) != 29:
            raise RuntimeError('Build the LCD fonts first: python3 build_fonts.py')
        files = ['fonts/' + p.name for p in fonts] + ['config.py', 'lcd.py', 'main.py']
        repl.execute("import os\nif 'fonts' not in os.listdir(): os.mkdir('fonts')")
        for name in files:
            old = repl.read_file(name)
            output = backup / name
            output.parent.mkdir(parents=True, exist_ok=True)
            if old is not None:
                output.write_bytes(old)
            (backup / (name + '.status')).write_text('present' if old is not None else 'absent')
        print('Original board files backed up to', backup, flush=True)
        changed = []
        for index, name in enumerate(files):
            data = (ROOT / 'device' / name).read_bytes()
            if repl.read_file(name) == data:
                print('Unchanged %d/%d: %s' % (index+1, len(files), name), flush=True)
                continue
            changed.append(name)
            repl.write_file(name + '.tempo_new', data)
            if name.endswith('.py'):
                repl.execute("compile(open(%r).read(), %r, 'exec')" % (name + '.tempo_new', name))
            print('Verified %d/%d: %s' % (index+1, len(files), name), flush=True)
            repl.execute('import gc; gc.collect()')
        # Commit the entry point last, after every resource is staged/verified.
        for name in changed:
            repl.execute("import os\nos.rename(%r, %r)" % (name + '.tempo_new', name))
        print('Firmware uploaded, compiled on Pico and verified byte-for-byte.')
        connection.write(b'\x02')
        time.sleep(.1)
        connection.write(b'\x04')
        print('Pico restarted. Run mac_helper.py now.')
    finally:
        connection.close()


if __name__ == '__main__':
    main()
