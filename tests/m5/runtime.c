/* runtime.c - the Windows runtime's own functions, called directly (tests/test_security.py builds and runs
 * this in a new empty folder that has outside/keep.txt, and the junctions `link` to `outside` and `jump` to b/c).
 * One line for each check that fails; the exit code is their number. */
#define main fast_main
#include "rattle_fast_rt.c"
#undef main
#include "rattle_fast.h_"
void rattle_user_main(void) {}
int printf(const char*, ...);
int strcmp(const char*, const char*);
int strcpy_s(char*, size_t, const char*);
int strcat_s(char*, size_t, const char*);
char* strrchr(const char*, int);
char* strchr(const char*, int);
int sprintf_s(char*, size_t, const char*, ...);
static int bad, ran;
static void check(const char* what, int64_t got, int64_t want) {
    ran++;
    if (got != want) { bad++; printf("FAIL %s: %lld, want %lld\n", what, got, want); }
}
#define P(s) (uint64_t)(uintptr_t)(s)
#define AT ((uint64_t)(uint32_t)-100)
static int64_t open_at(uint64_t dir, const char* p, uint32_t flags) { return (int64_t)x_sys_openat(dir, P(p), flags, 0, rt_strlen(p)); }
static int64_t length(const char* p) {
    uint8_t st[144]; int64_t n;
    if (x_sys_newfstatat(AT, P(p), P(st), 0, rt_strlen(p))) return -1;
    memcpy(&n, st + 48, 8);
    return n;
}
static uint32_t mode_of(const char* p, int follow) {
    uint8_t st[144]; uint32_t m;
    int64_t e = follow ? (int64_t)x_sys_newfstatat(AT, P(p), P(st), 0, rt_strlen(p)) : (int64_t)x_sys_lstat(P(p), P(st), rt_strlen(p));
    if (e) return 0;
    memcpy(&m, st + 24, 4);
    return m >> 12;
}

enum { CREAT = 0100, EXCL = 0200, TRUNC = 01000, APPEND = 02000, DIR_ = 0200000, NOFOLLOW = 0400000 };
static void files(void) {
    int64_t f;
    check("lstat of a junction is a link", mode_of("link", 0), 0120000 >> 12);
    check("stat of a junction is its directory", mode_of("link", 1), 0040000 >> 12);
    check("lstat of a directory", mode_of("outside", 0), 0040000 >> 12);
    check("lstat of a file", mode_of("outside/keep.txt", 0), 0100000 >> 12);
    check("O_NOFOLLOW|O_DIRECTORY on a junction", open_at(AT, "link", DIR_ | NOFOLLOW), -20);
    check("O_NOFOLLOW on a junction", open_at(AT, "link", NOFOLLOW), -40);
    check("O_NOFOLLOW|O_CREAT|O_TRUNC on a junction", open_at(AT, "link", 2 | CREAT | TRUNC | NOFOLLOW), -40);
    check("O_CREAT|O_EXCL on a junction", open_at(AT, "link", 2 | CREAT | EXCL), -17);
    check("O_TMPFILE", open_at(AT, ".", 020000000 | DIR_ | 2), -95);
    f = open_at(AT, "link", DIR_); check("O_DIRECTORY alone follows it", f >= 3, 1); check("close", x_sys_close(f), 0);
    f = open_at(AT, "outside", DIR_ | NOFOLLOW); check("O_NOFOLLOW opens a real directory", f >= 3, 1);
    check("O_NOFOLLOW below it", (f = open_at(f, "keep.txt", NOFOLLOW)) >= 3, 1);
    x_sys_close(f); x_sys_close(f - 1);
    check("the file is whole", length("outside/keep.txt"), 8);
    f = open_at(AT, "new.txt", 1 | CREAT | NOFOLLOW); check("O_NOFOLLOW creates", f >= 3, 1);
    check("write", x_sys_write(f, P("abc"), 3), 3); x_sys_close(f);
    f = open_at(AT, "new.txt", 1 | NOFOLLOW); x_sys_close(f); check("and keeps", length("new.txt"), 3);
    f = open_at(AT, "new.txt", 1 | TRUNC | NOFOLLOW); check("O_NOFOLLOW|O_TRUNC", f >= 3, 1); x_sys_close(f); check("cuts", length("new.txt"), 0);
    f = open_at(AT, "new.txt", 1 | APPEND | NOFOLLOW); x_sys_write(f, P("abcd"), 4); x_sys_close(f); check("appends", length("new.txt"), 4);
    f = open_at(AT, "new.txt", 1 | CREAT | TRUNC | APPEND | NOFOLLOW); x_sys_close(f); check("cuts what appends", length("new.txt"), 0);
    check("rmdir of a junction", x_sys_rmdir(P("link"), 4), -20);
    check("unlinkat(AT_REMOVEDIR) of a junction", x_sys_unlinkat(AT, P("link"), 0x200, 4), -20);
    check("unlink of a directory", x_sys_unlinkat(AT, P("outside"), 0, 7), -21);
    check("unlink of a junction", x_sys_unlinkat(AT, P("link"), 0, 4), 0);
    check("the junction is gone", mode_of("link", 0), 0);
    check("what it led to is not", length("outside/keep.txt"), 8);
}

