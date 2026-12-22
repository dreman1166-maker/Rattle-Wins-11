#!/usr/bin/env python3
"""test_wrong_proof.py - `run.py --proved` has to refuse a program whose contract, arithmetic or proof is
wrong, for that reason, and leave no .exe; and to accept and run the same program with nothing wrong.
usage: test_wrong_proof.py COMPILER HOME      (as for stage2/run.py)"""
import sys, os, shutil, subprocess
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAM = '''#![total]

fn add(a: usize, b: usize) -> usize
    %s
    ensures { result ≡ %s }
{
    a + b
}

fn main() -> u8
    ensures { result ≡ 6 }
{
    add(1, 2);
    6
}
'''
PROOF = '''pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic
from std.Path use refl, ◌≡◌
from Prim.Native.Nat use ℕ
claim : ◌≡◌ {A = ℕ} %d 2
claim = refl
'''
FITS = 'requires { a + b < 2 ^ usize_bits }'
CASES = {                     # requires, result, claim; what the compiler has to say, or None: accepted
    'nothing_wrong': (FITS, 'a + b', 2, None),
    'wrong_contract': (FITS, 'a + b + 1', 2, 'result ≡ a + b + 1⟧ where'),
    'wrong_overflow': ('', 'a + b', 2, 'goal overflow_add-result'),
    'wrong_proof': (FITS, 'a + b', 1, 'expected type `◌≡◌ {A = ℕ} 1 2`, but this has type'),
}

def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    top = os.path.join(ROOT, 'out', 'tests', 'wrong_proof')
    shutil.rmtree(top, ignore_errors=True)

    def one(name):
        requires, result, claim, said = CASES[name]
        crate, work = os.path.join(top, name), os.path.join(top, name + '-out')
        for f, text in (('src/main.rt', PROGRAM % (requires, result)), ('proofs/Lib.antt', PROOF % claim)):
            os.makedirs(os.path.dirname(os.path.join(crate, f)), exist_ok=True)
            with open(os.path.join(crate, f), 'w', encoding='utf-8', newline='\n') as h:
                h.write(text)
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'stage2', 'run.py'), '--proved', '--compiler', sys.argv[1], '--home', sys.argv[2],
                            '--work', work, crate], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, exe = r.stdout.decode('utf-8', 'replace'), os.path.exists(os.path.join(work, name + '.exe'))
        ok = (r.returncode == 6 and exe) if said is None else (r.returncode == 1 and said in out and not exe)
        return name, ok, 'exit=%d exe=%s %s' % (r.returncode, exe, out[:1500])

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, CASES))
    for name, ok, what in res:
        if not ok:
            print('FAIL %s: %s' % (name, what))
    bad = sum(not ok for _, ok, _ in res)
    print('wrong_proof: cases=%d fail=%d' % (len(res), bad))
    sys.exit(bad != 0)

if __name__ == '__main__':
    main()
