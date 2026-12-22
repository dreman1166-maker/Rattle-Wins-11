"""launch.py - runs a compiler step whose command line may be longer than Windows allows (32767
characters; Linux allows 2 MB, and some steps on the library need 60 thousand). Such a step gets its
arguments in a file, which the Windows runtime reads (RATTLE_WIN_ARGS in runtime/rattle_win_rt.h)."""
import os, subprocess, tempfile

def run(words, **more):
    """subprocess.run"""
    if os.name != 'nt' or len(subprocess.list2cmdline(words)) < 32000:
        return subprocess.run(words, **more)
    if any('\n' in w or '\0' in w for w in words):
        raise SystemExit('launch: an argument with a line feed or a NUL')
    at, path = tempfile.mkstemp('.args')
    try:
        with os.fdopen(at, 'wb') as f:
            f.write(b''.join(w.encode('utf-8') + b'\n' for w in words[1:]))
        return subprocess.run(words[:1], env=dict(more.pop('env', None) or os.environ, RATTLE_WIN_ARGS=path), **more)
    finally:
        os.remove(path)