static int64_t un(const char* p, int dir) { return (int64_t)x_sys_unlinkat(AT, P(p), dir ? 0x200 : 0, rt_strlen(p)); }
static int64_t md(const char* p) { return (int64_t)x_sys_mkdir(P(p), 0755, rt_strlen(p)); }
static int64_t mv(const char* a, const char* b, int keep) { return (int64_t)x_sys_renameat2(AT, P(a), AT, P(b), (uint64_t)keep, rt_strlen(a), rt_strlen(b)); }
static int64_t put(const char* p, const char* text) {
    int64_t f = open_at(AT, p, 1 | CREAT | TRUNC), n;
    if (f < 0) return f;
    n = (int64_t)x_sys_write(f, P(text), rt_strlen(text)); x_sys_close(f);
    return n;
}
__declspec(dllimport) BOOL __stdcall SetFileAttributesW(const uint16_t*, DWORD);
__declspec(dllimport) BOOL __stdcall CreatePipe(HANDLE*, HANDLE*, void*, DWORD);
static int spelled(const char* folder, const char* name) {          /* whether a listing has this very name */
    uint8_t b[4096]; int64_t f = open_at(AT, folder, DIR_), n, i; int yes = 0;
    while ((n = (int64_t)x_sys_getdents64(f, P(b), sizeof b)) > 0)
        for (i = 0; i < n; i += *(uint16_t*)(b + i + 16)) if (!strcmp((char*)b + i + 19, name)) yes = 1;
    x_sys_close(f);
    return yes;
}
static int entries(int64_t f, uint64_t room, int removing, const char* folder) {     /* but . and .. */
    uint8_t b[4096]; char p[400]; int64_t n, i; int seen = 0;
    while ((n = (int64_t)x_sys_getdents64(f, P(b), room)) > 0)
        for (i = 0; i < n; i += *(uint16_t*)(b + i + 16)) {
            const char* name = (char*)b + i + 19;
            if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
            seen++;
            if (removing) { sprintf_s(p, sizeof p, "%s/%s", folder, name); check("unlink in a listing", un(p, 0), 0); }
        }
    check("the listing ends", n, 0);
    return seen;
}
static void linux_ways(void) {
    int64_t f, g; int i; char p[700]; HANDLE r, w; uint16_t wide[300];
    /* rename */
    check("mkdir", md("Empty"), 0);
    check("an empty directory onto itself", mv("Empty", "Empty", 0), 0); check("stays", mode_of("Empty", 0), 4);
    check("to another case", mv("Empty", "eMPTY", 0), 0); check("has it", spelled(".", "eMPTY") && !spelled(".", "Empty"), 1);
    check("a full one to another case", md("eMPTY/sub") || mv("eMPTY", "Empty", 0), 0); check("keeps what is in it", mode_of("Empty/sub", 0), 4);
    check("a directory into itself", mv("Empty", "Empty/sub", 0), -22); check("removes nothing", mode_of("Empty/sub", 0), 4);
    check("onto one that is not empty", (md("Other"), mv("Other", "Empty", 0)), -39);
    check("onto an empty one", mv("Other", "Empty/sub", 0), 0); check("it is gone", mode_of("Other", 0), 0);
    put("a.txt", "aa"); put("b.txt", "bbb");
    check("a file onto a directory", mv("a.txt", "Empty", 0), -21); check("a directory onto a file", mv("Empty", "a.txt", 0), -20);
    check("RENAME_NOREPLACE", mv("a.txt", "b.txt", 1), -17);
    for (i = 0; i < 6; i++) wide[i] = (uint8_t)"b.txt"[i];
    SetFileAttributesW(wide, 1 /* READONLY */);
    check("onto a read-only file", mv("a.txt", "b.txt", 0), 0); check("replaces it", length("b.txt"), 2);
    SetFileAttributesW(wide, 1); check("unlink of a read-only file", un("b.txt", 0), 0);
    put("b.txt", "bbb"); SetFileAttributesW(wide, 2 /* HIDDEN */);
    check("O_CREAT|O_TRUNC of a hidden file", put("b.txt", "c"), 1); check("cuts it", length("b.txt"), 1);
    check("and it stays hidden", GetFileAttributesW(wide) & 2, 2);
    /* an open file goes at once */
    f = open_at(AT, "b.txt", 0); check("unlink of an open file", un("b.txt", 0), 0); check("its name is free", put("b.txt", "new"), 3);
    x_sys_close(f); check("and the new one stays", length("b.txt"), 3);
    /* directories and flags */
    f = open_at(AT, "Empty", 0); check("a directory opens for reading", f >= 3, 1);
    check("read of it", x_sys_read(f, P(p), 8), -21); x_sys_close(f);
    check("for writing", open_at(AT, "Empty", 1), -21); check("O_CREAT", open_at(AT, "Empty", 1 | CREAT), -21);
    check("O_DIRECTORY|O_RDWR", open_at(AT, "Empty", 2 | DIR_), -21); check("O_EXCL", open_at(AT, "Empty", 1 | CREAT | EXCL), -17);
    f = open_at(AT, "b.txt", 1 | APPEND | TRUNC); check("O_APPEND|O_TRUNC", f >= 3, 1); x_sys_close(f); check("cuts", length("b.txt"), 0);
    check("O_DIRECTORY of a file", open_at(AT, "b.txt", DIR_), -20);
    /* names that Win32 would shorten */
    put("x", "keep"); check("a name with a dot at its end", put("x.", "dot"), 3); check("and one with a space", put("x ", "blank"), 5);
    check("are other files", length("x") == 4 && length("x.") == 3 && length("x ") == 5, 1);
    check("unlink", un("x.", 0) || un("x ", 0), 0); check("the plain one stays", length("x"), 4);
    /* .. is the parent of where a link leads */
    check("mkdir a, b/c", md("a") || md("b") || md("b/c"), 0); put("a/victim", "a"); put("b/victim", "bb");
    check("rename of the junction", mv("jump", "a/j", 0), 0);             /* it leads to b/c */
    check("stat through link/..", length("a/j/../victim"), 2);
    check("unlink through link/..", un("a/j/../victim", 0), 0);
    check("takes the one that Linux takes", length("a/victim") == 1 && length("b/victim") == -1, 1);
    check("missing/.. is missing", open_at(AT, "nope/../x", 0), -2); check("file/.. is no directory", open_at(AT, "x/../x", 0), -20);
    f = open_at(AT, "a", DIR_); check("link/.. below a dirfd", (g = open_at(f, "j/../c", DIR_)) >= 3, 1); x_sys_close(g);
    check(".. of a dirfd", (g = open_at(f, "../x", 0)) >= 3, 1); x_sys_close(g); x_sys_close(f);
    check("unlink of it", un("a/j", 0), 0); check("b/c stays", mode_of("b/c", 0), 4);
    /* long paths */
    strcpy_s(p, sizeof p, "deep");
    check("mkdir deep", md(p), 0);
    for (i = 0; i < 12; i++) { strcat_s(p, sizeof p, "/a-name-of-forty-characters-for-this-test"); if (md(p)) check("mkdir of a long path", i, -1); }
    strcat_s(p, sizeof p, "/f"); check("write to a long path", put(p, "far"), 3); check("read it", length(p), 3);
    check("rename in it", mv(p, "near", 0) || mv("near", p, 0), 0); check("unlink", un(p, 0), 0);
    for (i = 0; i < 13; i++) { *strrchr(p, '/') = 0; if (un(p, 1)) check("rmdir of a long path", i, -1); if (!strchr(p, '/')) break; }
    check("deep is gone", mode_of("deep", 0), 0);
    /* a listing while its entries go */
    check("mkdir many", md("many"), 0);
    for (i = 0; i < 300; i++) { sprintf_s(p, sizeof p, "many/file-%d", i); put(p, "x"); }
    f = open_at(AT, "many", DIR_);
    check("a listing in small parts", entries(f, 64, 0, 0), 300);
    check("rewind", x_sys_lseek(f, 0, 0), 0); check("again, removing", entries(f, 512, 1, "many"), 300); x_sys_close(f);
    check("rmdir", un("many", 1), 0);
    /* errors by their names */
    if (CreatePipe(&r, &w, 0, 0)) {
        uint64_t fd = rt_fd_reserve(); rt_fd_set(fd, w); CloseHandle(r);
        check("write to a pipe that nobody reads", x_sys_write(fd, P("x"), 1), -32); x_sys_close(fd);
    }
    check("NOT_SAME_DEVICE", rt_errno_of(17), 18);
}

