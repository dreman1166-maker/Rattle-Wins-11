#!/usr/bin/env python3
"""test_tune.py - the auto-tuner (runtime/rattle_tune.c, tools/winenv.py) and the two ways to compile:
  latency   the cached probe takes less than 1 ms, in a process that lives and in a fresh one
  facts     cores, memory, instructions and drives against what other parts of Windows say
  cache     a torn, foreign or missing cache is asked again, never believed; writers do not collide
  scaling   the plan for PCs from a 4 GB tablet to a 64-core workstation, with any amount of it free
  modes     --tune=native and --portable: same results; the portable one needs no newer CPU, and the native
            one says so on a CPU that is too old
usage: test_tune.py COMPILER HOME      (as for stage2/run.py)      Exit 0 only if nothing failed."""
import sys, os, re, ctypes, json, shutil, statistics, subprocess, time
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv
TOP = os.path.join(ROOT, 'out', 'tests', 'tune')
GB = 1 << 30
bad = []

def check(what, ok, more=''):
    print('%s %s%s' % ('ok  ' if ok else 'FAIL', what, '' if ok else ': ' + str(more)[-1500:]), flush=True)
    if not ok:
        bad.append(what)
    return ok

def run(*words, **more):
    return subprocess.run(words, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **more)

def fresh(name):
    d = os.path.join(TOP, name)
    os.makedirs(d)
    return d

def ask(exe, local, *options):
    """rattle-tune.exe's answer, with its cache under `local` (None: no such variable)"""
    env = {k: v for k, v in os.environ.items() if k.upper() != 'LOCALAPPDATA'}
    if local is not None:
        env['LOCALAPPDATA'] = local
    r = run(exe, *options, env=env, timeout=60)
    if r.returncode:
        raise RuntimeError('exit %d: %r' % (r.returncode, r.stdout[-300:]))
    return json.loads(r.stdout.decode('utf-8'))

def latency(exe):
    d, p, t = winenv.tuner(), winenv.Profile(), []
    winenv.profile()
    for _ in range(200):
        t0 = time.perf_counter_ns()
        ok = d.tune_cached(p)
        t.append((time.perf_counter_ns() - t0) / 1e6)
        if not ok:
            return check('the cache is believed', False)
    check('cached probe below 1 ms (median of 200: %.3f ms, worst %.3f)' % (statistics.median(t), max(t)), statistics.median(t) < 1, t)
    local = fresh('latency')
    first = ask(exe, local)
    more = [ask(exe, local) for _ in range(40)]
    us = [m['microseconds'] for m in more]
    check('cached probe of a fresh process below 1 ms (median of 40: %.3f ms, worst %.3f; the first, uncached: %.0f)'
          % (statistics.median(us) / 1000, max(us) / 1000, first['microseconds'] / 1000),
          not first['cached'] and all(m['cached'] for m in more) and statistics.median(us) < 1000, us)
    r = run(sys.argv[1], 'tune')
    check('the compiler has the tuner built in', r.returncode == 0 and json.loads(r.stdout)['msvc'] == winenv.profile().vc, r.stdout)

