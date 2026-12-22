/* rattle_tune.c - the auto-tuner: what this PC is, and how much work the Rattle toolchain should give it.
 *
 * It asks the CPU (CPUID) and Windows, needs no administrator rights and no shell, and imports kernel32
 * only (advapi32 is loaded from System32 for three registry values). The answer is kept in
 * %LOCALAPPDATA%\rattle-win\tune-v1.bin. Reading it back checks it against the PC as it is now, and takes
 * well under 1 ms. What changes from minute to minute (free memory) is never kept: tune_plan takes it live.
 *
 * Three builds of this one file (tools/winenv.py):
 *   /DTUNE_DLL       rattle_tune.dll, which the Python drivers call
 *   /DTUNE_EXE       rattle-tune.exe, a program without a C runtime
 *   /DTUNE_BUILTIN   part of rattle.exe itself: `rattle.exe tune`
 *
 * usage: rattle-tune [--refresh | --live] [--json]
 *   --refresh   ask everything again and replace the cache       --live   ask again and write nothing */
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <winioctl.h>
#include <stdint.h>
#include "rattle_isa.h"

#define TUNE_VERSION 1u
#define TUNE_PATH 520

enum { STORE_UNKNOWN, STORE_NVME, STORE_SSD, STORE_HDD };

/* Fixed size and no pointers: this is the cache file, and the ctypes structure in tools/winenv.py */
typedef struct {
    char magic[8];                       /* "RTLTUNE" */
    uint32_t version, size;
    uint32_t signature[4];               /* CPUID 0 EAX, 1 EAX, 1 ECX, 7 EBX: another CPU, another answer */
    uint32_t isa, os_build;
    uint32_t physical, logical, p_cores, e_cores, p_logical, e_logical, groups, packages;
    uint32_t l1d_kb, l2_kb, l3_kb, line; /* of one cache, the largest; l2_total and l3_total: of all */
    uint32_t l2_total_kb, l3_total_kb;
    uint64_t ram;
    uint8_t storage[32];                 /* STORE_ of drives A: to Z: */
    char vendor[16], brand[52], pad[4];
    wchar_t vc[TUNE_PATH], kit[TUNE_PATH];   /* ...\VC\Tools\MSVC\VERSION, ...\Windows Kits\10, or empty */
    wchar_t sdk[32];                     /* the newest SDK there with headers and libraries */
    wchar_t instances[TUNE_PATH];        /* where Visual Studio's installer keeps a folder for each one installed, */
    uint64_t instances_time;             /* and when one was last added or removed; 0: no such folder */
    uint64_t check;                      /* FNV-1a of all before it: a torn file, not an attack */
} tune_profile;

typedef struct {
    uint64_t total, free, commit_free;
    uint64_t cpus;                       /* that this process may use (start /affinity, a job); 0: not known */
} tune_memory;
typedef struct {
    uint32_t compile_jobs, lower_jobs, prove_jobs, prove_threads;
    uint64_t reserve, budget;            /* memory left to the rest of the PC, and what is to spend */
} tune_plan_t;

#ifdef TUNE_DLL
#define TUNE_API __declspec(dllexport)
#else
#define TUNE_API
#endif

#ifndef TUNE_BUILTIN
#pragma function(memset, memcpy, memcmp)
void* __cdecl memset(void* d, int c, size_t n) { volatile char* p = (volatile char*)d; while (n--) *p++ = (char)c; return d; }
void* __cdecl memcpy(void* d, const void* s, size_t n) { volatile char* p = (volatile char*)d; const char* q = (const char*)s; while (n--) *p++ = *q++; return d; }
int __cdecl memcmp(const void* a, const void* b, size_t n) {
    const unsigned char *p = (const unsigned char*)a, *q = (const unsigned char*)b;
    for (; n--; p++, q++) if (*p != *q) return *p - *q;
    return 0;
}
#endif