/* whoever made a pipe may learn who this process is, and may not act as it */
__declspec(dllimport) HANDLE __stdcall CreateNamedPipeW(const uint16_t*, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, void*);
__declspec(dllimport) BOOL __stdcall ConnectNamedPipe(HANDLE, void*);
__declspec(dllimport) HANDLE __stdcall GetCurrentThread(void);
__declspec(dllimport) DWORD __stdcall WaitForSingleObject(HANDLE, DWORD);
__declspec(dllimport) BOOL __stdcall ImpersonateNamedPipeClient(HANDLE);
__declspec(dllimport) BOOL __stdcall RevertToSelf(void);
__declspec(dllimport) BOOL __stdcall OpenThreadToken(HANDLE, DWORD, BOOL, HANDLE*);
__declspec(dllimport) BOOL __stdcall GetTokenInformation(HANDLE, int, void*, DWORD, DWORD*);
static DWORD level = 99;
static DWORD __stdcall server(void* pipe) {
    uint8_t b[4]; DWORD n; HANDLE t;
    ConnectNamedPipe(pipe, 0);
    ReadFile(pipe, b, 1, &n, 0);
    if (ImpersonateNamedPipeClient(pipe)) {
        BOOL ok = OpenThreadToken(GetCurrentThread(), 8 /* TOKEN_QUERY */, 1, &t);
        RevertToSelf();
        if (ok) { GetTokenInformation(t, 9 /* TokenImpersonationLevel */, &level, 4, &n); CloseHandle(t); }
    }
    return 0;
}
__declspec(dllimport) DWORD __stdcall GetCurrentProcessId(void);
int sprintf_s(char*, size_t, const char*, ...);
static void pipes(void) {
    char name[64]; uint16_t w[64]; int i; int64_t f; HANDLE pipe, t;
    sprintf_s(name, sizeof name, "\\\\.\\pipe\\rattle-win-test-%lu", GetCurrentProcessId());
    for (i = 0; (w[i] = (uint8_t)name[i]) != 0; i++) {}
    pipe = CreateNamedPipeW(w, 3 /* DUPLEX */, 0, 1, 64, 64, 0, 0);
    t = CreateThread(0, 0, server, pipe, 0, 0);
    f = open_at(AT, name, 2);
    check("a pipe opens", f >= 3, 1);
    x_sys_write(f, P("x"), 1);
    WaitForSingleObject(t, 5000);
    check("its server's level is SecurityIdentification", level, 1);
}