def facts(exe):
    p, k = winenv.profile(), ctypes.windll.kernel32
    check('logical processors', p.logical == k.GetActiveProcessorCount(0xffff), p.logical)
    check('cores add up', p.physical == p.p_cores + p.e_cores and p.logical == p.p_logical + p.e_logical and 1 <= p.physical <= p.logical,
          [p.physical, p.p_cores, p.e_cores, p.logical, p.p_logical, p.e_logical])
    check('caches', 8 <= p.l1d_kb <= 1024 and p.l2_kb >= p.l1d_kb and p.line in (32, 64, 128), [p.l1d_kb, p.l2_kb, p.l3_kb, p.line])
    for name, feature in (('sse4.2', 38), ('avx', 39), ('avx2', 40)):       # PF_..._INSTRUCTIONS_AVAILABLE
        check('%s as Windows says' % name, bool(p.isa & winenv.ISA[name]) == bool(k.IsProcessorFeaturePresent(feature)))
    # the slow way, which the tuner itself never takes
    shell = os.path.join(os.environ['SystemRoot'], 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    r = subprocess.run([shell, '-NoProfile', '-Command', '$ErrorActionPreference="SilentlyContinue"; $c=Get-CimInstance Win32_Processor;'
        '$s=@{}; foreach($v in Get-Volume | ? {$_.DriveLetter -and $_.DriveType -eq "Fixed"}) { $d=Get-Partition -DriveLetter $v.DriveLetter | Get-Disk | Get-PhysicalDisk;'
        ' if (@($d).Count -eq 1) { $s["$($v.DriveLetter)"]="$($d.BusType)/$($d.MediaType)" } };'
        '@{cores=($c | Measure-Object NumberOfCores -Sum).Sum; l3=($c | Measure-Object L3CacheSize -Sum).Sum; ram=(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory; drives=$s} | ConvertTo-Json'],
        stdout=subprocess.PIPE, timeout=60)
    says = json.loads(r.stdout)
    check('cores, L3 and memory as WMI says', (p.physical, p.l3_total_kb, p.ram) == (says['cores'], says['l3'], says['ram']), (p.physical, p.l3_total_kb, p.ram, says))
    for d, kind in says['drives'].items():
        want = {'NVMe/SSD': 'nvme', 'SATA/SSD': 'ssd', 'SATA/HDD': 'hdd'}.get(kind)
        if want:
            got = winenv.STORES[p.storage[ord(d) - 65]]
            check('drive %s: is %s' % (d, want), got == want, got)
    t = winenv.toolchain()
    check('MSVC and the SDK are there', all(map(os.path.isfile, (t.tool('cl.exe'), t.tool('link.exe'), os.path.join(t.kit, 'Lib', t.sdk, 'um', 'x64', 'kernel32.lib')))))
    found = winenv._find()
    check('the first search finds what the tuner finds', found and (found.vc, found.kit, found.sdk) == (p.vc, p.kit, p.sdk), found and vars(found))
    with open(exe, 'rb') as f:
        b = f.read().lower()
    dlls = set(re.findall(rb'[a-z0-9_-]+\.dll', b))
    check('the tuner imports kernel32 only, and starts no shell', dlls <= {b'kernel32.dll'} and b'powershell' not in b and 'powershell'.encode('utf-16-le') not in b
          and 'cmd.exe'.encode('utf-16-le') not in b, dlls)

def cache(exe):
    local = fresh('cache \u00e9\u65e5')
    file = os.path.join(local, 'rattle-win', 'tune-v1.bin')
    good = ask(exe, local)
    with open(file, 'rb') as f:
        b = f.read()
    P = winenv.Profile
    check('the file is the structure that winenv.py reads', len(b) == ctypes.sizeof(P) and P.from_buffer_copy(b).ram == good['ram_bytes'] and P.from_buffer_copy(b).vc == good['msvc'], len(b))
    check('an answer about this PC is believed', ask(exe, local)['cached'])
    def resum(x):                                   # a file that is whole, about another PC
        h = 0xcbf29ce484222325
        for c in x[:P.check.offset]:
            h = (h ^ c) * 0x100000001b3 & (1 << 64) - 1
        return x[:P.check.offset] + h.to_bytes(8, 'little')
    def other(field, value, **more):
        p = P.from_buffer_copy(b)
        for k, v in dict(more, **{field: value}).items():
            setattr(p, k, v)
        return resum(bytes(p))
    check('(the sum is the same one)', resum(b) == b)
    flip = lambda i: b[:i] + bytes([b[i] ^ 1]) + b[i + 1:]
    cases = {'empty': b'', 'cut': b[:-1], 'longer': b + b'\0', 'noise': os.urandom(len(b)), 'bit in the sum': flip(len(b) - 1)}
    cases.update({'bit %d' % i: flip(i) for i in (0, 8, 12, 16, 40, P.ram.offset, P.vc.offset + 6)})
    cases.update({'another ' + f: other(f, v) for f, v in (('ram', 8 * GB), ('logical', 999), ('isa', 1), ('os_build', 1), ('version', 2), ('vc', 'C:\\gone\\14.1'), ('vc', '\\\\host\\share'), ('sdk', '10.0.1.0'))})
    wrong = []
    for name, x in cases.items():
        with open(file, 'wb') as f:
            f.write(x)
        got, again = ask(exe, local), ask(exe, local)
        if got['cached'] or not again['cached'] or any(got[k] != good[k] for k in ('ram_bytes', 'logical_processors', 'isa', 'msvc', 'windows_sdk')):
            wrong.append(name)
    check('%d torn or foreign caches are asked again and replaced' % len(cases), not wrong, wrong)
    # what is remembered was the newest, and something newer is installed beside it
    tools, seen = os.path.join(local, 'VC', 'Tools', 'MSVC'), os.path.join(local, '_Instances')
    def cl(version):
        os.makedirs(os.path.join(tools, version, 'bin', 'Hostx64', 'x64'))
        with open(os.path.join(tools, version, 'bin', 'Hostx64', 'x64', 'cl.exe'), 'w'):
            pass
    def put(x):
        with open(file, 'wb') as f:
            f.write(x)
    cl('14.9.1')
    os.makedirs(seen)
    there = other('vc', os.path.join(tools, '14.9.1'), instances=seen, instances_time=os.stat(seen).st_mtime_ns // 100 + 116444736000000000)
    put(there)
    check('a remembered MSVC that is there is believed', ask(exe, local)['msvc'] == os.path.join(tools, '14.9.1'))
    os.makedirs(os.path.join(tools, '14.60.1'))
    check('a newer folder without cl.exe changes nothing', ask(exe, local)['cached'])
    os.makedirs(os.path.join(seen, 'another'))
    os.utime(seen, ns=(10 ** 18, 10 ** 18))
    check('another Visual Studio is installed: asked again', not ask(exe, local)['cached'])
    os.utime(seen, ns=((P.from_buffer_copy(there).instances_time - 116444736000000000) * 100,) * 2)
    put(there)
    check('(and back)', ask(exe, local)['cached'])
    cl('14.10.1')
    got = ask(exe, local)
    check('a newer MSVC beside it: asked again', not got['cached'] and got['msvc'] == good['msvc'], got)
    for what, where in (('no LOCALAPPDATA', None), ('a relative one', 'somewhere'), ('a share', '\\\\localhost\\nothing'), ('a file in its place', file), ('a very long one', 'C:\\' + 'x' * 600)):
        got = ask(exe, where)
        check('%s: no cache, the same answer' % what, not got['cached'] and got['msvc'] == good['msvc'] and got['physical_cores'] == good['physical_cores'], got)
    check('a relative one leaves nothing behind', not os.path.exists('somewhere'))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda _: ask(exe, local, '--refresh')['msvc'], range(24)))
    check('24 writers at once: a whole file, and no other left', set(res) == {good['msvc']} and ask(exe, local)['cached']
          and os.listdir(os.path.dirname(file)) == ['tune-v1.bin'], os.listdir(os.path.dirname(file)))
    os.remove(file)
    check('--live writes nothing', not ask(exe, local, '--live')['cached'] and not os.path.exists(file))
    check('an unknown option is refused', run(exe, '--nonsense').returncode == 2)

