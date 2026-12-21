/* Smoke test for the antt bridge: calls real `rattle shims` symbols over the C ABI, exactly as the
   mir2c-generated C of the compiler would. Declarations are copied from antt.shims:
     Box<T>   -> T*  (an owning pointer);   *mut Box<T> / *const Box<T> -> T**;
     &str     -> (uint8_t*, size_t) pair;   &str result -> struct Slice returned by value;
     Names    -> a list: name_count / name_at.
   Every printed line is the same on the Linux counterpart (smoke-linux), which calls the same symbols.
   usage: smoke [cache-dir]   (the directory antt's project check writes its cache to) */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

typedef struct { const uint8_t *ptr; size_t len; } Slice;
typedef uint8_t *S;  /* *mut u8 of a str */

#define P(n) rattle_shim_antt_3a_3afacade_3a_3a##n
/* name = mangled symbol; the hash suffix is part of it */
extern void *P(new_5fpath_ae60ac048cf10120)(void);
extern void  P(push_5fname_ff2694c0b9de34e1)(void **path, S s, size_t n);
extern void *P(universe_0317ec257565daf5)(uint32_t level);
extern void *P(level_5fnumber_924c664f9649455a)(uint32_t n);
extern _Bool P(binds_5felsewhere_dce4bca05ad044eb)(S a, size_t an, S b, size_t bn, size_t k);
extern void *P(arguments_83c356228dc5f703)(S a, size_t an, S b, size_t bn, size_t k);
extern void *P(binders_a7c4c5024ec0adf5)(S a, size_t an);
extern size_t P(name_5fcount_b078f443523affee)(void *const *names);
extern Slice P(name_5fat_3ef39e8539b47ef4)(void *const *names, size_t i);
extern void *P(parsed_2aa1988ea972cea2)(S a, size_t an);
extern size_t P(part_5fcount_814e122edd81bbba)(void *const *parsed);
extern uint32_t P(part_5fkind_eb741f5ecf55c0d2)(void *const *parsed, size_t i);
extern void *P(new_5fmodule_d1695542a28ef267)(void);
extern void *P(packer_5fof_8025a40001fec425)(void *const *module);
extern void  P(push_5fnode_a03306d6726a4530)(void **packer, void *term);
extern void  P(finish_015de1c355486743)(void **packer);
extern void  P(define_1af03376ca08ddbc)(void **module, S name, size_t nn, void **packer, _Bool opaque, uint32_t loc);
extern void *P(new_5fproject_626be1bf77707ecc)(void);
extern void  P(add_5fmodule_2283bf9f6ec37c43)(void **project, void *const *path, void *module);
extern void  P(export_ea96cba220e189df)(void **project, void *const *path);
extern void *P(check_c9ad2cd88fb8571c)(void *project, S cache, size_t cn, size_t threads);
extern _Bool P(is_5faccepted_da9e91f2b9113a4a)(void *const *report);
extern size_t P(error_5fcount_9d0e5b9d02ae0ce0)(void *const *report);
extern void *P(error_5fat_ca39d839756884ce)(void *const *report, size_t i);
extern Slice P(message_8ae8da74efe2f189)(void *const *error);
extern void  P(impl_2dDrop_2dfor_2dPath_3a_3adrop_9532dafb2869ae64)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dTerm_3a_3adrop_802722af7c73f7ba)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dNames_3a_3adrop_911881d634ae4fa8)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dParsed_3a_3adrop_b130de276bd7771c)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dReport_3a_3adrop_aabb1b0da706ba96)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dPacker_3a_3adrop_8640d5569ab56d2a)(void *const *p);
extern void  P(impl_2dDrop_2dfor_2dError_3a_3adrop_94e07873a873658c)(void *const *p);

#define STR(s) ((S)(s)), (sizeof(s) - 1)

static void show_names(const char *label, void *names) {
  size_t n = P(name_5fcount_b078f443523affee)(&names);
  printf("%s: %zu", label, n);
  for (size_t i = 0; i < n; i++) {
    Slice s = P(name_5fat_3ef39e8539b47ef4)(&names, i);
    printf(" [%.*s]", (int)s.len, (const char *)s.ptr);
  }
  printf("\n");
  P(impl_2dDrop_2dfor_2dNames_3a_3adrop_911881d634ae4fa8)(&names);
}

