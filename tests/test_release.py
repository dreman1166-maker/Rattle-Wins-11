#!/usr/bin/env python3
"""test_release.py - what tools/package.py --release makes: the licenses are in the .zip, SHA256SUMS.txt is right, the
same package gives the same bytes, and install.ps1 installs it, from a folder and as `irm URL | iex`, and refuses what it
should. It installs below out/tests/release only, and leaves the user's PATH alone.
usage: test_release.py COMPILER HOME      (as for stage2/run.py; COMPILER built with --portable)"""
import sys, os, re, hashlib, http.server, shutil, subprocess, threading, winreg, zipfile
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOP = os.path.join(ROOT, 'out', 'tests', 'release')
POWERSHELL = [os.path.join(os.environ['SystemRoot'], 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass']
bad = []

def check(what, ok, more=''):
    print(('ok   ' if ok else 'FAIL ') + what + ('' if ok else ': %s' % (more,)), flush=True)
    if not ok: bad.append(what)
    return ok

def run(*words, **more):
    return subprocess.run(words, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **more)

def path_now():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
        try: return winreg.QueryValueEx(k, 'Path')
        except OSError: return None

def install(to, *words, url='', **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith('RATTLE_WIN_')}
    env.update(RATTLE_WIN_TO=to, RATTLE_WIN_NO_PATH='1', **({'RATTLE_WIN_URL': url} if url else {}))
    return run(*POWERSHELL, *words, env=env, **more)

def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    compiler, home = map(os.path.abspath, sys.argv[1:])
    if os.path.isdir(TOP):                    # this script's own, from an earlier run
        shutil.rmtree('\\\\?\\' + TOP)
    os.makedirs(TOP)
    before = path_now()
    pkg, rel = os.path.join(TOP, 'pkg'), os.path.join(TOP, 'rel')
    r = run(sys.executable, os.path.join(ROOT, 'tools', 'package.py'), '--compiler', compiler, '--home', home, '--release', rel, '--url', 'https://example.com/r', pkg)
    if not check('package.py --release', r.returncode == 0, r.stdout.decode('utf-8', 'replace')):
        sys.exit(1)
    name = 'rattle-win-x64.zip'
    check('a release is three files', sorted(os.listdir(rel)) == ['SHA256SUMS.txt', 'install.ps1', name], os.listdir(rel))
    with open(os.path.join(rel, 'SHA256SUMS.txt'), 'rb') as f: said = f.read()
    is_ = {}
    for n in ('install.ps1', name):
        with open(os.path.join(rel, n), 'rb') as f: is_[n] = hashlib.sha256(f.read()).hexdigest()
    check('SHA256SUMS.txt', said == b''.join(b'%s  %s\n' % (is_[n].encode(), n.encode()) for n in ('install.ps1', name)), said)
    with zipfile.ZipFile(os.path.join(rel, name)) as z:
        names = z.namelist()
        check('all is in the folder rattle-win', all(n.startswith('rattle-win/') and '..' not in n for n in names))
        for n in ('LICENSE', 'NOTICE', 'notices/README.md'):
            with open(os.path.join(ROOT, *n.split('/')), 'rb') as f:
                check('the .zip has ' + n, 'rattle-win/' + n in names and z.read('rattle-win/' + n).replace(b'\r\n', b'\n') == f.read().replace(b'\r\n', b'\n'))
        table = re.findall(r'^\| ([a-z_-]+) \| ([0-9.]+) \| ', z.read('rattle-win/notices/README.md').decode(), re.M)
        check('and the license of every crate', len(table) >= 9 and all(any(n.startswith('rattle-win/notices/crates/%s-%s/' % c) for n in names) for c in table), table)
        sums = dict(reversed(l.split('  ', 1)) for l in z.read('rattle-win/SHA256SUMS').decode().splitlines())
        check('its own SHA256SUMS is of every file', {n[11:] for n in names} - {'SHA256SUMS'} == set(sums) and all(hashlib.sha256(z.read('rattle-win/' + n)).hexdigest() == h for n, h in sums.items()))
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import package
    again = os.path.join(TOP, 'again')
    os.makedirs(again)
    package.release(pkg, again, 'https://example.com/r')
    with open(os.path.join(again, 'SHA256SUMS.txt'), 'rb') as f: check('the same package gives the same bytes', f.read() == said)

    script = os.path.join(rel, 'install.ps1')
    def folder():
        to = os.path.join(TOP, 'to a \u03a9')
        r = install(to, '-File', script)
        ok = r.returncode == 0 and os.path.isfile(os.path.join(to, 'bin', 'rattle.exe'))
        if not check('install.ps1 from its folder', ok, r.stdout): return
        h = run(os.path.join(to, 'bin', 'rattle.exe'), '--help')
        check('the installed rattle.exe --help', h.returncode == 0, h.stdout)
        # (as one line: cmd /c takes the first and the last quote of it away)
        line = '"%s" /d /s /c ""%s" --portable --work "%s" "%s""' % (os.path.join(os.environ['SystemRoot'], 'System32', 'cmd.exe'),
               os.path.join(to, 'bin', 'rattle-run.cmd'), os.path.join(TOP, 'w'), os.path.join(to, 'examples', 'hello.rt'))
        h = subprocess.run(line, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        check('the installed rattle-run', h.returncode == 0 and h.stdout.split() == [b'hello'], h.stdout)
        with open(os.path.join(to, 'old.txt'), 'w'): pass
        r = install(to, '-File', script)
        check('a second one replaces the first', r.returncode == 0 and not os.path.exists(os.path.join(to, 'old.txt')) and os.path.isfile(os.path.join(to, 'bin', 'rattle.exe')), r.stdout)
    def web():
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a): super().__init__(*a, directory=rel)
            def log_message(self, *a): pass
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        at, to = 'http://127.0.0.1:%d' % s.server_port, os.path.join(TOP, 'web')
        r = install(to, '-Command', 'irm %s/install.ps1 | iex; "still here"' % at, url=at)
        s.shutdown()
        check('irm URL/install.ps1 | iex', r.returncode == 0 and b'still here' in r.stdout and os.path.isfile(os.path.join(to, 'bin', 'rattle.exe')), r.stdout)
    def refused():
        broken = os.path.join(TOP, 'broken')
        shutil.copytree(rel, broken)
        with open(os.path.join(broken, name), 'r+b') as f:
            f.seek(1000); b = f.read(1); f.seek(1000); f.write(bytes([b[0] ^ 1]))
        to = os.path.join(TOP, 'none')
        r = install(to, '-File', os.path.join(broken, 'install.ps1'))
        check('a .zip with one bit changed is refused', r.returncode != 0 and b'not the file' in r.stdout and not os.path.exists(to), (r.returncode, r.stdout))
        mine = os.path.join(TOP, 'mine')
        os.makedirs(mine)
        with open(os.path.join(mine, 'keep.txt'), 'w') as f: f.write('keep')
        r = install(mine, '-File', script)
        check('a folder with other files is refused, and they stay', r.returncode != 0 and os.listdir(mine) == ['keep.txt'], (r.returncode, r.stdout))
        r = install(to, '-File', script, url='http://example.com/r')
        check('a place that is not https is refused', r.returncode != 0 and b'not https' in r.stdout and not os.path.exists(to), (r.returncode, r.stdout))
    def path():
        """Add-ToPath, on a key of this test's own"""
        with open(script, encoding='utf-8') as f:
            body = re.search(r'^  function Add-ToPath.*?^  }$', f.read(), re.M | re.S).group(0)
        key = r'Software\rattle-win-test-%d' % os.getpid()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.SetValueEx(k, 'Path', 0, winreg.REG_EXPAND_SZ, r'%USERPROFILE%\bin;C:\x')
        try:
            r = run(*POWERSHELL, '-Command', body + "\nAdd-ToPath 'C:\\new\\bin' '%s'; Add-ToPath 'C:\\new\\bin' '%s'" % (key, key))
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k: got = winreg.QueryValueEx(k, 'Path')
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        check('PATH gets the folder once, and %USERPROFILE% stays as it is', r.stdout.split() == [b'True', b'False'] and got == (r'%USERPROFILE%\bin;C:\x;C:\new\bin', winreg.REG_EXPAND_SZ), (r.stdout, got))
    with ThreadPoolExecutor(4) as ex:
        for f in [ex.submit(t) for t in (folder, web, refused, path)]: f.result()
    left = [n for n in os.listdir(TOP) if '.new-' in n]
    check('no temporary folder is left', not left, left)
    check("the user's PATH is as it was", path_now() == before)
    print('release: fail=%d' % len(bad))
    sys.exit(bool(bad))

if __name__ == '__main__':
    main()