def scaling(exe):
    d, ref = winenv.tuner(), ctypes.byref
    def plan(gb, free, cores, logical, per_job=0, store=0, commit=None, cpus=0, groups=1):
        p, m, o = winenv.Profile(), winenv.Memory(), winenv.Plan()
        p.physical, p.logical, p.groups, m.cpus = cores, logical, groups, cpus
        m.total, m.free, m.commit_free = int(gb * GB), int(free * GB), int((free if commit is None else commit) * GB)
        d.tune_plan(ref(p), ref(m), per_job, store, ref(o))
        return o
    fields = ('compile_jobs', 'lower_jobs', 'prove_jobs', 'prove_threads')
    pcs = {'4 GB tablet': (4, 2, 4), '8 GB laptop': (8, 4, 8), '16 GB hybrid': (16, 14, 20), '32 GB desktop': (32, 8, 16), '64 GB workstation': (64, 16, 32), '256 GB, 64 cores': (256, 64, 128), '1 TB, 2 sockets': (1024, 128, 256)}
    wrong, seen = [], []
    for name, (gb, cores, logical) in pcs.items():
        before = None
        for tenth in range(11):
            free = gb * tenth / 10
            for store in range(4):
                for per in (400 << 20, 1500 << 20):
                    o = plan(gb, free, cores, logical, per, store)
                    n = {f: getattr(o, f) for f in fields}
                    if (min(n.values()) < 1 or o.compile_jobs > logical or o.prove_threads > cores or o.budget > free * GB
                            or not GB <= o.reserve <= 12 * GB or o.reserve > gb * GB / 2
                            or (o.compile_jobs > 1 and o.compile_jobs * per > o.budget) or (o.lower_jobs > 1 and o.lower_jobs * GB > o.budget)
                            or (o.prove_jobs > 1 and o.prove_jobs * 4 * GB > o.budget) or (store == 3 and o.compile_jobs > cores)):
                        wrong.append((name, free, store, per, n, o.reserve, o.budget))
            o = plan(gb, free, cores, logical)
            now = [getattr(o, f) for f in fields]
            if before and any(a > b for a, b in zip(before, now)):
                wrong.append((name, free, 'less with more memory free', before, now))
            before = now
        o = plan(gb, gb * .75, cores, logical)
        now = [getattr(o, f) for f in fields]
        print('     %-18s three quarters free: compile %3d, lower %3d, prove %2d x %2d threads, %4.1f GB left alone' % (name, *now, o.reserve / GB))
        for pc, then in seen:                      # against each PC that has no more of anything
            if pc[0] <= gb and pc[1] <= cores and pc[2] <= logical and any(a > b for a, b in zip(then, now)):
                wrong.append((name, 'less than on a smaller PC', then, now))
        seen.append(((gb, cores, logical), now))
    check('the plan keeps to the memory and the cores of every PC', not wrong, wrong[:3])
    a, b = plan(8, 6, 4, 8), plan(64, 48, 16, 32)
    check('an 8 GB laptop does less than a 64 GB workstation, and both work', 1 <= a.compile_jobs <= 3 and b.compile_jobs >= 20, (a.compile_jobs, b.compile_jobs))
    check('no memory free: one job', all(getattr(plan(8, 0, 4, 8), f) == 1 for f in fields))
    a, b = plan(64, 60, 16, 32, cpus=2), plan(256, 200, 64, 128, cpus=2, groups=2)
    check('a process that may use 2 processors plans for 2', all(getattr(a, f) <= 2 for f in fields) and b.compile_jobs > 64, [getattr(a, f) for f in fields])
    check('and one that may use them all, for all', bytes(plan(64, 60, 16, 32, cpus=32)) == bytes(plan(64, 60, 16, 32)))
    r = run(os.path.join(os.environ['SystemRoot'], 'System32', 'cmd.exe'), '/d', '/c', 'start', '/b', '/wait', '/affinity', '3', os.path.basename(exe), '--live', cwd=os.path.dirname(exe), timeout=60)
    got = json.loads(r.stdout)
    check('start /affinity 3 is seen', max(got[f] for f in fields) <= 2, got)
    check('the commit limit counts, not only the memory', plan(64, 60, 16, 32, commit=1).compile_jobs == 1)

