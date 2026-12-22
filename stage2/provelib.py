#!/usr/bin/env python3
"""provelib.py - checks the logic and proves the standard library with one build of the compiler: the
steps `logic`, `contracts`, `theorem` and `typing`, with the arguments that upstream's Bazel rules give
them (bazel/proofs.bzl). antt takes parts of a lower step only from the same build of itself, so the
files that ship with the Linux compiler are of no use to another build, on Linux as on Windows.

usage: provelib.py COMPILER HOME [--threads N] [--logic-only | --no-logic] [--from CRATE]
  HOME  a folder with toolchain/ (as in ~/.rattle, symlinks followed) and, in toolchain/root/library,
        upstream's sources, specs and proofs of the library's seven crates
The new files take the place of the ones in HOME, which are removed first. Exit 0 if every step passed."""
import sys, os, re, ast, shutil, subprocess, time
import launch, prove
from concurrent.futures import ThreadPoolExecutor

ORDER = ['core', 'os', 'access', 'global', 'alloc', 'heap', 'std']       # each after what it uses

def rule(root, c):
    with open(os.path.join(root, 'library', c, 'BUILD.bazel'), encoding='utf-8') as f:
        call = next(n for n in ast.walk(ast.parse(f.read())) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'rattle_library')
    r = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    known = {'name', 'large', 'needs_type_depth', 'sliced', 'unproved', 'uses_core', 'const_eval', 'deps'}
    if set(r) - known:
        raise SystemExit('provelib: %s has attributes that this script does not know: %s' % (c, sorted(set(r) - known)))
    r['deps'] = ([] if r.get('uses_core') is False else ['core']) + [d.split('/')[-1] for d in r.get('deps', [])]
    return r

def antt(root, c, folder):
    """Bazel's glob: the .antt files below a folder of the crate's, as (path in the crate, path)."""
    top, found = 'library/%s/' % c, []
    for base, _, names in os.walk(os.path.join(root, top + folder)):
        for n in names:
            if n.endswith('.antt'):
                p = os.path.relpath(os.path.join(base, n), root).replace(os.sep, '/')
                found.append((p[len(top):], p))
    return sorted(found)

def main():
    av, threads, first, logic, crates = sys.argv[1:], '', 'core', True, True
    if '--threads' in av:
        i = av.index('--threads'); threads = av[i + 1]; del av[i:i + 2]
    threads = threads or str(prove.tuned('prove_threads', 12))
    if '--from' in av:
        i = av.index('--from'); first = av[i + 1]; logic = False; del av[i:i + 2]
    if '--no-logic' in av:
        av.remove('--no-logic'); logic = False
    if '--logic-only' in av:
        av.remove('--logic-only'); crates = False
    if len(av) != 2:
        raise SystemExit(__doc__)
    compiler, home = (os.path.abspath(a) for a in av)
    root, steps = (os.path.join(home, 'toolchain', d) for d in ('root', 'steps'))
    B, t0 = 'bazel-out/k8-fastbuild/bin/', time.time()

    def words_of(step):
        with open(os.path.join(steps, step + '.args'), encoding='utf-8') as f:
            w = f.read().splitlines()
        return [x for i, o in enumerate(w) if o in ('--logic-hashes', '--logic') for x in (o, w[i + 1])]

    def run(step, name, output, words):
        for old in (output, output + '.cache'):
            p = os.path.join(root, old)
            shutil.rmtree(p) if os.path.isdir(p) else os.path.exists(p) and os.remove(p)
        t = time.time()
        r = launch.run([compiler, step] + words, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if step != 'logic':
            shutil.rmtree(os.path.join(root, output + '.cache'), ignore_errors=True)
        print('provelib: %-10s %-20s exit=%d %5.0f s (at %.0f s)' % (step, name, r.returncode, time.time() - t, time.time() - t0), flush=True)
        if r.stdout:
            print(r.stdout[:6000].decode('utf-8', 'replace'), flush=True)
        if r.returncode:
            raise SystemExit(1)

    if logic:
        for args, name in (('theorem', 'checked_logic'), ('verdict', 'checked_linux_logic')):
            out = B + 'bazel/' + name
            run('logic', name, out, ['--crate-name', name, '--output', out, '--threads', threads] + words_of(args))
    if not crates:
        return
    checked = words_of('theorem') + ['--checked-logic', B + 'bazel/checked_logic']
    file = lambda c, ending: '%slibrary/%s/%s.%s' % (B, c, c, ending)
    rules = {c: rule(root, c) for c in ORDER}
    below = {}                                    # the library's crates at or below each, as Bazel lists them
    for c in ORDER:
        seen = []
        for d in rules[c]['deps']:
            seen += [x for x in below[d] if x not in seen]
        below[c] = seen + [c]
    each = lambda option, files: [w for f in files for w in (option, f)]
    typing = []
    with ThreadPoolExecutor(1) as beside:
        for c in ORDER[ORDER.index(first):]:
            r, under = rules[c], below[c][:-1]
            depth = ['--max-type-depth', str(r['needs_type_depth'])] if 'needs_type_depth' in r else []
            name = lambda library: ['--crate-name', c, '--library-crates', ','.join(library)]
            sources = (each('--interface', [file(d, 'rti') for d in r['deps']])
                       + (each('--codegen-interface', [file(d, 'rtc') for d in r['deps']]) if r.get('const_eval') else []))
            contracts = each('--contracts', [file(d, 'contracts') for d in under])
            specs = [(n[len('specs/'):], p) for n, p in antt(root, c, 'specs')]
            specs += [('../' + n, p) for n, p in antt(root, c, 'proofs') if n == 'proofs/Impls.antt' or n.startswith('proofs/Impls/')]
            proofs = [(n[len('proofs/'):], p) for n, p in antt(root, c, 'proofs')]
            top = ['--untracked', 'library/%s/src/lib.rt' % c]
            out = file(c, 'contracts')
            run('contracts', c, out, name(under + [c]) + ['--output', out, '--threads', threads] + checked + depth + sources + contracts
                + each('--antt', ['%s=%s' % it for it in specs]) + top)
            out = file(c, 'theorem')
            run('theorem', c, out, name([c]) + ['--output', out, '--threads', threads] + checked + depth + sources + contracts
                + ['--contracts', file(c, 'contracts')] + each('--unproved-module', r.get('unproved', []))
                + each('--antt', ['%s=%s' % it for it in proofs]) + (['--sliced'] if r.get('sliced') else []) + top)
            out = file(c, 'typing')
            typing.append(beside.submit(run, 'typing', c, out, name([c]) + ['--output', out, '--threads', '4'] + checked
                          + each('--contracts', [file(d, 'contracts') for d in below[c]]) + [file(c, 'theorem')] + (['--sliced'] if r.get('sliced') else [])))
        for t in typing:
            t.result()
    print('provelib: every step passed, %.0f s' % (time.time() - t0))

if __name__ == '__main__':
    main()