/* ---- strings. Every copy has a bound; a result that does not fit is 0 and an empty string. */
static size_t len16(const wchar_t* s) { size_t n = 0; while (s[n]) n++; return n; }
static int join(wchar_t* out, size_t room, const wchar_t* a, const wchar_t* b, const wchar_t* c) {
    const wchar_t* part[3]; size_t n = 0; int i;
    part[0] = a; part[1] = b; part[2] = c;
    for (i = 0; i < 3; i++) {
        const wchar_t* s = part[i];
        for (; s && *s; s++) { if (n + 1 >= room) { out[0] = 0; return 0; } out[n++] = *s; }
    }
    out[n] = 0;
    return 1;
}
static int is_file(const wchar_t* p) { DWORD a = GetFileAttributesW(p); return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY); }
static int full_path(const wchar_t* p) {           /* X:\...: never relative, never a share or a device */
    wchar_t c = p[0] | 32;
    return c >= 'a' && c <= 'z' && p[1] == ':' && p[2] == '\\';
}
/* 14.9 < 14.50: numbers, not letters */
static int version_less(const wchar_t* a, const wchar_t* b) {
    for (;;) {
        uint64_t x = 0, y = 0;
        while (*a >= '0' && *a <= '9') x = x * 10 + (*a++ - '0');
        while (*b >= '0' && *b <= '9') y = y * 10 + (*b++ - '0');
        if (x != y) return x < y;
        if (!*a || !*b) return !*a && *b;
        a++; b++;
    }
}

/* ---- the PC */
static void signature_of(uint32_t s[4]) {
    int r[4];
    __cpuid(r, 0); s[0] = (uint32_t)r[0];
    __cpuid(r, 1); s[1] = (uint32_t)r[0]; s[2] = (uint32_t)r[2];
    s[3] = 0;
    if (s[0] >= 7) { __cpuidex(r, 7, 0); s[3] = (uint32_t)r[1]; }
}
static uint32_t os_build(void) { return *(volatile const uint32_t*)0x7FFE0260; }  /* KUSER_SHARED_DATA.NtBuildNumber */

static uint32_t bits_of(const GROUP_AFFINITY* g) {
    uint64_t m = g->Mask; uint32_t n = 0;
    while (m) { m &= m - 1; n++; }
    return n;
}
static void probe_cpu(tune_profile* p) {
    int r[4], i;
    DWORD size = 0;
    uint8_t *all, *at;
    BYTE best = 0;
    signature_of(p->signature);
    p->isa = rt_isa_probe();
    __cpuid(r, 0);
    memcpy(p->vendor, &r[1], 4); memcpy(p->vendor + 4, &r[3], 4); memcpy(p->vendor + 8, &r[2], 4);
    __cpuid(r, (int)0x80000000);
    if ((uint32_t)r[0] >= 0x80000004u)
        for (i = 0; i < 3; i++) { __cpuid(r, (int)(0x80000002u + i)); memcpy(p->brand + 16 * i, r, 16); }
    for (i = 47; i >= 0 && (p->brand[i] == ' ' || !p->brand[i]); i--) p->brand[i] = 0;

    p->logical = GetActiveProcessorCount(ALL_PROCESSOR_GROUPS);
    p->groups = GetActiveProcessorGroupCount();
    GetLogicalProcessorInformationEx(RelationAll, 0, &size);
    all = size ? (uint8_t*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, size) : 0;
    if (all && GetLogicalProcessorInformationEx(RelationAll, (SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*)all, &size)) {
        #define EACH(x) for (at = all; at < all + size; at += ((SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*)at)->Size) { \
            SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX* x = (SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*)at; if (!x->Size) break;
        EACH(x) if (x->Relationship == RelationProcessorCore && x->Processor.EfficiencyClass > best) best = x->Processor.EfficiencyClass; }
        EACH(x)
            if (x->Relationship == RelationProcessorPackage) p->packages++;
            else if (x->Relationship == RelationProcessorCore) {
                uint32_t n = 0; WORD g;
                for (g = 0; g < x->Processor.GroupCount; g++) n += bits_of(&x->Processor.GroupMask[g]);
                p->physical++;
                /* the highest class is the performance cores; a CPU of one kind has only those */
                if (x->Processor.EfficiencyClass == best) { p->p_cores++; p->p_logical += n; }
                else { p->e_cores++; p->e_logical += n; }
            } else if (x->Relationship == RelationCache && x->Cache.Type != CacheInstruction) {
                uint32_t kb = x->Cache.CacheSize >> 10;
                if (x->Cache.Level == 1) { if (kb > p->l1d_kb) p->l1d_kb = kb; p->line = x->Cache.LineSize; }
                if (x->Cache.Level == 2) { if (kb > p->l2_kb) p->l2_kb = kb; p->l2_total_kb += kb; }
                if (x->Cache.Level == 3) { if (kb > p->l3_kb) p->l3_kb = kb; p->l3_total_kb += kb; }
            }
        }
        #undef EACH
    }
    if (all) HeapFree(GetProcessHeap(), 0, all);
    if (!p->logical) p->logical = 1;
    if (!p->physical) { p->physical = p->p_cores = p->logical; p->p_logical = p->logical; }
}

