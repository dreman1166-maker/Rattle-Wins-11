#!/usr/bin/env python3
"""test_security.py - the findings of docs/m5-audit.md stay fixed: links and std::fs::remove_dir_all, pipes,
the runtime's --portable fallbacks (tests/m5/runtime.c); what a built .exe loads and how it is protected; the
environment that MSVC gets; names of devices, folders with any letters, and two builds at a time; what the
drivers run, read, overwrite and pass on.
usage: test_security.py COMPILER HOME      (as for stage2/run.py)      Exit 0 only if nothing failed."""
import sys, os, re, shutil, subprocess, struct, msvcrt
import _winapi
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv
TOP = os.path.join(ROOT, 'out', 'tests', 'security')
bad = []

def check(what, ok, more=''):
    print('%s %s%s' % ('ok  ' if ok else 'FAIL', what, '' if ok else ': ' + str(more)[-1500:]), flush=True)
    if not ok:
        bad.append(what)

def fresh(name):
    d = os.path.join(TOP, name)
    os.makedirs(d)
    return d

def tree(d):
    os.makedirs(os.path.join(d, 'outside'))
    with open(os.path.join(d, 'outside', 'keep.txt'), 'w') as f:
        f.write('precious')

def run(*words, **more):
    return subprocess.run(words, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **more)

