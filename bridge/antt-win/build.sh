#!/usr/bin/env bash
# Builds antt + its facade + the `rattle shims` C-ABI symbols as one static library for
# x86_64-pc-windows-msvc, from a clean export of upstream, in WSL. Installs nothing.
#
#   bash build.sh                 # idempotent: rebuilds the work tree from SRC and applies windows.patch
#   bash build.sh --linux-smoke   # also builds the Linux (musl) smoke harness from the same shims
#
# Inputs (override with the environment):
#   SRC   LF export of upstream rattle-src (antt/, rattle/)        ~/rattle-host-probe/src-lf
#   WORK  scratch (work tree, cargo target dirs)                    ~/rattle-host-probe/antt-win/build
#   OUT   where the .lib goes (gitignored: 115 MB)                   /mnt/e/agent-sandbox/rattle-win/out/antt-win
# Requires (already installed): rustup toolchain nightly-2026-08-15 with targets x86_64-pc-windows-msvc
# (and x86_64-unknown-linux-musl for --linux-smoke), the cargo registry cache (it builds --offline), and
# libc6-dev's crt1.o (host build scripts are linked with rust-lld, because WSL has no system cc).
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SRC=${SRC:-$HOME/rattle-host-probe/src-lf}
WORK=${WORK:-$HOME/rattle-host-probe/antt-win/build}
OUT=${OUT:-/mnt/e/agent-sandbox/rattle-win/out/antt-win}
export PATH="$HOME/.cargo/bin:/usr/bin:/bin"
TOOLCHAIN=nightly-2026-08-15
WIN=x86_64-pc-windows-msvc
MUSL=x86_64-unknown-linux-musl

installed=$(rustup target list --installed --toolchain $TOOLCHAIN)
grep -qx $WIN <<<"$installed" || { echo "error: target $WIN is not installed for $TOOLCHAIN" >&2; exit 1; }

# 1. A fresh work tree: only what the facade reaches, copied from the export, then the patch.
TREE=$WORK/tree
rm -rf "$TREE"; mkdir -p "$TREE/antt/tools" "$TREE/rattle/compiler" "$TREE/rattle/bootstrap"
cp -a "$SRC"/antt/{crates,kernels,third_party,Cargo.toml,Cargo.lock,rust-toolchain.toml} "$TREE/antt/"
cp -a "$SRC"/antt/tools/agda2antt "$TREE/antt/tools/"
cp -a "$SRC"/rattle/compiler/antt-facade "$TREE/rattle/compiler/"
cp -a "$SRC"/rattle/bootstrap/image "$TREE/rattle/bootstrap/"
(cd "$TREE" && patch -p0 --no-backup-if-mismatch -s < "$HERE/windows.patch")
IMG=$TREE/rattle/bootstrap/image-win
cp "$HERE/antt.shims" "$IMG/antt.shims"             # what `rattle shims` writes for the compiler's antt crate (gen-shims.sh)
cp "$TREE/antt/Cargo.lock" "$IMG/Cargo.lock"        # antt's lock: the same versions of the third-party crates
cp "$HERE/smoke/smoke-linux.rs" "$IMG/smoke-linux.rs"

# 2. Host build scripts (libc, serde, antt-elab's build.rs) run on the Linux host. WSL has no cc, so they are
#    linked by rust-lld against the glibc that is installed (crt1.o, libc.so); libgcc_s gets a dev symlink in WORK.
G=/usr/lib/x86_64-linux-gnu
LD=$WORK/hostld; mkdir -p "$LD"; ln -sfn /lib/x86_64-linux-gnu/libgcc_s.so.1 "$LD/libgcc_s.so"
HOST=(-Zhost-config -Ztarget-applies-to-host
  --config 'target-applies-to-host=false'
  --config 'host.linker="rust-lld"'
  --config "host.rustflags=[\"-Clinker-flavor=ld.lld\",\"-Clink-arg=$G/Scrt1.o\",\"-Clink-arg=$G/crti.o\",\"-Clink-arg=-L$LD\",\"-Clink-arg=-L$G\",\"-Clink-arg=-L/lib/x86_64-linux-gnu\",\"-Clink-arg=-dynamic-linker=/lib64/ld-linux-x86-64.so.2\",\"-Clink-arg=-lc\",\"-Clink-arg=$G/crtn.o\"]")

# 3. The Windows static library, and the system libraries that a link must add.
mkdir -p "$OUT"; cd "$IMG"
cargo rustc --release --offline --lib --target $WIN --target-dir "$WORK/target-win" "${HOST[@]}" \
  -- --print native-static-libs 2> "$WORK/native-static-libs.log" || { tail -40 "$WORK/native-static-libs.log" >&2; exit 1; }
tail -3 "$WORK/native-static-libs.log"
sed -n 's/.*native-static-libs: //p' "$WORK/native-static-libs.log" | tail -1 > "$OUT/native-static-libs.txt"
cp "$WORK/target-win/$WIN/release/antt_bridge.lib" "$OUT/antt_bridge.lib"
echo "lib: $OUT/antt_bridge.lib ($(stat -c %s "$OUT/antt_bridge.lib") bytes)"
echo "native-static-libs: $(cat "$OUT/native-static-libs.txt")"

# 4. The shim symbols that the library defines, against those in antt.shims (what the Linux image exports).
grep -o '^unsafe extern "C" fn rattle_shim_[A-Za-z0-9_]*' "$HERE/antt.shims" | sed 's/.* //' | sort -u > "$OUT/shim-symbols-source.txt"
python3 "$HERE/count-symbols.py" "$OUT/antt_bridge.lib" > "$OUT/shim-symbols-windows.txt"
echo "shims in antt.shims: $(wc -l < "$OUT/shim-symbols-source.txt"), defined by the .lib: $(wc -l < "$OUT/shim-symbols-windows.txt")"
diff "$OUT/shim-symbols-source.txt" "$OUT/shim-symbols-windows.txt" && echo "the .lib defines exactly the shims of antt.shims"

# 5. Optional: the same shims in a Linux (musl) executable, for the smoke comparison, and the Linux symbol set.
#    (rust-lld links the musl target too; a fast profile, since only behaviour is compared.)
if [ "${1:-}" = "--linux-smoke" ]; then
  grep -qx $MUSL <<<"$installed" || { echo "error: target $MUSL is not installed" >&2; exit 1; }
  LINUX=("${HOST[@]}"
    --config 'target.x86_64-unknown-linux-musl.linker="rust-lld"'
    --config 'target.x86_64-unknown-linux-musl.rustflags=["-Clinker-flavor=ld.lld"]'
    --config profile.release.lto=false --config profile.release.codegen-units=16)
  cargo build --release --offline --bin smoke-linux --target $MUSL --target-dir "$WORK/target-linux" "${LINUX[@]}"
  cp "$WORK/target-linux/$MUSL/release/smoke-linux" "$OUT/smoke-linux"
  cargo build --release --offline --lib --target $MUSL --target-dir "$WORK/target-linux" "${LINUX[@]}"
  python3 "$HERE/count-symbols.py" "$WORK/target-linux/$MUSL/release/libantt_bridge.a" > "$OUT/shim-symbols-linux.txt"
  echo "the Linux (musl) build of the same shims defines $(wc -l < "$OUT/shim-symbols-linux.txt") shim symbols"
  cmp "$OUT/shim-symbols-linux.txt" "$OUT/shim-symbols-windows.txt" && echo "the Windows and Linux symbol sets are identical"
  echo "linux smoke: $OUT/smoke-linux (run smoke/run-smoke-linux.sh)"
fi