/* A volume opened with no access rights at all needs no administrator, and answers these two. */
static uint8_t probe_drive(wchar_t letter) {
    wchar_t root[] = L"X:\\", device[] = L"\\\\.\\X:";
    STORAGE_PROPERTY_QUERY q;
    union { STORAGE_DEVICE_DESCRIPTOR d; DEVICE_SEEK_PENALTY_DESCRIPTOR s; uint64_t room[128]; } a;
    DWORD got = 0;
    uint8_t kind = STORE_UNKNOWN;
    HANDLE h;
    root[0] = device[4] = letter;
    if (GetDriveTypeW(root) != DRIVE_FIXED) return STORE_UNKNOWN;
    h = CreateFileW(device, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, 0, OPEN_EXISTING, 0, 0);
    if (h == INVALID_HANDLE_VALUE) return STORE_UNKNOWN;
    memset(&q, 0, sizeof q); memset(&a, 0, sizeof a);
    q.PropertyId = StorageDeviceSeekPenaltyProperty;
    if (DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, &q, sizeof q, &a, sizeof a, &got, 0) && got >= sizeof a.s)
        kind = a.s.IncursSeekPenalty ? STORE_HDD : STORE_SSD;
    memset(&a, 0, sizeof a);
    q.PropertyId = StorageDeviceProperty;
    if (DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, &q, sizeof q, &a, sizeof a, &got, 0)
        && got >= (DWORD)FIELD_OFFSET(STORAGE_DEVICE_DESCRIPTOR, RawPropertiesLength) && a.d.BusType == BusTypeNvme) kind = STORE_NVME;
    CloseHandle(h);
    return kind;
}

/* ---- MSVC and the Windows SDK. Machine-wide places only (HKEY_LOCAL_MACHINE, and what Visual Studio's own
   locator says), so that no variable of the environment chooses the compiler that is found. The cache is
   the user's own file, and is trusted as far as the rest of the user's profile is. */