FLOATS = '''fn main() -> u8 {
    let mut seed: u64 = 88172645463325252;
    let mut sum: u64 = 0;
    let mut i: u32 = 0;
    while i < 200000 {
        seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17;
        let a = f64::from_bits(seed >> 2 | 0x3000000000000000);
        let b = f64::from_bits(seed.rotate_left(17) >> 2 | 0x3000000000000000);
        let c = a * b + a - b / a;
        sum = sum.rotate_left(5) ^ c.to_bits() ^ (seed.count_ones() as u64) ^ (seed.leading_zeros() as u64) ^ ((seed.trailing_zeros() as u64) << 8);
        i += 1;
    }
    println!("{}", sum);
    0
}
'''
VEX = re.compile(r'\b[yz]mm\d|\bv[a-z0-9]{3,} |\b(?:popcnt|lzcnt|tzcnt|movbe|pext|pdep|andn|bextr|blsr|blsi|blsmsk|rorx|mulx|sarx|shlx|shrx|pmulld|ptest|round[sp][sd]|pshufb|crc32|cmpxchg16b)\b')

def newer(tc, obj):
    """The functions of an object file that have instructions which the x64 baseline has not: {name: those}"""
    def dump(option):
        r = subprocess.run([tc.tool('dumpbin.exe'), '/nologo', option, obj], env=tc.env(), stdout=subprocess.PIPE)
        if r.returncode:
            raise RuntimeError('dumpbin: %r' % r.stdout[-300:])
        return r.stdout.decode('utf-8', 'replace').splitlines()
    # a listing often names only a label ($LN...), and starts each section's code at 0 again: a function is
    # the last symbol of a function at or before that place in that section
    functions, code, number = {}, [], ''
    for line in dump('/symbols'):
        m = re.match(r'\w+ (\w+) SECT(\w+) +notype \(\) +\w+ +\| (\S+)', line)
        if m:
            functions.setdefault(int(m.group(2), 16), []).append((int(m.group(1), 16), m.group(3)))
    for line in dump('/headers'):
        m = re.match(r'SECTION HEADER #(\w+)', line)
        if m: number, size = int(m.group(1), 16), 0
        elif re.match(r' +(\w+) size of raw data', line): size = int(line.split()[0], 16)
        elif line.strip() == 'Code' and size: code.append(number)
    found, lines, last, k = {}, 0, 1 << 60, -1
    for line in dump('/disasm:nobytes'):
        if re.match(r'  [0-9A-F]{16}: ', line):
            at = int(line[2:18], 16)
            if at <= last if lines else True:
                k += 1
            last, lines = at, lines + 1
            if VEX.search(line):
                f = max((x for x in functions[code[k]] if x[0] <= at))[1]
                found.setdefault(f, set()).add(line.split(': ', 1)[1].split()[0])
    if lines and k + 1 != len(code):
        raise RuntimeError('%d of %d sections of code in %s' % (k + 1, len(code), obj))
    if not lines and 'data' not in os.path.basename(obj):
        raise RuntimeError('dumpbin shows no code in ' + obj)
    return found