def rattle(source, work, *options, **more):
    return run(sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--compiler', sys.argv[1], '--home', sys.argv[2], '--work', work, *options, source, **more)

def runtime():
    d, tc = fresh('runtime'), winenv.toolchain()
    # rattle_fast_rt.c and rattle_fast.h both define the enums and rt_ helpers: only what is new of the header
    with open(os.path.join(ROOT, 'runtime', 'rattle_fast.h'), encoding='utf-8') as f:
        h = f.read()
    a, b = h.index('/* POPCNT is no part'), h.index('/* a * b + c + d as the low half')
    part = h[a:b].replace('rt_die("neg overflow")', 'rt_die("neg overflow")')
    with open(os.path.join(d, 'rattle_fast.h_'), 'w', encoding='utf-8') as f:
        f.write(part)
    r = run(tc.tool('cl.exe'), '/nologo', '/O2', '/MT', '/fp:precise', '/I' + d, '/I' + winenv.RUNTIME, os.path.join(ROOT, 'tests', 'm5', 'runtime.c'),
            '/Fe:runtime.exe', '/link', '/NODEFAULTLIB:oldnames.lib', 'kernel32.lib', 'advapi32.lib', env=tc.env(), cwd=d)
    if r.returncode:
        return check('runtime.c compiles', False, r.stdout.decode('utf-8', 'replace'))
    at = os.path.join(d, 'files')
    os.makedirs(at)
    tree(at)
    _winapi.CreateJunction(os.path.join(at, 'outside'), os.path.join(at, 'link'))
    os.makedirs(os.path.join(at, 'b', 'c'))
    _winapi.CreateJunction(os.path.join(at, 'b', 'c'), os.path.join(at, 'jump'))
    os.removedirs(os.path.join(at, 'b', 'c'))               # (runtime.c makes it)
    r = run(os.path.join(d, 'runtime.exe'), cwd=at, timeout=120)
    out = r.stdout.decode('utf-8', 'replace')
    print(out.strip())
    ran = re.search(r'checks=(\d+) fail=0', out)
    check('the runtime\'s own checks', r.returncode == 0 and ran and int(ran.group(1)) >= 398, out)      # as many as there are, or more

def remove_tree():
    d = fresh('remove_tree')
    r = rattle(os.path.join(ROOT, 'tests', 'm5', 'remove_tree.rt'), os.path.join(d, 'w'), '--build-only')
    if r.returncode:
        return check('remove_tree.rt compiles', False, r.stdout)
    at = os.path.join(d, 'files')
    tree(at)
    os.makedirs(os.path.join(at, 'victim', 'a', 'b'))
    with open(os.path.join(at, 'victim', 'a', 'b', 'c.txt'), 'w') as f:
        f.write('x')
    for n in ('link', os.path.join('a', 'link'), os.path.join('a', 'b', 'back')):
        _winapi.CreateJunction(os.path.join(at, 'victim' if n.endswith('back') else 'outside'), os.path.join(at, 'victim', n))
    # what an ordinary tree has: many files, read-only ones (.git), long paths, names that Win32 would shorten
    v = '\\\\?\\' + os.path.join(at, 'victim')
    for i in range(1500):
        with open(os.path.join(v, 'a', 'f%d' % i), 'w') as f:
            pass
    os.makedirs(os.path.join(v, *['forty-characters-long-and-a-few-more-too'] * 9))
    for n in ('dot.', 'space ', 'nul', 'read-only'):
        with open(os.path.join(v, n), 'w') as f:
            pass
    os.chmod(os.path.join(v, 'read-only'), 0o400)
    exe = os.path.join(d, 'w', 'remove_tree.exe')
    r = run(exe, cwd=at, timeout=60)
    check('remove_dir_all removes the tree', r.returncode == 0 and not os.path.exists(os.path.join(at, 'victim')), (r.returncode, r.stdout))
    check('and nothing behind its junctions', os.path.exists(os.path.join(at, 'outside', 'keep.txt')))
    # the tree itself is a link: the link goes, and no more
    _winapi.CreateJunction(os.path.join(at, 'outside'), os.path.join(at, 'victim'))
    r = run(exe, cwd=at, timeout=60)
    check('remove_dir_all of a junction', r.returncode == 0 and not os.path.lexists(os.path.join(at, 'victim'))
          and os.path.exists(os.path.join(at, 'outside', 'keep.txt')), (r.returncode, r.stdout))

def headers(exe):
    """(DLLs, DllCharacteristics, DependentLoadFlags) of a 64-bit image"""
    with open(exe, 'rb') as f:
        b = f.read()
    u16, u32 = (lambda at: struct.unpack_from('<H', b, at)[0]), (lambda at: struct.unpack_from('<I', b, at)[0])
    o = u32(60) + 24
    sections = o + u16(o - 4)
    def raw(rva):
        for s in range(sections, sections + 40 * u16(o - 18), 40):
            if u32(s + 12) <= rva < u32(s + 12) + u32(s + 16):
                return rva - u32(s + 12) + u32(s + 20)
    at, dlls = raw(u32(o + 120)), []
    while u32(at + 12):
        n = raw(u32(at + 12)); dlls.append(b[n:b.index(b'\0', n)].decode().lower()); at += 20
    config = u32(o + 112 + 80)
    return sorted(dlls), u16(o + 70), u16(raw(config) + 78) if config else None

def image():
    d = fresh('image')
    # variables that would change what cl and link do, and a cl.exe that must not be the one that runs
    with open(os.path.join(d, 'cl.exe'), 'wb') as f:
        f.write(b'not a program')
    env = dict(os.environ, CL='/DNONSENSE /Zs', _CL_='/Zs', LINK='/NOENTRY /DLL', _LINK_='/DLL', PATH=d + ';' + os.environ['PATH'])
    r = rattle(os.path.join(ROOT, 'examples', 'hello.rt'), os.path.join(d, 'w'), '--portable', env=env, cwd=d)
    exe = os.path.join(d, 'w', 'hello.exe')
    if not (check('a build does not take options from CL and LINK', r.returncode == 0 and r.stdout.replace(b'\r', b'') == b'hello\n', r.stdout) or os.path.exists(exe)):
        return
    dlls, traits, load = headers(exe)
    check('it imports kernel32 only', dlls == ['kernel32.dll'], dlls)
    check('ASLR with high entropy, and NX', traits & 0x160 == 0x160, hex(traits))
    check('it loads DLLs from System32 only', load == 0x800, load)
    with open(exe, 'rb') as f:
        b = f.read().lower()
    me = [w.encode() for w in (os.environ.get('USERNAME', '').lower(), os.environ.get('COMPUTERNAME', '').lower(), ROOT.lower()) if w]
    check('it names no user, PC or folder', not [w for w in me if w in b or w.decode().encode('utf-16-le') in b])
    if os.path.basename(sys.argv[1]).lower() == 'rattle.exe':
        dlls, traits, load = headers(sys.argv[1])
        check('the compiler: ASLR, NX, System32 only', traits & 0x160 == 0x160 and load == 0x800, (dlls, hex(traits), load))
        with open(sys.argv[1], 'rb') as f:
            b = f.read()
        homes = set(re.findall(rb'/(?:home|Users)/[A-Za-z0-9._-]+/', b))
        check('the compiler names no home folder', not homes and not [w for w in me[2:] if w in b.lower()], homes)

def names():
    d = fresh('any name \u00e9\u65e5\u672c & (1)')
    for n in ('con', 'nul', 'two words'):
        shutil.copy(os.path.join(ROOT, 'examples', 'hello.rt'), '\\\\?\\' + os.path.join(d, n + '.rt'))
    with ThreadPoolExecutor(3) as ex:
        for n, r in zip(('con', 'nul', 'two words'), ex.map(lambda n: rattle('\\\\?\\' + os.path.join(d, n + '.rt') if n == 'nul' else os.path.join(d, n + '.rt'), os.path.join(d, 'w ' + n), '--portable'), ('con', 'nul', 'two words'))):
            check('a program called %s.rt in a folder with any letters' % n, r.returncode == 0 and b'hello' in r.stdout, r.stdout)

def together():
    d = fresh('together')
    w = os.path.join(d, 'w')
    os.makedirs(w)
    with open(os.path.join(w, '.rattle-lock'), 'w') as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        r = rattle(os.path.join(ROOT, 'examples', 'hello.rt'), w)
        check('a second build in the same folder is refused', r.returncode == 2 and b'another build' in r.stdout, r.stdout)
    # one name, two programs, no --work: each gets a folder of its own
    env, exes = dict(os.environ, LOCALAPPDATA=os.path.join(d, 'local')), []
    for n, code in (('p', 3), ('q', 4)):
        os.makedirs(os.path.join(d, n))
        with open(os.path.join(d, n, 'main.rt'), 'w') as f:
            f.write('fn main() -> u8 { %d }\n' % code)
    go = lambda n: run(sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--compiler', sys.argv[1], '--home', sys.argv[2], os.path.join(d, n, 'main.rt'), env=env)
    with ThreadPoolExecutor(2) as ex:
        rs = list(ex.map(go, 'pq'))
    check('two programs called main.rt at the same time', [r.returncode for r in rs] == [3, 4], [(r.returncode, r.stdout) for r in rs])

def wrappers():
    """rattle-run.cmd, rattle-run.ps1 and rattle-win.ps1, as a user of another folder starts them"""
    d = fresh('wrappers')
    system = os.path.join(os.environ['SystemRoot'], 'System32')
    env = {k: v for k, v in os.environ.items() if k.upper() != 'NODEFAULTCURRENTDIRECTORYINEXEPATH'}      # as on most PCs
    for n in ('python.bat', 'python.cmd', 'py.bat', 'where.bat'):
        with open(os.path.join(d, n), 'w') as f:
            f.write('@echo HIJACKED\n')
    r = run(os.path.join(system, 'cmd.exe'), '/d', '/c', os.path.join(ROOT, 'bin', 'rattle-run.cmd'), '--help', cwd=d, env=env)
    check('rattle-run.cmd runs no python of the current folder', r.returncode == 0 and b'usage: run.py' in r.stdout and b'HIJACKED' not in r.stdout, r.stdout)
    r = run(os.path.join(system, 'cmd.exe'), '/d', '/c', os.path.join(ROOT, 'bin', 'rattle-run.cmd'), '--help', cwd=d, env=dict(env, PATH=system))
    check('and says so if there is none', r.returncode == 2 and b'no python.exe' in r.stdout, (r.returncode, r.stdout))
    with open(os.path.join(d, 'words.rt'), 'w', newline='\n') as f:
        f.write('fn main() -> u8 {\n    for a in std::env::args().skip(1) { println!("[{}]", a); }\n    7\n}\n')
    shell = [os.path.join(system, 'WindowsPowerShell', 'v1.0', 'powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass']
    q = lambda s: "'" + s.replace("'", "''") + "'"
    words = ['say "hi"', 'C:\\my dir\\', '', 'a\\"b', '-a.b', '\u00e9\u65e5', 'end']
    options = ['--compiler', sys.argv[1], '--home', sys.argv[2], '--work', os.path.join(d, 'w'), os.path.join(d, 'words.rt'), '--']
    script = os.path.join(d, 'go.ps1')
    with open(script, 'w', encoding='utf-8-sig') as f:
        f.write('& %s %s\nexit $LASTEXITCODE\n' % (q(os.path.join(ROOT, 'bin', 'rattle-run.ps1')), ' '.join(map(q, options + words))))
    r = run(*shell, '-File', script, cwd=d)
    got = r.stdout.replace(b'\r', b'').decode('utf-8', 'replace').splitlines()
    check('rattle-run.ps1 passes on every word as it is', r.returncode == 7 and got == ['[%s]' % w for w in words], (r.returncode, got))
    r = run(*shell, '-File', os.path.join(ROOT, 'bin', 'rattle-run.ps1'), cwd=d)
    check('and none', r.returncode == 2 and b'usage: run.py' in r.stdout, (r.returncode, r.stdout))
    with open(script, 'w', encoding='utf-8-sig') as f:
        f.write('& %s %s 007 1.50 0x10 1kb a\nexit $LASTEXITCODE\n' % (q(os.path.join(ROOT, 'bin', 'rattle-run.ps1')), ' '.join(map(q, options))))
    r = run(*shell, '-File', script, cwd=d)
    check('numbers too', r.returncode == 7 and r.stdout.replace(b'\r', b'').split() == [b'[007]', b'[1.50]', b'[0x10]', b'[1kb]', b'[a]'], (r.returncode, r.stdout))
    with open(script, 'w', encoding='utf-8-sig') as f:
        f.write("& %s x.rt ('x' * 13000)\nexit $LASTEXITCODE\n" % q(os.path.join(ROOT, 'bin', 'rattle-run.ps1')))
    r = run(*shell, '-File', script, cwd=d)
    check('and says so if they are too long', r.returncode == 2 and b'too long' in r.stdout and b'Traceback' not in r.stdout, (r.returncode, r.stdout))
    # no Python; and only Windows' own python.exe, which is none
    ps = os.path.join(ROOT, 'bin', 'rattle-run.ps1')
    r = run(*shell, '-File', ps, '--help', cwd=d, env=dict(env, PATH=system))
    check('rattle-run.ps1 without Python', r.returncode == 2 and b'no python.exe' in r.stdout, (r.returncode, r.stdout))
    stub, py = os.path.join(d, 'stub'), shutil.which('py.exe')
    os.makedirs(stub)
    shutil.copy(os.path.join(system, 'where.exe'), os.path.join(stub, 'python.exe'))
    for what, words2 in (('.cmd', (os.path.join(system, 'cmd.exe'), '/d', '/c', os.path.join(ROOT, 'bin', 'rattle-run.cmd'))), ('.ps1', (*shell, '-File', ps))):
        r = run(*words2, '--help', cwd=d, env=dict(env, PATH=stub + ';' + system))
        check('rattle-run%s: a python.exe that is none' % what, r.returncode == 2 and b'no python.exe' in r.stdout, (r.returncode, r.stdout))
        if py:
            r = run(*words2, '--help', cwd=d, env=dict(env, PATH=';'.join((stub, system, os.path.dirname(py)))))
            check('and py.exe beside it', r.returncode == 0 and b'usage: run.py' in r.stdout, (r.returncode, r.stdout))
    # rattle-win.ps1 has the default compiler, which a clone may not have: a stand-in for bin/ that builds with this one
    top = os.path.join(d, 'clone')
    os.makedirs(os.path.join(top, 'bin'))
    shutil.copy(os.path.join(ROOT, 'rattle-win.ps1'), top)
    with open(os.path.join(top, 'bin', 'rattle-run.ps1'), 'w', encoding='utf-8-sig') as f:
        f.write('& %s %s @args\nexit $LASTEXITCODE\n' % (q(os.path.join(ROOT, 'bin', 'rattle-run.ps1')), ' '.join(map(q, options[:4]))))
    r = run(*shell, '-File', os.path.join(top, 'rattle-win.ps1'), os.path.join(d, 'words.rt'), '-Run', cwd=d, env=dict(env, LOCALAPPDATA=os.path.join(d, 'local')))
    os.makedirs(os.path.join(d, 'my.v2', 'src'))
    shutil.copy(os.path.join(ROOT, 'examples', 'hello.rt'), os.path.join(d, 'my.v2', 'src', 'main.rt'))
    r2 = run(*shell, '-File', os.path.join(top, 'rattle-win.ps1'), os.path.join(d, 'my.v2') + '\\', '-OutDir', os.path.join(d, 'o'), cwd=d, env=dict(env, LOCALAPPDATA=os.path.join(d, 'local')))
    check('rattle-win.ps1 names the .exe after the folder', r2.returncode == 0 and os.listdir(os.path.join(d, 'o')) == ['my.v2.exe'], (r2.returncode, r2.stdout))
    check('rattle-win.ps1 -Run ends with the exit code of the program', r.returncode == 7 and b'exit 7' in r.stdout, (r.returncode, r.stdout))

RACE = """import sys, os
sys.path[:0] = [r'%(root)s\\stage2', r'%(root)s\\tools']
import launch, run
real = launch.run
def hooked(words, **more):
    if words[1] == 'mir':
        with open(r'%(file)s', 'w') as f: f.write(%(text)r)
    return real(words, **more)
launch.run = hooked
sys.argv = ['run.py'] + %(words)r
sys.exit(run.main())
"""
def changed():
    """a file of the program is saved between the proof and the MIR"""
    d = fresh('changed')
    a, b = 'pub fn hi() { println!("A"); }\n', 'pub fn hi() { println!("B"); }\n'
    os.makedirs(os.path.join(d, 'far'))
    for n in ('one', 'upper', 'deep', 'linked', 'whole/src'):
        os.makedirs(os.path.join(d, n))
        with open(os.path.join(d, n, 'main.rt'), 'w') as f:
            f.write('mod outer { pub mod inner; }\nfn main() { outer::inner::hi(); }\n' if n == 'deep' else 'mod helper;\nfn main() { helper::hi(); }\n')
    os.makedirs(os.path.join(d, 'deep', 'outer'))
    with open(os.path.join(d, 'linked', 'main.rt'), 'w') as f:
        f.write('mod outer { pub mod inner; }\nfn main() { outer::inner::hi(); }\n')
    _winapi.CreateJunction(os.path.join(d, 'far'), os.path.join(d, 'linked', 'outer'))
    files = {'one': 'one/helper.rt', 'upper': 'upper/helper.RT', 'deep': 'deep/outer/inner.rt', 'linked': 'far/inner.rt', 'whole': 'whole/src/helper.rt'}
    def one(item):
        n, file = item
        file = os.path.join(d, *file.split('/'))
        res = []
        for text in (a, b):
            with open(file, 'w') as f:
                f.write(a)
            words = ['--compiler', sys.argv[1], '--home', sys.argv[2], '--work', os.path.join(d, 'w-' + n), os.path.join(d, n) if n == 'whole' else os.path.join(d, n, 'main.rt')]
            res.append(run(sys.executable, '-c', RACE % {'root': ROOT, 'file': file, 'text': text, 'words': words}))
        return n, res
    with ThreadPoolExecutor(4) as ex:
        for n, (same, other) in ex.map(one, files.items()):
            check('a module of the program (%s) that stays the same' % n, same.returncode == 0 and same.stdout.strip() == b'A', same.stdout)
            check('and one that is saved meanwhile: refused, and no .exe', other.returncode == 2 and b'the source changed' in other.stdout
                  and not [f for f in os.listdir(os.path.join(d, 'w-' + n)) if f.endswith('.exe')], (other.returncode, other.stdout))

def locked():
    """include in a program whose folder has another build's --work, or a file that nobody can read"""
    d = fresh('locked')
    os.makedirs(os.path.join(d, 'p', 'other'))
    for n, text in (('main.rt', 'mod helper;\nfn main() { helper::hi(); }\n'), ('helper.rt', '// include\npub fn hi() { println!("A"); }\n')):
        with open(os.path.join(d, 'p', n), 'w') as f:
            f.write(text)
    with open(os.path.join(d, 'p', 'other', '.rattle-lock'), 'w') as one, open(os.path.join(d, 'p', 'held.txt'), 'w') as two:
        for f in (one, two):
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        r = rattle(os.path.join(d, 'p', 'main.rt'), os.path.join(d, 'w'))
    check('locked files beside the source', r.returncode == 0 and r.stdout.strip() == b'A', (r.returncode, r.stdout))

def folders():
    d, hello = fresh('folders'), os.path.join(ROOT, 'examples', 'hello.rt')
    own = {'data.c': 'int mine;\n', 'u_1.c': 'int mine;\n', 'notes.c': 'not C\n'}
    w = os.path.join(d, 'theirs')
    os.makedirs(w)
    for n, text in own.items():
        with open(os.path.join(w, n), 'w') as f:
            f.write(text)
    r = rattle(hello, w)
    b = run(sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), 'hello', os.path.join(d, 'none.mir'), w)
    kept = {}
    for n in os.listdir(w):
        with open(os.path.join(w, n)) as f:
            kept[n] = f.read()
    check('--work with other files is refused, and they stay', r.returncode == 2 and b.returncode != 0 and b'not a file of this script' in b.stdout and kept == own, (r.stdout, b.stdout, list(kept)))
    # a console with a code page that has not every letter
    env = dict(os.environ, PYTHONIOENCODING='cp1252')
    r = rattle(hello, os.path.join(d, '\u03a9'), env=env)
    check('a work folder that the code page cannot write', r.returncode == 0 and r.stdout.replace(b'\r', b'') == b'hello\n', r.stdout)
    r = rattle(hello, os.path.join(d, '\u03a9'), '--build-only', env=env)
    check('and its name with --build-only', r.returncode == 0 and b'\\u03a9' in r.stdout, r.stdout)

def private():
    """package.py looks for the user's name as a folder, not as part of a word"""
    code = 'import sys; sys.path[:0] = [r"%s"]; import package; w = package.private(); print(bool(w.search(b"administrator")), bool(w.search(b"c:\\\\users\\\\admin\\\\x")))' % os.path.join(ROOT, 'tools')
    r = run(sys.executable, '-c', code, env=dict(os.environ, USERNAME='Admin', USERPROFILE='C:\\nobody', COMPUTERNAME='SOMEPC-1'))
    check('package.py with a user called Admin', r.stdout.split() == [b'False', b'True'], r.stdout)

def running():
    """the program is still running, and is started again, and built again"""
    d = fresh('running')
    with open(os.path.join(d, 'wait.rt'), 'w', newline='\n') as f:
        f.write('fn main() -> u8 {\n    println!("up");\n    let mut s = String::new();\n    let _ = std::io::stdin().read_line(&mut s);\n    5\n}\n')
    words = [sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--compiler', sys.argv[1], '--home', sys.argv[2], '--work', os.path.join(d, 'w'), os.path.join(d, 'wait.rt')]
    first = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        up = first.stdout.readline()
        r = run(*words, input=b'\n')
        check('a second run while the first still runs', up.strip() == b'up' and r.returncode == 5 and r.stdout.strip() == b'up', (up, r.returncode, r.stdout))
    finally:
        first.communicate(b'\n', timeout=60)
    check('and the first ends as it would', first.returncode == 5, first.returncode)
    run(*words, input=b'\n')
    left = [f for f in os.listdir(os.path.join(d, 'w')) if f.startswith('running-')]
    check('its .exe is gone at the next build', not left, left)

def resume():
    """a build for this CPU, then a --portable one that is interrupted and resumed: none of the first's objects"""
    d = fresh('resume')
    if rattle(os.path.join(ROOT, 'examples', 'hello.rt'), os.path.join(d, 'w'), '--build-only').returncode:
        return check('hello.rt compiles', False)
    mir, out = os.path.join(d, 'w', 'hello.mir'), os.path.join(d, 'o')
    build = lambda *o: run(sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), *o, 'hello', mir, out)
    a = build('--tune=native')
    broken = os.path.join(out, 'u_9999.c')
    with open(broken, 'w') as f:
        f.write('#include "rattle_fast.h"\n#error interrupted\n')
    b = build('--portable', '--resume')
    os.remove(broken)
    c = build('--portable', '--resume')
    e = build('--portable', '--resume')
    f = run(sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), '--portable', 'hello', mir, os.path.join(d, 'p'))
    exes = []
    for x in (out, os.path.join(d, 'p')):
        with open(os.path.join(x, 'hello.exe'), 'rb') as h:
            exes.append(h.read())
    check('an interrupted --portable build that is resumed is the portable program', [r.returncode for r in (a, b, c, e, f)] == [0, 1, 0, 0, 0] and exes[0] == exes[1], [r.stdout[-300:] for r in (a, b, c, e, f)])
    check('and --resume compiles nothing twice', b'portable, 0 units' in e.stdout, e.stdout)

def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.argv[1:] = map(os.path.abspath, sys.argv[1:])
    if os.path.isdir(TOP):                    # this script's own, from an earlier run; rmtree goes through no junction
        shutil.rmtree('\\\\?\\' + TOP)
    winenv.profile()
    with ThreadPoolExecutor(6) as ex:
        for f in [ex.submit(t) for t in (runtime, remove_tree, image, names, together, wrappers, changed, locked, folders, private, running, resume)]:
            f.result()
    print('security: fail=%d' % len(bad))
    sys.exit(bool(bad))

if __name__ == '__main__':
    main()
