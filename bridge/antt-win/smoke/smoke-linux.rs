//! Linux counterpart of smoke.c: the same calls of the same `rattle shims` symbols, printed the same way.
//! It includes the shims itself (as the image does) and reaches them by their C names through an `extern "C"`
//! block, as the compiler's C does, so a call here and a call from smoke.c are the same call.
//! usage: smoke-linux [cache-dir]
#![allow(warnings)]

#[path = "antt.shims"]
mod shims;

use std::ffi::c_void;
use std::io::Write;

#[repr(C)]
#[derive(Clone, Copy)]
struct Slice {
    ptr: *const u8,
    len: usize,
}

type S = *mut u8;

macro_rules! shim { ($($name:ident = $c:literal ($($arg:ident : $t:ty),*) $(-> $r:ty)?;)*) => {
    mod c {
        use super::*;
        unsafe extern "C" { $(#[link_name = $c] pub fn $name($($arg: $t),*) $(-> $r)?;)* }
    }
} }

macro_rules! prefix { ($n:literal) => { concat!("rattle_shim_antt_3a_3afacade_3a_3a", $n) } }

shim! {
    new_path = "rattle_shim_antt_3a_3afacade_3a_3anew_5fpath_ae60ac048cf10120"() -> *mut c_void;
    push_name = "rattle_shim_antt_3a_3afacade_3a_3apush_5fname_ff2694c0b9de34e1"(p: *mut *mut c_void, s: S, n: usize);
    universe = "rattle_shim_antt_3a_3afacade_3a_3auniverse_0317ec257565daf5"(l: u32) -> *mut c_void;
    level_number = "rattle_shim_antt_3a_3afacade_3a_3alevel_5fnumber_924c664f9649455a"(n: u32) -> *mut c_void;
    binds_elsewhere = "rattle_shim_antt_3a_3afacade_3a_3abinds_5felsewhere_dce4bca05ad044eb"(a: S, an: usize, b: S, bn: usize, k: usize) -> bool;
    arguments = "rattle_shim_antt_3a_3afacade_3a_3aarguments_83c356228dc5f703"(a: S, an: usize, b: S, bn: usize, k: usize) -> *mut c_void;
    binders = "rattle_shim_antt_3a_3afacade_3a_3abinders_a7c4c5024ec0adf5"(a: S, an: usize) -> *mut c_void;
    name_count = "rattle_shim_antt_3a_3afacade_3a_3aname_5fcount_b078f443523affee"(n: *const *mut c_void) -> usize;
    name_at = "rattle_shim_antt_3a_3afacade_3a_3aname_5fat_3ef39e8539b47ef4"(n: *const *mut c_void, i: usize) -> Slice;
    parsed = "rattle_shim_antt_3a_3afacade_3a_3aparsed_2aa1988ea972cea2"(a: S, an: usize) -> *mut c_void;
    part_count = "rattle_shim_antt_3a_3afacade_3a_3apart_5fcount_814e122edd81bbba"(p: *const *mut c_void) -> usize;
    part_kind = "rattle_shim_antt_3a_3afacade_3a_3apart_5fkind_eb741f5ecf55c0d2"(p: *const *mut c_void, i: usize) -> u32;
    new_module = "rattle_shim_antt_3a_3afacade_3a_3anew_5fmodule_d1695542a28ef267"() -> *mut c_void;
    packer_of = "rattle_shim_antt_3a_3afacade_3a_3apacker_5fof_8025a40001fec425"(m: *const *mut c_void) -> *mut c_void;
    push_node = "rattle_shim_antt_3a_3afacade_3a_3apush_5fnode_a03306d6726a4530"(p: *mut *mut c_void, t: *mut c_void);
    finish = "rattle_shim_antt_3a_3afacade_3a_3afinish_015de1c355486743"(p: *mut *mut c_void);
    define = "rattle_shim_antt_3a_3afacade_3a_3adefine_1af03376ca08ddbc"(m: *mut *mut c_void, name: S, nn: usize, p: *mut *mut c_void, opaque: bool, loc: u32);
    new_project = "rattle_shim_antt_3a_3afacade_3a_3anew_5fproject_626be1bf77707ecc"() -> *mut c_void;
    add_module = "rattle_shim_antt_3a_3afacade_3a_3aadd_5fmodule_2283bf9f6ec37c43"(p: *mut *mut c_void, path: *const *mut c_void, m: *mut c_void);
    export = "rattle_shim_antt_3a_3afacade_3a_3aexport_ea96cba220e189df"(p: *mut *mut c_void, path: *const *mut c_void);
    check = "rattle_shim_antt_3a_3afacade_3a_3acheck_c9ad2cd88fb8571c"(p: *mut c_void, cache: S, cn: usize, threads: usize) -> *mut c_void;
    is_accepted = "rattle_shim_antt_3a_3afacade_3a_3ais_5faccepted_da9e91f2b9113a4a"(r: *const *mut c_void) -> bool;
    error_count = "rattle_shim_antt_3a_3afacade_3a_3aerror_5fcount_9d0e5b9d02ae0ce0"(r: *const *mut c_void) -> usize;
    error_at = "rattle_shim_antt_3a_3afacade_3a_3aerror_5fat_ca39d839756884ce"(r: *const *mut c_void, i: usize) -> *mut c_void;
    message = "rattle_shim_antt_3a_3afacade_3a_3amessage_8ae8da74efe2f189"(e: *const *mut c_void) -> Slice;
    drop_path = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dPath_3a_3adrop_9532dafb2869ae64"(p: *const *mut c_void);
    drop_term = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dTerm_3a_3adrop_802722af7c73f7ba"(p: *const *mut c_void);
    drop_names = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dNames_3a_3adrop_911881d634ae4fa8"(p: *const *mut c_void);
    drop_parsed = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dParsed_3a_3adrop_b130de276bd7771c"(p: *const *mut c_void);
    drop_report = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dReport_3a_3adrop_aabb1b0da706ba96"(p: *const *mut c_void);
    drop_packer = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dPacker_3a_3adrop_8640d5569ab56d2a"(p: *const *mut c_void);
    drop_error = "rattle_shim_antt_3a_3afacade_3a_3aimpl_2dDrop_2dfor_2dError_3a_3adrop_94e07873a873658c"(p: *const *mut c_void);
}

fn s(text: &str) -> (S, usize) {
    (text.as_ptr().cast_mut(), text.len())
}

unsafe fn text<'a>(slice: Slice) -> &'a str {
    unsafe { std::str::from_utf8_unchecked(std::slice::from_raw_parts(slice.ptr, slice.len)) }
}

unsafe fn show_names(label: &str, mut names: *mut c_void) {
    unsafe {
        let n = c::name_count(&names);
        let mut line = format!("{label}: {n}");
        for i in 0..n {
            line += &format!(" [{}]", text(c::name_at(&names, i)));
        }
        println!("{line}");
        c::drop_names(&names);
    }
}

fn main() {
    let cache = std::env::args().nth(1).unwrap_or_else(|| "antt-smoke-cache".to_string());
    unsafe {
        // 1. owned handles
        let mut path = c::new_path();
        let (p, n) = s("Host");
        c::push_name(&mut path, p, n);
        let (p, n) = s("claims");
        c::push_name(&mut path, p, n);
        let mut term = c::universe(3);
        let level = c::level_number(7);
        let ok = |x: *mut c_void| if x.is_null() { "null" } else { "ok" };
        println!("handles: path={} term={} level={}", ok(path), ok(term), ok(level));
        c::drop_term(&term);

        // 2. text in, bool and name lists out
        let (a, an) = s("\u{3bb} \u{ab}x\u{bb} y. y");
        let (b, bn) = s("x");
        println!("binds_elsewhere: {}", c::binds_elsewhere(a, an, b, bn, 1) as i32);
        let (a, an) = s("\u{ab}total\u{bb} a b");
        let (b, bn) = s("total");
        show_names("arguments", c::arguments(a, an, b, bn, 1));
        let (a, an) = s("\u{3bb} x. x");
        show_names("binders", c::binders(a, an));

        // 3. a parse
        let (a, an) = s("\u{3bb} _ _. \u{22a4}");
        let mut parsed = c::parsed(a, an);
        let parts = c::part_count(&parsed);
        println!("parsed: parts={parts} kind0_nonzero={}", (c::part_kind(&parsed, 0) != 0) as i32);
        c::drop_parsed(&parsed);

        // 4. a whole check
        let mut module = c::new_module();
        let mut packer = c::packer_of(&module);
        c::push_node(&mut packer, c::universe(1));
        c::finish(&mut packer);
        c::push_node(&mut packer, c::universe(0));
        c::finish(&mut packer);
        let (name, nn) = s("t");
        c::define(&mut module, name, nn, &mut packer, false, 0);
        c::drop_packer(&packer);
        let mut project = c::new_project();
        c::add_module(&mut project, &path, module);
        c::export(&mut project, &path);
        let (cp, cn) = s(&cache);
        let mut report = c::check(project, cp, cn, 2);
        let accepted = c::is_accepted(&report);
        let errors = c::error_count(&report);
        println!("check: accepted={} errors={errors}", accepted as i32);
        for i in 0..errors {
            let mut e = c::error_at(&report, i);
            println!("  error {i}: {}", text(c::message(&e)));
            c::drop_error(&e);
        }
        c::drop_report(&report);
        c::drop_path(&path);

        // 5. a module that must be refused
        let mut bad = c::new_module();
        let mut bpacker = c::packer_of(&bad);
        c::push_node(&mut bpacker, c::universe(0));
        c::finish(&mut bpacker);
        c::push_node(&mut bpacker, c::universe(0));
        c::finish(&mut bpacker);
        let (name, nn) = s("t");
        c::define(&mut bad, name, nn, &mut bpacker, false, 0);
        c::drop_packer(&bpacker);
        let mut bpath = c::new_path();
        let (p, n) = s("Bad");
        c::push_name(&mut bpath, p, n);
        let mut bproject = c::new_project();
        c::add_module(&mut bproject, &bpath, bad);
        c::export(&mut bproject, &bpath);
        let mut breport = c::check(bproject, cp, cn, 1);
        let berrors = c::error_count(&breport);
        println!("refused: accepted={} errors>0={}", c::is_accepted(&breport) as i32, (berrors > 0) as i32);
        for i in 0..berrors.min(1) {
            let mut e = c::error_at(&breport, i);
            println!("  first error: {}", text(c::message(&e)));
            c::drop_error(&e);
        }
        c::drop_report(&breport);
        c::drop_path(&bpath);
        println!("done");
        std::io::stdout().flush().unwrap();
        std::process::exit(if accepted { 0 } else { 1 });
    }
}