typedef LSTATUS (WINAPI* reg_get_fn)(HKEY, LPCWSTR, LPCWSTR, DWORD, LPDWORD, PVOID, LPDWORD);
static int machine_value(const wchar_t* key, const wchar_t* name, DWORD view, wchar_t* out, DWORD room) {
    static reg_get_fn get;
    DWORD bytes = room * sizeof *out;
    if (!get) {
        HMODULE m = LoadLibraryExW(L"advapi32.dll", 0, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (m) get = (reg_get_fn)(void*)GetProcAddress(m, "RegGetValueW");
    }
    if (get && !get(HKEY_LOCAL_MACHINE, key, name, RRF_RT_REG_SZ | view, 0, out, &bytes) && full_path(out)) return 1;
    out[0] = 0;
    return 0;
}
static int has_cl(const wchar_t* vc) {
    static wchar_t p[TUNE_PATH + 64];
    return full_path(vc) && join(p, TUNE_PATH + 64, vc, L"\\bin\\Hostx64\\x64\\cl.exe", 0) && is_file(p);
}
static int has_sdk(const wchar_t* kit, const wchar_t* version) {
    static wchar_t a[TUNE_PATH + 64], b[TUNE_PATH + 64];
    return full_path(kit) && version[0]
        && join(a, TUNE_PATH + 64, kit, L"\\Lib\\", version) && join(b, TUNE_PATH + 64, a, L"\\um\\x64\\kernel32.lib", 0) && is_file(b)
        && join(a, TUNE_PATH + 64, kit, L"\\Include\\", version) && join(b, TUNE_PATH + 64, a, L"\\um\\windows.h", 0) && is_file(b);
}
/* the first line that vswhere prints for these words, or 0 */
static int vswhere(const wchar_t* exe, const wchar_t* words, wchar_t* out, size_t room) {
    static wchar_t line[TUNE_PATH + 256], quoted[TUNE_PATH + 4];
    static char said[4096];
    SECURITY_ATTRIBUTES inherit;
    STARTUPINFOEXW si;
    PROCESS_INFORMATION pi;
    HANDLE r = 0, w = 0;
    DWORD n = 0, got = 0;
    SIZE_T bytes = 0;
    int i, ok = 0;
    out[0] = 0;
    memset(&inherit, 0, sizeof inherit); inherit.nLength = sizeof inherit; inherit.bInheritHandle = TRUE;
    memset(&si, 0, sizeof si); memset(&pi, 0, sizeof pi);
    if (!join(quoted, TUNE_PATH + 4, L"\"", exe, L"\" ") || !join(line, TUNE_PATH + 256, quoted, words, 0)) return 0;
    if (!CreatePipe(&r, &w, &inherit, 0)) return 0;
    SetHandleInformation(r, HANDLE_FLAG_INHERIT, 0);
    /* it inherits this one handle and no other of the caller's */
    InitializeProcThreadAttributeList(0, 1, 0, &bytes);
    si.lpAttributeList = (LPPROC_THREAD_ATTRIBUTE_LIST)HeapAlloc(GetProcessHeap(), 0, bytes);
    if (si.lpAttributeList && InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &bytes)) {
        if (UpdateProcThreadAttribute(si.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, &w, sizeof w, 0, 0)) {
            si.StartupInfo.cb = sizeof si;
            si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
            si.StartupInfo.hStdOutput = si.StartupInfo.hStdError = w;
            ok = CreateProcessW(exe, line, 0, 0, TRUE, CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT, 0, 0, &si.StartupInfo, &pi);
        }
        DeleteProcThreadAttributeList(si.lpAttributeList);
    }
    if (si.lpAttributeList) HeapFree(GetProcessHeap(), 0, si.lpAttributeList);
    CloseHandle(w);
    if (ok) {
        while (n < sizeof said - 1 && ReadFile(r, said + n, (DWORD)(sizeof said - 1 - n), &got, 0) && got) n += got;
        CloseHandle(r); r = 0;                            /* one that says more than that gets a broken pipe */
        if (WaitForSingleObject(pi.hProcess, 10000) != WAIT_OBJECT_0) TerminateProcess(pi.hProcess, 1);
        CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
    }
    if (r) CloseHandle(r);
    for (i = 0; i < (int)n && said[i] != '\r' && said[i] != '\n'; i++) {}
    if (!i || i >= (int)room) return 0;
    i = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, said, i, out, (int)room - 1);
    out[i > 0 ? i : 0] = 0;
    return i > 0 && full_path(out);
}
/* the newest version in a folder that is newer than `out`, if there is one: then it is put there */
static void newest(const wchar_t* folder, const wchar_t* pattern, wchar_t* out, size_t room, const wchar_t* kit) {
    static wchar_t p[TUNE_PATH + 64], q[TUNE_PATH + 64];
    static WIN32_FIND_DATAW f;
    HANDLE h;
    if (!join(p, TUNE_PATH + 64, folder, L"\\", pattern) || (h = FindFirstFileW(p, &f)) == INVALID_HANDLE_VALUE) return;
    do {
        if (!(f.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || f.cFileName[0] < '0' || f.cFileName[0] > '9') continue;
        if (len16(f.cFileName) >= room || (out[0] && !version_less(out, f.cFileName))) continue;
        if (kit ? !has_sdk(kit, f.cFileName) : !(join(q, TUNE_PATH, folder, L"\\", f.cFileName) && has_cl(q))) continue;
        join(out, room, f.cFileName, 0, 0);
    } while (FindNextFileW(h, &f));
    FindClose(h);
}
/* when something was last added to a folder or removed from it, or 0 */
static uint64_t changed(const wchar_t* folder) {
    WIN32_FILE_ATTRIBUTE_DATA a;
    if (!folder[0] || !GetFileAttributesExW(folder, GetFileExInfoStandard, &a)) return 0;
    return (uint64_t)a.ftLastWriteTime.dwHighDateTime << 32 | a.ftLastWriteTime.dwLowDateTime;
}
/* whether the newest version in the folder of `path` is still the one that `path` ends with */
static int still_newest(const wchar_t* path) {
    static wchar_t folder[TUNE_PATH], version[32];
    size_t n = len16(path);
    if (!join(folder, TUNE_PATH, path, 0, 0)) return 0;
    while (n && folder[n - 1] != '\\') n--;
    if (n < 2) return 0;
    folder[n - 1] = 0;
    if (!join(version, 32, path + n, 0, 0)) return 0;
    newest(folder, L"*", version, 32, 0);
    return CompareStringOrdinal(version, -1, path + n, -1, TRUE) == CSTR_EQUAL;
}
static int still_newest_sdk(const wchar_t* kit, const wchar_t* sdk) {
    static wchar_t folder[TUNE_PATH], version[32];
    if (!full_path(kit) || !join(folder, TUNE_PATH, kit, L"\\Include", 0) || !join(version, 32, sdk, 0, 0)) return 0;
    newest(folder, L"10.*", version, 32, kit);
    return CompareStringOrdinal(version, -1, sdk, -1, TRUE) == CSTR_EQUAL;
}
#define RELEASE L"-nologo -utf8 -latest -products * "
#define ANY L"-nologo -utf8 -latest -prerelease -products * "
#define WITH_CL L"-requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 "
#define PATH_ONLY L"-property installationPath"
static void probe_toolchain(tune_profile* p) {
    static wchar_t programs[TUNE_PATH], exe[TUNE_PATH], vs[TUNE_PATH], tools[TUNE_PATH], version[32];
    size_t n;
    /* (the time first: one that is installed meanwhile is found the next time) */
    if (machine_value(L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList", L"ProgramData", 0, programs, TUNE_PATH)
        && join(p->instances, TUNE_PATH, programs, L"\\Microsoft\\VisualStudio\\Packages\\_Instances", 0))
        p->instances_time = changed(p->instances);
    if (machine_value(L"SOFTWARE\\Microsoft\\Windows\\CurrentVersion", L"ProgramFilesDir (x86)", 0, programs, TUNE_PATH)
        && join(exe, TUNE_PATH, programs, L"\\Microsoft Visual Studio\\Installer\\vswhere.exe", 0) && is_file(exe)
        /* a Preview or Insiders one only if there is no other */
        && (vswhere(exe, RELEASE WITH_CL PATH_ONLY, vs, TUNE_PATH) || vswhere(exe, RELEASE PATH_ONLY, vs, TUNE_PATH)
            || vswhere(exe, ANY WITH_CL PATH_ONLY, vs, TUNE_PATH) || vswhere(exe, ANY PATH_ONLY, vs, TUNE_PATH))
        && join(tools, TUNE_PATH, vs, L"\\VC\\Tools\\MSVC", 0)) {
        version[0] = 0;
        newest(tools, L"*", version, 32, 0);
        if (version[0]) join(p->vc, TUNE_PATH, tools, L"\\", version);
    }
    if (machine_value(L"SOFTWARE\\Microsoft\\Windows Kits\\Installed Roots", L"KitsRoot10", RRF_SUBKEY_WOW6432KEY, p->kit, TUNE_PATH)
        || machine_value(L"SOFTWARE\\Microsoft\\Windows Kits\\Installed Roots", L"KitsRoot10", RRF_SUBKEY_WOW6464KEY, p->kit, TUNE_PATH)) {
        n = len16(p->kit);
        if (n > 3 && p->kit[n - 1] == '\\') p->kit[n - 1] = 0;
        if (join(tools, TUNE_PATH, p->kit, L"\\Include", 0)) newest(tools, L"10.*", p->sdk, 32, p->kit);
        if (!p->sdk[0]) memset(p->kit, 0, sizeof p->kit);
    }
}

/* ---- the cache */
static uint64_t sum(const tune_profile* p) {
    const uint8_t* b = (const uint8_t*)p; uint64_t h = 0xcbf29ce484222325ULL; size_t i;
    for (i = 0; i < FIELD_OFFSET(tune_profile, check); i++) h = (h ^ b[i]) * 0x100000001b3ULL;
    return h;
}
static int cache_folder(wchar_t* out) {
    static wchar_t base[TUNE_PATH];
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", base, TUNE_PATH - 64);
    return n && n < TUNE_PATH - 64 && full_path(base) && join(out, TUNE_PATH, base, L"\\rattle-win", 0);
}
/* whether a file's bytes are an answer about this PC as it is now */
static int still_true(tune_profile* p) {
    uint32_t s[4];
    MEMORYSTATUSEX m;
    if (memcmp(p->magic, "RTLTUNE", 8) || p->version != TUNE_VERSION || p->size != sizeof *p || p->check != sum(p)) return 0;
    if (p->vc[TUNE_PATH - 1] || p->kit[TUNE_PATH - 1] || p->sdk[31] || p->instances[TUNE_PATH - 1] || p->vendor[15] || p->brand[51]) return 0;
    signature_of(s);
    m.dwLength = sizeof m;
    return !memcmp(s, p->signature, sizeof s) && p->isa == rt_isa_probe() && p->os_build == os_build()
        && p->logical == GetActiveProcessorCount(ALL_PROCESSOR_GROUPS) && GlobalMemoryStatusEx(&m) && p->ram == m.ullTotalPhys
        && has_cl(p->vc) && has_sdk(p->kit, p->sdk)        /* none, or gone: look again */
        && still_newest(p->vc) && still_newest_sdk(p->kit, p->sdk) && p->instances_time == changed(p->instances);
}
TUNE_API int tune_cached(tune_profile* p) {
    static wchar_t folder[TUNE_PATH], file[TUNE_PATH];
    DWORD got = 0, more = 0;
    char extra;
    HANDLE h;
    int ok;
    if (!cache_folder(folder) || !join(file, TUNE_PATH, folder, L"\\tune-v1.bin", 0)) return 0;
    h = CreateFileW(file, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
    if (h == INVALID_HANDLE_VALUE) return 0;
    ok = ReadFile(h, p, sizeof *p, &got, 0) && got == sizeof *p && ReadFile(h, &extra, 1, &more, 0) && !more;
    CloseHandle(h);
    return ok && still_true(p);
}
/* a new file under a name of its own, then renamed over the old: a reader sees the old or the new */
TUNE_API int tune_store(const tune_profile* p) {
    static wchar_t folder[TUNE_PATH], file[TUNE_PATH], fresh[TUNE_PATH];
    wchar_t tag[40];
    uint64_t x;
    LARGE_INTEGER t;
    DWORD done = 0;
    HANDLE h;
    int i, ok;
    if (!cache_folder(folder) || !join(file, TUNE_PATH, folder, L"\\tune-v1.bin", 0)) return 0;
    CreateDirectoryW(folder, 0);
    QueryPerformanceCounter(&t);
    x = (uint64_t)t.QuadPart << 20 ^ GetCurrentProcessId() ^ (uint64_t)GetCurrentThreadId() << 32;
    for (i = 0; i < 16; i++) tag[i] = L"0123456789abcdef"[x >> 4 * i & 15];
    tag[16] = '.'; tag[17] = 't'; tag[18] = 'm'; tag[19] = 'p'; tag[20] = 0;
    if (!join(fresh, TUNE_PATH, folder, L"\\tune-", tag)) return 0;
    h = CreateFileW(fresh, GENERIC_WRITE, 0, 0, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, 0);
    if (h == INVALID_HANDLE_VALUE) return 0;
    ok = WriteFile(h, p, sizeof *p, &done, 0) && done == sizeof *p;
    CloseHandle(h);
    if (ok) ok = MoveFileExW(fresh, file, MOVEFILE_REPLACE_EXISTING);
    if (!ok) DeleteFileW(fresh);
    return ok;
}
TUNE_API void tune_probe(tune_profile* p) {
    MEMORYSTATUSEX m;
    int i;
    memset(p, 0, sizeof *p);
    memcpy(p->magic, "RTLTUNE", 8);
    p->version = TUNE_VERSION; p->size = sizeof *p;
    p->os_build = os_build();
    probe_cpu(p);
    m.dwLength = sizeof m;
    if (GlobalMemoryStatusEx(&m)) p->ram = m.ullTotalPhys;
    for (i = 0; i < 26; i++) p->storage[i] = probe_drive((wchar_t)('A' + i));
    probe_toolchain(p);
    p->check = sum(p);
}
/* 1 from the cache, 0 asked just now (and kept, if there is a place for it) */
TUNE_API int tune_get(tune_profile* p, int refresh) {
    if (!refresh && tune_cached(p)) return 1;
    tune_probe(p);
    tune_store(p);
    return 0;
}

/* ---- the plan */
TUNE_API void tune_memory_now(tune_memory* m) {
    MEMORYSTATUSEX s;
    DWORD_PTR mine = 0, all = 0;
    s.dwLength = sizeof s;
    memset(m, 0, sizeof *m);
    if (GetProcessAffinityMask(GetCurrentProcess(), &mine, &all)) for (; mine; mine &= mine - 1) m->cpus++;
    if (GlobalMemoryStatusEx(&s)) { m->total = s.ullTotalPhys; m->free = s.ullAvailPhys; m->commit_free = s.ullAvailPageFile; }
}
static uint32_t at_most(uint64_t n, uint32_t most) { return n > most ? most : n ? (uint32_t)n : 1; }
/* A pure function of its arguments, so that any PC can be asked about on any other (tests/test_tune.py).
   per_job is what one compile job may need. 3/16 of the memory, from 1 to 12 GB, is never planned with. */
TUNE_API void tune_plan(const tune_profile* p, const tune_memory* m, uint64_t per_job, uint32_t store, tune_plan_t* out) {
    const uint64_t GB = 1ULL << 30;
    uint64_t have = m->free < m->commit_free ? m->free : m->commit_free;
    /* (the mask is of one group of processors, so on a PC with more it says nothing about all) */
    uint32_t may = p->groups <= 1 && m->cpus && m->cpus < p->logical ? (uint32_t)m->cpus : p->logical;
    uint32_t cpus = may > 4 ? may - 2 : may > 1 ? may - 1 : 1;
    uint32_t cores = !p->physical ? 1 : p->physical < may || !may ? p->physical : may, on_disk = cpus;
    memset(out, 0, sizeof *out);
    out->reserve = m->total / 16 * 3;
    if (out->reserve < GB) out->reserve = GB;
    if (out->reserve > 12 * GB) out->reserve = 12 * GB;
    out->budget = have > out->reserve ? have - out->reserve : 0;
    if (!per_job) per_job = GB * 3 / 2;
    if (store == STORE_HDD && on_disk > cores) on_disk = cores;    /* more would wait for its head */
    out->compile_jobs = at_most(out->budget / per_job, on_disk);
    out->lower_jobs = at_most(out->budget / GB, on_disk);
    /* the prover keeps a thread's memory busy: one for each core, not for each half of one */
    out->prove_threads = at_most(out->budget / GB, cores < cpus ? cores : cpus);
    if (out->prove_threads > 12) out->prove_threads = 12;
    out->prove_jobs = at_most(out->budget / (4 * GB), (cpus + 3) / 4);
}

/* ---- the program */
#ifndef TUNE_DLL
static void put(const char* s) {
    DWORD n = 0, done;
    while (s[n]) n++;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), s, n, &done, 0);
}
static void put_n(uint64_t x) { char b[24]; int i = 23; b[i] = 0; do b[--i] = (char)('0' + x % 10); while (x /= 10); put(b + i); }
static void put_w(const wchar_t* w) {              /* as a JSON string */
    static char b[4 * TUNE_PATH]; char c[2]; int i, n = WideCharToMultiByte(CP_UTF8, 0, w, -1, b, sizeof b, 0, 0);
    c[1] = 0;
    put("\"");
    for (i = 0; i + 1 < n; i++) { if (b[i] == '\\' || b[i] == '"') put("\\"); c[0] = b[i]; put(c); }
    put("\"");
}
static void field(const char* name, uint64_t x) { put("  \""); put(name); put("\": "); put_n(x); put(",\n"); }
static int same(const wchar_t* a, const char* b) { while (*a && *a == (wchar_t)*b) a++, b++; return !*a && !*b; }
static const char* const ISA_NAMES[] = {"sse4.2", "popcnt", "avx", "fma3", "avx2", "bmi1", "bmi2", "lzcnt", "movbe", "avx512"};
static const char* const STORES[] = {"unknown", "nvme", "ssd", "hdd"};

int tune_main(int argc, wchar_t** argv) {
    static tune_profile p;
    tune_memory m; tune_plan_t plan;
    LARGE_INTEGER t0, t1, f;
    int i, first, mode = 0, cached = 0;
    for (i = 1; i < argc; i++) {
        if (same(argv[i], "--refresh")) mode = 1;
        else if (same(argv[i], "--live")) mode = 2;
        else if (!same(argv[i], "--json")) { put("usage: rattle-tune [--refresh | --live] [--json]\n"); return same(argv[i], "--help") ? 0 : 2; }
    }
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&t0);
    if (mode == 2) tune_probe(&p); else cached = tune_get(&p, mode);
    QueryPerformanceCounter(&t1);
    tune_memory_now(&m);
    tune_plan(&p, &m, 0, STORE_UNKNOWN, &plan);
    put("{\n  \"cached\": "); put(cached ? "true,\n" : "false,\n");
    field("microseconds", (uint64_t)(t1.QuadPart - t0.QuadPart) * 1000000 / (uint64_t)f.QuadPart);
    put("  \"cpu\": \""); put(p.brand); put("\",\n  \"vendor\": \""); put(p.vendor); put("\",\n  \"isa\": [");
    for (i = first = 0; i < 10; i++) if (p.isa >> i & 1) { put(first++ ? ", \"" : "\""); put(ISA_NAMES[i]); put("\""); }
    put("],\n");
    field("physical_cores", p.physical); field("logical_processors", p.logical);
    field("performance_cores", p.p_cores); field("efficiency_cores", p.e_cores);
    field("processor_groups", p.groups); field("packages", p.packages);
    field("l1d_kb", p.l1d_kb); field("l2_kb", p.l2_kb); field("l3_kb", p.l3_kb);
    field("l2_total_kb", p.l2_total_kb); field("l3_total_kb", p.l3_total_kb); field("cache_line", p.line);
    field("ram_bytes", p.ram); field("free_bytes", m.free); field("commit_free_bytes", m.commit_free); field("windows_build", p.os_build);
    put("  \"storage\": {");
    for (i = first = 0; i < 26; i++) if (p.storage[i]) {
        char d[] = "\"X:\": \""; d[1] = (char)('A' + i);
        put(first++ ? ", " : ""); put(d); put(STORES[p.storage[i] & 3]); put("\"");
    }
    put("},\n  \"msvc\": "); put_w(p.vc); put(",\n  \"windows_kit\": "); put_w(p.kit); put(",\n  \"windows_sdk\": "); put_w(p.sdk); put(",\n");
    field("compile_jobs", plan.compile_jobs); field("lower_jobs", plan.lower_jobs);
    field("prove_jobs", plan.prove_jobs); field("prove_threads", plan.prove_threads);
    field("reserve_bytes", plan.reserve);
    put("  \"budget_bytes\": "); put_n(plan.budget); put("\n}\n");
    return 0;
}
#endif

#ifdef TUNE_DLL
BOOL WINAPI DllMain(HINSTANCE h, DWORD why, LPVOID more) { (void)h; (void)why; (void)more; return TRUE; }
#endif
#ifdef TUNE_EXE
void tune_start(void) {
    /* the options are single words without quotes: split at spaces, after the program's own name */
    static wchar_t* argv[16];
    static wchar_t line[32768];
    wchar_t* s = line; int argc = 1, quoted = 0;
    join(line, 32768, GetCommandLineW(), 0, 0);
    argv[0] = line;
    for (; *s && (quoted || (*s != ' ' && *s != '\t')); s++) if (*s == '"') quoted = !quoted;
    for (;;) {
        while (*s == ' ' || *s == '\t') *s++ = 0;
        if (!*s || argc == 16) break;
        argv[argc++] = s;
        while (*s && *s != ' ' && *s != '\t') s++;
    }
    ExitProcess((UINT)tune_main(argc, argv));
}
#endif
