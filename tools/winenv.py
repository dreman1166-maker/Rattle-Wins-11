"""winenv.py - the PC under the toolchain: where MSVC and the Windows SDK are, how much work to start at
once, and which instructions to compile for. All of it comes from the native tuner, runtime/rattle_tune.c;
here is only what calls it, and what compiles it the first time in a fresh clone.

A folder made by tools/package.py has bin/rattle_tune.dll. A clone builds its own in out/tune, named after
the source's hash. VCToolsInstallDir, WindowsSdkDir and WindowsSDKVersion, which a Visual Studio
developer prompt sets, win over what the tuner found."""
import sys, os, re, ctypes, hashlib, shutil, subprocess, tempfile, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME = os.path.join(ROOT, 'runtime')
STORES = ('unknown', 'nvme', 'ssd', 'hdd')
ISA = {n: 1 << i for i, n in enumerate(('sse4.2', 'popcnt', 'avx', 'fma3', 'avx2', 'bmi1', 'bmi2', 'lzcnt', 'movbe', 'avx512'))}
FOR_AVX2 = 0x1ff                          # ISA_FOR_AVX2 in runtime/rattle_isa.h
u32, u64 = ctypes.c_uint32, ctypes.c_uint64

class Profile(ctypes.Structure):          # tune_profile
    _fields_ = [('magic', ctypes.c_char * 8), ('version', u32), ('size', u32), ('signature', u32 * 4)] + [
        (n, u32) for n in ('isa', 'os_build', 'physical', 'logical', 'p_cores', 'e_cores', 'p_logical', 'e_logical', 'groups', 'packages',
                           'l1d_kb', 'l2_kb', 'l3_kb', 'line', 'l2_total_kb', 'l3_total_kb')] + [
        ('ram', u64), ('storage', ctypes.c_uint8 * 32), ('vendor', ctypes.c_char * 16), ('brand', ctypes.c_char * 52), ('pad', ctypes.c_char * 4),
        ('vc', ctypes.c_wchar * 520), ('kit', ctypes.c_wchar * 520), ('sdk', ctypes.c_wchar * 32),
        ('instances', ctypes.c_wchar * 520), ('instances_time', u64), ('check', u64)]

class Memory(ctypes.Structure):           # tune_memory
    _fields_ = [(n, u64) for n in ('total', 'free', 'commit_free', 'cpus')]

class Plan(ctypes.Structure):             # tune_plan_t
    _fields_ = [(n, u32) for n in ('compile_jobs', 'lower_jobs', 'prove_jobs', 'prove_threads')] + [('reserve', u64), ('budget', u64)]

class Toolchain:
    def __init__(self, vc, kit, sdk):
        self.vc, self.kit, self.sdk = vc, kit, sdk
    def tool(self, name):
        return os.path.join(self.vc, 'bin', 'Hostx64', 'x64', name)
    def env(self, *include):
        """The environment for cl, ml64 and link: only their own folders, and none of the variables
        that would add options to a command line that is not theirs."""
        e = {k: v for k, v in os.environ.items() if k.upper() not in ('CL', '_CL_', 'LINK', '_LINK_', 'ML', 'LIBPATH', 'EXTERNAL_INCLUDE')}
        e['INCLUDE'] = ';'.join([os.path.join(self.vc, 'include')] + list(include)
                                + [os.path.join(self.kit, 'Include', self.sdk, d) for d in ('ucrt', 'um', 'shared')])
        e['LIB'] = ';'.join([os.path.join(self.vc, 'lib', 'x64')] + [os.path.join(self.kit, 'Lib', self.sdk, d, 'x64') for d in ('ucrt', 'um')])
        return e

def _prompt():
    """What a developer prompt says, if it says all of it."""
    vc, kit, sdk = (os.environ.get(n, '').rstrip('\\') for n in ('VCToolsInstallDir', 'WindowsSdkDir', 'WindowsSDKVersion'))
    t = Toolchain(vc, kit, sdk)
    return t if vc and kit and sdk and os.path.isfile(t.tool('cl.exe')) and os.path.isfile(os.path.join(kit, 'Lib', sdk, 'um', 'x64', 'kernel32.lib')) else None