int main(int argc, char **argv) {
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY); /* so that "\n" is one byte, as on Linux: the outputs compare byte for byte */
#endif
  /* 1. owned handles: a path, a term, a level; made and dropped */
  void *path = P(new_5fpath_ae60ac048cf10120)();
  P(push_5fname_ff2694c0b9de34e1)(&path, STR("Host"));
  P(push_5fname_ff2694c0b9de34e1)(&path, STR("claims"));
  void *term = P(universe_0317ec257565daf5)(3);
  void *level = P(level_5fnumber_924c664f9649455a)(7);
  printf("handles: path=%s term=%s level=%s\n", path ? "ok" : "null", term ? "ok" : "null", level ? "ok" : "null");
  P(impl_2dDrop_2dfor_2dTerm_3a_3adrop_802722af7c73f7ba)(&term);
  /* (a level is moved into a term by the shims that take one; this one is dropped with the process) */

  /* 2. text in, bool and name lists out (the escaped names of antt's surface syntax, as UTF-8) */
  const char lam_x[] = "\xCE\xBB \xC2\xAB" "x\xC2\xBB y. y";                 /* λ «x» y. y */
  printf("binds_elsewhere: %d\n", (int)P(binds_5felsewhere_dce4bca05ad044eb)(STR(lam_x), STR("x"), 1));
  const char tot[] = "\xC2\xAB" "total\xC2\xBB a b";                           /* «total» a b */
  show_names("arguments", P(arguments_83c356228dc5f703)(STR(tot), STR("total"), 1));
  const char lam_i[] = "\xCE\xBB x. x";
  show_names("binders", P(binders_a7c4c5024ec0adf5)(STR(lam_i)));

  /* 3. a parse, read back by index */
  const char top[] = "\xCE\xBB _ _. \xE2\x8A\xA4";                               /* λ _ _. ⊤ */
  void *parsed = P(parsed_2aa1988ea972cea2)(STR(top));
  size_t parts = P(part_5fcount_814e122edd81bbba)(&parsed);
  printf("parsed: parts=%zu kind0_nonzero=%d\n", parts, (int)(P(part_5fkind_eb741f5ecf55c0d2)(&parsed, 0) != 0));
  P(impl_2dDrop_2dfor_2dParsed_3a_3adrop_b130de276bd7771c)(&parsed);

  /* 4. a whole check: a module defining t : Type 1 = Type 0, exported and checked on 2 threads */
  void *module = P(new_5fmodule_d1695542a28ef267)();
  void *packer = P(packer_5fof_8025a40001fec425)(&module);
  P(push_5fnode_a03306d6726a4530)(&packer, P(universe_0317ec257565daf5)(1));
  P(finish_015de1c355486743)(&packer);
  P(push_5fnode_a03306d6726a4530)(&packer, P(universe_0317ec257565daf5)(0));
  P(finish_015de1c355486743)(&packer);
  P(define_1af03376ca08ddbc)(&module, STR("t"), &packer, 0, 0);
  P(impl_2dDrop_2dfor_2dPacker_3a_3adrop_8640d5569ab56d2a)(&packer);
  void *project = P(new_5fproject_626be1bf77707ecc)();
  P(add_5fmodule_2283bf9f6ec37c43)(&project, &path, module);
  P(export_ea96cba220e189df)(&project, &path);
  const char *cache = argc > 1 ? argv[1] : "antt-smoke-cache";
  void *report = P(check_c9ad2cd88fb8571c)(project, (S)cache, strlen(cache), 2);
  int accepted = (int)P(is_5faccepted_da9e91f2b9113a4a)(&report);
  size_t errors = P(error_5fcount_9d0e5b9d02ae0ce0)(&report);
  printf("check: accepted=%d errors=%zu\n", accepted, errors);
  for (size_t i = 0; i < errors; i++) {
    void *e = P(error_5fat_ca39d839756884ce)(&report, i);
    Slice m = P(message_8ae8da74efe2f189)(&e);
    printf("  error %zu: %.*s\n", i, (int)m.len, (const char *)m.ptr);
    P(impl_2dDrop_2dfor_2dError_3a_3adrop_94e07873a873658c)(&e);
  }
  P(impl_2dDrop_2dfor_2dReport_3a_3adrop_aabb1b0da706ba96)(&report);
  P(impl_2dDrop_2dfor_2dPath_3a_3adrop_9532dafb2869ae64)(&path);

  /* 5. a module that must be refused: t : Type 0 = Type 0 (Type 0 has type Type 1), checked on 1 thread */
  void *bad = P(new_5fmodule_d1695542a28ef267)();
  void *bpacker = P(packer_5fof_8025a40001fec425)(&bad);
  P(push_5fnode_a03306d6726a4530)(&bpacker, P(universe_0317ec257565daf5)(0));
  P(finish_015de1c355486743)(&bpacker);
  P(push_5fnode_a03306d6726a4530)(&bpacker, P(universe_0317ec257565daf5)(0));
  P(finish_015de1c355486743)(&bpacker);
  P(define_1af03376ca08ddbc)(&bad, STR("t"), &bpacker, 0, 0);
  P(impl_2dDrop_2dfor_2dPacker_3a_3adrop_8640d5569ab56d2a)(&bpacker);
  void *bpath = P(new_5fpath_ae60ac048cf10120)();
  P(push_5fname_ff2694c0b9de34e1)(&bpath, STR("Bad"));
  void *bproject = P(new_5fproject_626be1bf77707ecc)();
  P(add_5fmodule_2283bf9f6ec37c43)(&bproject, &bpath, bad);
  P(export_ea96cba220e189df)(&bproject, &bpath);
  void *breport = P(check_c9ad2cd88fb8571c)(bproject, (S)cache, strlen(cache), 1);
  size_t berrors = P(error_5fcount_9d0e5b9d02ae0ce0)(&breport);
  printf("refused: accepted=%d errors>0=%d\n", (int)P(is_5faccepted_da9e91f2b9113a4a)(&breport), (int)(berrors > 0));
  for (size_t i = 0; i < berrors && i < 1; i++) {
    void *e = P(error_5fat_ca39d839756884ce)(&breport, i);
    Slice m = P(message_8ae8da74efe2f189)(&e);
    printf("  first error: %.*s\n", (int)m.len, (const char *)m.ptr);
    P(impl_2dDrop_2dfor_2dError_3a_3adrop_94e07873a873658c)(&e);
  }
  P(impl_2dDrop_2dfor_2dReport_3a_3adrop_aabb1b0da706ba96)(&breport);
  P(impl_2dDrop_2dfor_2dPath_3a_3adrop_9532dafb2869ae64)(&bpath);
  printf("done\n");
  return accepted ? 0 : 1;
}