/* the end of a path, and names that mean something else to Win32 */
static int64_t rmdir_(const char* p) { return (int64_t)x_sys_rmdir(P(p), rt_strlen(p)); }
static int64_t seek(int64_t f, int64_t to, int how) { return (int64_t)x_sys_lseek((uint64_t)f, (uint64_t)to, (uint64_t)how); }
static void last_names(void) {
    int64_t f, g; uint8_t b[4096], st[144]; int i; uint32_t m;
    static const char* const same[] = {"L/f/.", "L/f/", "L/f/./", "L/d/../f/.", "L/f/x", "L/f/x/y", "L/f/..", "L/f/../f"};
    check("mkdir L", md("L"), 0); check("mkdir L/d", md("L/d"), 0); check("mkdir L/d/sub", md("L/d/sub"), 0);
    check("L/f", put("L/f", "text"), 4);
    for (i = 0; i < 8; i++) {
        const char* p = same[i];
        check(p, (int64_t)x_sys_newfstatat(AT, P(p), P(st), 0, rt_strlen(p)), -20);
        check("unlink", un(p, 0), -20); check("rmdir", un(p, 1), -20); check("rename", mv(p, "L/other", 0), -20);
        check("open and truncate", open_at(AT, p, 1 | TRUNC), -20); check("open", open_at(AT, p, 0), -20);
        check("mkdir", md(p), i == 1 ? -17 : -20);
    }
    check("L/f is whole", length("L/f"), 4);
    /* . and .. */
    check("rmdir of d/sub/.", rmdir_("L/d/sub/."), -22); check("rmdir of d/sub/./", rmdir_("L/d/sub/./"), -22); check("rmdir of d/sub/..", rmdir_("L/d/sub/.."), -39);
    check("unlink of d/sub/.", un("L/d/sub/.", 0), -21); check("unlink of d/sub/..", un("L/d/sub/..", 0), -21);
    f = open_at(AT, "L/d/sub", DIR_);
    check("unlinkat(sub, .)", (int64_t)x_sys_unlinkat((uint64_t)f, P("."), 0x200, 1), -22); x_sys_close((uint64_t)f);
    check("rename of d/.", mv("L/d/.", "L/z", 0), -16); check("rename of d/sub/..", mv("L/d/sub/..", "L/z", 0), -16);
    check("rename onto d/.", mv("L/f", "L/d/.", 0), -16); check("rename onto d/. that must not be", mv("L/f", "L/d/.", 1), -17);
    check("mkdir of d/.", md("L/d/."), -17); check("mkdir of new/.", md("L/new/."), -2); check("no new", mode_of("L/new", 0), 0);
    check("d/sub stays", mode_of("L/d/sub", 0), 4); check("stat of d/.", mode_of("L/d/.", 1), 4);
    /* name/ */
    check("L/keep", put("L/keep", "precious"), 8);
    check("a file onto keep/", mv("L/f", "L/keep/", 0), -20); check("keep is whole", length("L/keep"), 8);
    check("a file to new/", mv("L/f", "L/new/", 0), -20); check("a file onto d/", mv("L/f", "L/d/", 0), -20); check("L/f stays", length("L/f"), 4);
    check("a directory to moved/", mv("L/d", "L/moved/", 0), 0); check("and back", mv("L/moved/", "L/d", 0), 0);
    check("unlink of link/", un("link/", 0), -20); check("unlink of link/.", un("link/.", 0), -21); check("rename of link/", mv("link/", "gone", 0), -20);
    check("link stays", mode_of("link", 0), 0120000 >> 12);
    /* : and devices */
    check("create of note:1", open_at(AT, "L/note:1", 1 | CREAT), -22); check("nor of note", mode_of("L/note", 0), 0);
    check("a stream of f", open_at(AT, "L/f:s", 1 | CREAT), -22); check("rename to a stream", mv("L/f", "L/f2:x", 0), -22);
    check("a:1 is no drive", open_at(AT, "a:1", 1 | CREAT), -22);
    check("L/nul", put("L/nul", "kept"), 4); check("is a file", length("L/nul"), 4); check("listed", spelled("L", "nul"), 1);
    check("L/Com1.txt", put("L/Com1.txt", "kept"), 4); check("listed too", spelled("L", "Com1.txt"), 1);
    check("L/computer", put("L/computer", "kept"), 4); check("L/null", put("L/null", "kept"), 4);
    check("unlink L/nul", un("L/nul", 0), 0); check("unlink L/Com1.txt", un("L/Com1.txt", 0), 0); check("unlink L/computer", un("L/computer", 0), 0); check("unlink L/null", un("L/null", 0), 0);
    check("nul alone is the device", mode_of("nul", 1), 0020000 >> 12);
    /* AT_EMPTY_PATH of the current directory; a folder that was removed while open */
    check("stat of the current directory", (int64_t)x_sys_newfstatat(AT, P(""), P(st), 0x1000, 0), 0); memcpy(&m, st + 24, 4); check("is one", m >> 12, 4);
    check("mkdir L/dead", md("L/dead"), 0); f = open_at(AT, "L/dead", DIR_); check("rmdir L/dead", rmdir_("L/dead"), 0);
    check("create in it", open_at((uint64_t)f, "x", 1 | CREAT), -2); check("open in it", open_at((uint64_t)f, "x", 0), -2); x_sys_close((uint64_t)f);
    /* the wrong way through an fd */
    f = open_at(AT, "L/f", 0); g = open_at(AT, "L/f", 1);
    check("write to one for reading", (int64_t)x_sys_write((uint64_t)f, P("x"), 1), -9); check("read from one for writing", (int64_t)x_sys_read((uint64_t)g, P(b), 1), -9);
    x_sys_close((uint64_t)f); x_sys_close((uint64_t)g);
    /* a directory's offset */
    f = open_at(AT, "L", DIR_);
    check("at the start", seek(f, 0, 1), 0);
    check(". and ..", (int64_t)x_sys_getdents64((uint64_t)f, P(b), 64), 48); check("after two", seek(f, 0, 1), 2); check("to where it is", seek(f, 2, 0), 2);
    check("elsewhere", seek(f, 3, 0), -22); check("from the end", seek(f, 0, 2), -22);
    check("the rest", entries(f, sizeof b, 0, "L"), 3);
    check("rewind", seek(f, 0, 0), 0); check("all", entries(f, sizeof b, 0, "L"), 3); x_sys_close((uint64_t)f);
    f = open_at(AT, "L/f", 0); check("that fd is a file now", seek(f, 3, 0), 3); check("from its end", seek(f, 0, 2), 4); x_sys_close((uint64_t)f);
    un("L/f", 0); un("L/keep", 0); rmdir_("L/d/sub"); rmdir_("L/d"); check("L is empty at the end", rmdir_("L"), 0);
}

