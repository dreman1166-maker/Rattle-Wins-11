#!/usr/bin/env bash
# Regenerates antt.shims, the Rust source of the `#[no_mangle] extern "C"` wrappers over antt::facade that the
# compiler's C calls (the same file that `source_step compiler/antt shims` writes in rattle/bootstrap/steps.sh).
# `rattle shims` needs the interfaces of the crates below compiler/antt, so this first writes those of the
# library crates (core, os, access, global, heap, alloc, std) and takes the rest from CHAIN (the output of the
# bootstrap's `compile`, e.g. ~/rattle-host-probe/chain). Run in WSL; installs nothing.
set -euo pipefail
SRC=${SRC:-$HOME/rattle-host-probe/src-lf/rattle}
CHAIN=${CHAIN:-$HOME/rattle-host-probe/chain}
RATTLE=${RATTLE:-$HOME/.rattle/bin/rattle}
OUT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/antt.shims}
LIB=$(mktemp -d); LIBS=core,os,access,heap,global,alloc,std
cd "$SRC"
declare -A deps=( [core]="" [os]="core" [access]="core os" [global]="core" [heap]="core access os" [alloc]="core global" [std]="core access alloc global heap os" )
for c in core os access global heap alloc std; do
  opts=(); for d in ${deps[$c]}; do opts+=(--interface "$LIB/$d.interface" --codegen-interface "$LIB/$d.codegen-interface"); done
  for s in interface codegen-interface; do
    "$RATTLE" $s --library-crates $LIBS --crate-name $c --output "$LIB/$c.$s" "${opts[@]}" library/$c/src/lib.rt
  done
done
opts=()  # the direct dependencies of compiler/antt, as in `dependencies` of steps.sh
for d in accepted base encoding goal_lemmas limits pool parallel; do opts+=(--interface "$CHAIN/$d.interface" --codegen-interface "$CHAIN/$d.codegen-interface"); done
for d in core heap std; do opts+=(--interface "$LIB/$d.interface" --codegen-interface "$LIB/$d.codegen-interface"); done
"$RATTLE" shims --library-crates $LIBS --crate-name antt --output "$OUT" "${opts[@]}" compiler/antt/src/lib.rt
echo "wrote $OUT ($(grep -c no_mangle "$OUT") shims)"