def modes():
    d, tc = fresh('modes'), winenv.toolchain()
    source = os.path.join(d, 'floats.rt')
    with open(source, 'w', newline='\n') as f:
        f.write(FLOATS)
    def go(mode):
        return run(sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--compiler', sys.argv[1], '--home', sys.argv[2], '--work', os.path.join(d, mode), *([] if mode == 'default' else [mode]), source)
    names = ('default', '--tune=native', '--portable', '--tune=portable')
    with ThreadPoolExecutor(4) as ex:
        res = dict(zip(names, ex.map(go, names)))
    if not check('both modes print the same', all(r.returncode == 0 and r.stdout == res['default'].stdout and r.stdout.strip().isdigit() for r in res.values()), [(r.returncode, r.stdout) for r in res.values()]):
        return
    exes = {}
    for n in names:
        with open(os.path.join(d, n, 'floats.exe'), 'rb') as f:
            exes[n] = f.read()
    check('--tune=native is the default, and --portable another program', exes['default'] == exes['--tune=native'] and exes['--portable'] == exes['--tune=portable']
          and (winenv.tuning('native')[1] == 0 or exes['--portable'] != exes['--tune=native']), [len(b) for b in exes.values()])
    objs = lambda n: [os.path.join(d, n, f) for f in sorted(os.listdir(os.path.join(d, n))) if f.endswith('.obj')]
    found = {}
    for o in objs('--portable'):
        found.update(newer(tc, o))
    # what is left asks rt_isa or rt_fma3 first (tests/m5/runtime.c runs both sides)
    check('--portable: newer instructions only where the program asks first', bool(found) and all(
        i <= {'popcnt'} or re.match(r'(rt_fma|x_fma)\b', f) and all(x.startswith('vfmadd') for x in i) for f, i in found.items()), found)
    native = {}
    for o in objs('--tune=native'):
        if 'rattle_fast_rt' not in o:
            native.update(newer(tc, o))
    has = winenv.profile().isa & winenv.FOR_AVX2 == winenv.FOR_AVX2
    check('--tune=native uses what this CPU has', bool(native) or not has)
    own = {}
    for o in objs('--tune=native'):
        if 'rattle_fast_rt' in o:
            own = newer(tc, o)
    check('the startup of a native program asks before it uses anything newer', not [f for f in own if re.search(r'\bmain\b|rt_isa_probe', f)], own)
    # a program that needs an instruction set which no CPU has: bit 31
    w = os.path.join(d, 'old')
    os.makedirs(w)
    r = run(tc.tool('cl.exe'), '/nologo', '/O2', '/MT', '/DRATTLE_NEED_ISA=0x80000000', '/I' + winenv.RUNTIME, os.path.join(winenv.RUNTIME, 'rattle_fast_rt.c'), '/Fo' + os.path.join(w, 'rt.obj'), '/c', env=tc.env(), cwd=w)
    with open(os.path.join(w, 'user.c'), 'w') as f:
        f.write('int puts(const char*);\nvoid rattle_user_main(void) { puts("ran"); }\n')
    r = run(tc.tool('cl.exe'), '/nologo', '/MT', 'user.c', 'rt.obj', '/Fe:old.exe', '/link', '/NODEFAULTLIB:oldnames.lib', 'kernel32.lib', env=tc.env(), cwd=w)
    if check('(the program for no CPU compiles)', os.path.exists(os.path.join(w, 'old.exe')), r.stdout):
        r = run(os.path.join(w, 'old.exe'))
        check('a CPU that is too old: exit 105, and why', r.returncode == 105 and b'--portable' in r.stdout and b'ran' not in r.stdout, (r.returncode, r.stdout))
    r = run(sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--tune=fastest', source)
    check('--tune=fastest is refused', r.returncode not in (0,) and b'--tune=fastest' in r.stdout, r.stdout)

def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.argv[1:] = map(os.path.abspath, sys.argv[1:])
    if os.path.isdir(TOP):                                 # this script's own, from an earlier run
        shutil.rmtree('\\\\?\\' + TOP)
    os.makedirs(TOP)
    exe = winenv.compile_tuner(winenv.toolchain(), os.path.join(TOP, 'rattle-tune.exe'), 'exe')
    latency(exe)                                           # by itself: the others keep the PC busy
    with ThreadPoolExecutor(4) as ex:
        for f in [ex.submit(facts, exe), ex.submit(cache, exe), ex.submit(scaling, exe), ex.submit(modes)]:
            f.result()
    print('tune: fail=%d' % len(bad))
    sys.exit(bool(bad))

if __name__ == '__main__':
    main()