/* --portable: what replaces an instruction gives the same bits */
static uint64_t seed = 88172645463325252ULL;
static uint64_t next(void) { seed ^= seed << 13; seed ^= seed >> 7; return seed ^= seed << 17; }
static const uint64_t odd[] = {0, 1, 0x8000000000000000ULL, 0x7ff0000000000000ULL, 0xfff0000000000000ULL, 0x7ff8000000000001ULL, 0x7ff0000000000001ULL,
    0x3ff0000000000000ULL, 0xbff0000000000001ULL, 0x000fffffffffffffULL, 0x0010000000000000ULL, 0x7fefffffffffffffULL, 0x3ca0000000000000ULL,
    0x7f800000, 0xff800000, 0x7fc00001, 0x3f800001, 0x00800000, 0x007fffff, 0x7f7fffff};
static void dispatch(void) {
    int i, k; uint32_t real = rt_isa_probe(); int64_t t0, t1, f, best = 1 << 30;
    if (!(real & ISA_FMA) || !(real & ISA_POPCNT)) { printf("SKIP: this CPU has no FMA3 to compare with\n"); return; }
    for (i = 0; i < 3000000; i++) {
        uint64_t v[3], hard, soft; int wide = i & 1;
        for (k = 0; k < 3; k++) {
            v[k] = next() % 5 ? next() : odd[next() % (sizeof odd / 8)];
            if (i % 3 == 0) v[k] = wide ? (v[k] & 0x800fffffffffffffULL) | (0x3f0ULL + next() % 32) << 52 : (v[k] & 0x807fffff) | (0x70 + next() % 32) << 23;
        }
        /* cancellation, where rounding twice shows */
        if (i % 7 == 0) v[2] = x_fbinary(OP_MUL, wide, v[0], v[1]) ^ (wide ? 1ULL << 63 : 1ULL << 31);
        rt_fma3 = 1; hard = x_fma(wide, v[0], v[1], v[2]);
        rt_fma3 = 0; soft = x_fma(wide, v[0], v[1], v[2]);
        if (hard != soft) { check("fma without FMA3", (int64_t)soft, (int64_t)hard); printf("  wide=%d %llx %llx %llx\n", wide, v[0], v[1], v[2]); if (bad > 5) break; }
        rt_isa = 0; soft = rt_unary(OPU_POPCNT, 64, 0, v[0]);
        rt_isa = real; hard = rt_unary(OPU_POPCNT, 64, 0, v[0]);
        if (hard != soft) { check("popcount without POPCNT", (int64_t)soft, (int64_t)hard); break; }
    }
    /* a product too small for the format keeps its sign when 0 is added */
    for (i = 0; i < 200000; i++) {
        uint64_t x = next(), y = next(), z = i & 2 ? 0x8000000000000000ULL : 0, hard, soft; int wide = i & 1;
        if (wide) { x = (x & 0x800fffffffffffffULL) | (0x1e0 + x % 48) << 52; y = (y & 0x800fffffffffffffULL) | (0x1e0 + y % 48) << 52; }
        else { x = (x & 0x807fffff) | (0x30 + (x >> 40) % 24) << 23; y = (y & 0x807fffff) | (0x30 + (y >> 40) % 24) << 23; z >>= 32; }
        rt_fma3 = 1; hard = x_fma(wide, x, y, z);
        rt_fma3 = 0; soft = x_fma(wide, x, y, z);
        if (hard != soft) { check("fma of a tiny product without FMA3", (int64_t)soft, (int64_t)hard); break; }
    }
   
    rt_fma3 = 0; check("tiny * tiny + 0 without FMA3", (int64_t)x_fma(1, 0x9d9d91d9151f5050ULL, 0x1e285ae8677fd005ULL, 0), (int64_t)0x8000000000000000ULL);
   
    ran += 3;
    rt_fma3 = 1;
    QueryPerformanceFrequency(&f);
    for (i = 0; i < 50; i++) { QueryPerformanceCounter(&t0); rt_isa = rt_isa_probe(); QueryPerformanceCounter(&t1); if (t1 - t0 < best) best = t1 - t0; }
    printf("startup dispatch: %lld ns\n", best * 1000000000 / f);
    check("startup dispatch below 1 ms", best * 1000000000 / f < 1000000, 1);
}
int main(void) {
    rt_isa = rt_isa_probe();
    rt_thread_init();
    last_names(); files(); linux_ways(); pipes(); dispatch();
    printf("runtime: checks=%d fail=%d\n", ran, bad);
    return bad;
}