def _find():
    """The same search as probe_toolchain in rattle_tune.c, for the one time that it is not compiled yet."""
    import winreg
    def value(key, name, view):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view) as k:
                return winreg.QueryValueEx(k, name)[0].rstrip('\\')
        except OSError:
            return ''
    def newest(folder, good):
        try:
            found = [d for d in os.listdir(folder) if re.fullmatch(r'[0-9.]+', d) and good(d)]
        except OSError:
            found = []
        return max(found, key=lambda d: [int(x) for x in d.split('.') if x], default='')
    where = os.path.join(value(r'SOFTWARE\Microsoft\Windows\CurrentVersion', 'ProgramFilesDir (x86)', winreg.KEY_WOW64_64KEY),
                         'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
    vs = ''
    if os.path.isabs(where) and os.path.isfile(where):
        with_cl = ['-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64']
        for more in (with_cl, [], ['-prerelease'] + with_cl, ['-prerelease']):
            r = subprocess.run([where, '-nologo', '-utf8', '-latest', '-products', '*'] + more + ['-property', 'installationPath'], stdout=subprocess.PIPE)
            vs = r.stdout.decode('utf-8', 'replace').strip()
            if vs: break
    tools = os.path.join(vs, 'VC', 'Tools', 'MSVC')
    version = newest(tools, lambda d: os.path.isfile(os.path.join(tools, d, 'bin', 'Hostx64', 'x64', 'cl.exe'))) if vs else ''
    roots = r'SOFTWARE\Microsoft\Windows Kits\Installed Roots'
    kit = value(roots, 'KitsRoot10', winreg.KEY_WOW64_32KEY) or value(roots, 'KitsRoot10', winreg.KEY_WOW64_64KEY)
    sdk = newest(os.path.join(kit, 'Include'), lambda d: d.startswith('10.') and os.path.isfile(os.path.join(kit, 'Lib', d, 'um', 'x64', 'kernel32.lib'))) if kit else ''
    return Toolchain(os.path.join(tools, version), kit, sdk) if version and sdk else None

MISSING = ('rattle-win: no MSVC with a Windows 10/11 SDK on this PC. Install "Desktop development with C++" of the free '
           'Visual Studio Build Tools, or start this from a developer prompt.')

def compile_tuner(tc, out, kind):
    """rattle_tune.c as rattle_tune.dll ('dll') or rattle-tune.exe ('exe'), for the x64 baseline, at `out`."""
    top = os.path.dirname(out)
    os.makedirs(top, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=top) as d:
        made = os.path.join(d, os.path.basename(out))
        link = (['/DLL', '/ENTRY:DllMain', '/NOIMPLIB', '/NOEXP'] if kind == 'dll' else ['/ENTRY:tune_start', '/SUBSYSTEM:CONSOLE'])
        r = subprocess.run([tc.tool('cl.exe'), '/nologo', '/O2', '/GS-', '/W3', '/Brepro', '/DTUNE_' + kind.upper(), os.path.join(RUNTIME, 'rattle_tune.c'),
                            '/Fo' + os.path.join(d, 'tune.obj'), '/Fe' + made, '/link', '/NODEFAULTLIB', '/Brepro', '/INCREMENTAL:NO'] + link + ['kernel32.lib'],
                           env=tc.env(), cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode or not os.path.exists(made):
            raise SystemExit('winenv: the tuner does not compile\n' + r.stdout.decode('utf-8', 'replace'))
        try:
            os.replace(made, out)
        except OSError:                   # another process was first, and has it loaded
            if not os.path.exists(out):
                raise
    return out

_lock, _dll, _profile, was_cached = threading.RLock(), None, None, None

def tuner():
    """The tuner as a loaded DLL."""
    global _dll
    with _lock:
        if _dll is None:
            at = os.path.join(ROOT, 'bin', 'rattle_tune.dll')
            if not os.path.isfile(at):
                h = hashlib.sha256()
                for n in ('rattle_tune.c', 'rattle_isa.h'):
                    with open(os.path.join(RUNTIME, n), 'rb') as f:
                        h.update(f.read().replace(b'\r\n', b'\n'))
                at = os.path.join(ROOT, 'out', 'tune', 'rattle_tune-%s.dll' % h.hexdigest()[:16])
                if not os.path.isfile(at):
                    tc = _prompt() or _find()
                    if not tc:
                        raise SystemExit(MISSING)
                    compile_tuner(tc, at, 'dll')
            d = ctypes.CDLL(at)
            P = ctypes.POINTER
            d.tune_get.argtypes, d.tune_cached.argtypes, d.tune_probe.argtypes = [P(Profile), ctypes.c_int], [P(Profile)], [P(Profile)]
            d.tune_store.argtypes, d.tune_memory_now.argtypes = [P(Profile)], [P(Memory)]
            d.tune_plan.argtypes = [P(Profile), P(Memory), u64, u32, P(Plan)]
            d.tune_probe.restype = d.tune_memory_now.restype = d.tune_plan.restype = None
            _dll = d
        return _dll

def profile(refresh=False):
    global _profile, was_cached
    with _lock:
        if _profile is None or refresh:
            p = Profile()
            was_cached = bool(tuner().tune_get(p, int(refresh)))
            _profile = p
        return _profile

def toolchain():
    t = _prompt()
    if t:
        return t
    p = profile()
    if not p.vc or not p.sdk:
        raise SystemExit(MISSING)
    return Toolchain(p.vc, p.kit, p.sdk)

def store_of(path):
    """The kind of drive a path is on, as STORES numbers it."""
    d = os.path.splitdrive(os.path.abspath(path))[0]
    return profile().storage[ord(d[0].upper()) - 65] if re.fullmatch('[A-Za-z]:', d) else 0

def memory():
    m = Memory()
    tuner().tune_memory_now(m)
    return m

def plan(per_job=0, path=None):
    """How much to start now: from this PC, and the memory that is free at this moment."""
    out = Plan()
    tuner().tune_plan(profile(), memory(), per_job, store_of(path) if path else 0, out)
    return out

def tuning(mode):
    """'native' or 'portable' -> (cl's options, the ISA_ bits that the program then needs)."""
    if mode == 'portable':
        return [], 0
    if mode != 'native':
        raise SystemExit('rattle-win: --tune=%s is not --tune=native or --tune=portable' % mode)
    p = profile()
    favor = {b'GenuineIntel': ['/favor:INTEL64'], b'AuthenticAMD': ['/favor:AMD64']}.get(p.vendor, [])
    # AVX-512 is reported, and not used: on many CPUs that have it, it lowers the clock of everything else
    if p.isa & FOR_AVX2 == FOR_AVX2:
        return favor + ['/arch:AVX2', '/DRATTLE_NATIVE'], FOR_AVX2
    if p.isa & ISA['popcnt']:
        return favor + ['/DRATTLE_NATIVE'], ISA['popcnt']
    return favor, 0

def tune_option(a):
    """'--portable', '--tune=native', '--tune=portable' -> the mode; any other word -> None"""
    if a == '--portable':
        return 'portable'
    if a.startswith('--tune='):
        if a[7:] not in ('native', 'portable'):
            raise SystemExit('rattle-win: %s is not --tune=native or --tune=portable' % a)
        return a[7:]
    return None
