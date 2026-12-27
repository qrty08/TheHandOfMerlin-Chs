/*
 * The Hand of Merlin - CJK Printable-Char Hotfix Proxy (msimg32.dll)
 *
 * Why this exists:
 *   Serious Engine 4's CFormattedText::Layout calls IsPrintableWChar(wchar_t),
 *   which hardcodes printable codepoints > 0x050F to U+2000..U+206F only
 *   (returning 0 for all CJK characters and stalling the layout cursor).
 *
 * What this does:
 *   1. Transparently forwards all 5 MSIMG32.dll exports to System32\msimg32.dll.
 *   2. Inside Merlin.exe / Merlin_Unrestricted.exe only, locates the unique
 *      29-byte IsPrintableWChar tail in .text and NOPs the 3-byte `cmovae eax, edx`
 *      (0F 43 C2 -> 90 90 90) in memory, without modifying any game EXE on disk.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wingdi.h>

typedef BOOL (WINAPI *PFN_AlphaBlend)(HDC,int,int,int,int,HDC,int,int,int,int,BLENDFUNCTION);
typedef BOOL (WINAPI *PFN_GradientFill)(HDC,PTRIVERTEX,ULONG,PVOID,ULONG,ULONG);
typedef BOOL (WINAPI *PFN_TransparentBlt)(HDC,int,int,int,int,HDC,int,int,int,int,UINT);
typedef BOOL (WINAPI *PFN_DllInitialize)(HINSTANCE,DWORD,LPVOID);
typedef void (WINAPI *PFN_vSetDdrawflag)(void);

static HMODULE g_hReal = NULL;
static PFN_AlphaBlend g_AlphaBlend = NULL;
static PFN_GradientFill g_GradientFill = NULL;
static PFN_TransparentBlt g_TransparentBlt = NULL;
static PFN_DllInitialize g_DllInitialize = NULL;
static PFN_vSetDdrawflag g_vSetDdrawflag = NULL;

static void EnsureRealLoaded(void) {
    if (g_hReal) return;
    WCHAR sysDir[MAX_PATH];
    UINT n = GetSystemDirectoryW(sysDir, MAX_PATH - 16);
    if (n == 0 || n >= MAX_PATH - 16) return;
    const WCHAR suffix[] = L"\\msimg32.dll";
    for (UINT i = 0; i < (sizeof(suffix) / sizeof(WCHAR)); ++i) {
        sysDir[n + i] = suffix[i];
    }
    g_hReal = LoadLibraryW(sysDir);
    if (g_hReal) {
        g_AlphaBlend     = (PFN_AlphaBlend)GetProcAddress(g_hReal, "AlphaBlend");
        g_GradientFill   = (PFN_GradientFill)GetProcAddress(g_hReal, "GradientFill");
        g_TransparentBlt = (PFN_TransparentBlt)GetProcAddress(g_hReal, "TransparentBlt");
        g_DllInitialize  = (PFN_DllInitialize)GetProcAddress(g_hReal, "DllInitialize");
        g_vSetDdrawflag  = (PFN_vSetDdrawflag)GetProcAddress(g_hReal, "vSetDdrawflag");
    }
}

BOOL WINAPI Proxy_AlphaBlend(HDC hdcDest, int xoriginDest, int yoriginDest, int wDest, int hDest,
                             HDC hdcSrc, int xoriginSrc, int yoriginSrc, int wSrc, int hSrc, BLENDFUNCTION ftn) {
    EnsureRealLoaded();
    return g_AlphaBlend ? g_AlphaBlend(hdcDest, xoriginDest, yoriginDest, wDest, hDest,
                                       hdcSrc, xoriginSrc, yoriginSrc, wSrc, hSrc, ftn) : FALSE;
}

BOOL WINAPI Proxy_GradientFill(HDC hdc, PTRIVERTEX pVertex, ULONG nVertex, PVOID pMesh, ULONG nMesh, ULONG ulMode) {
    EnsureRealLoaded();
    return g_GradientFill ? g_GradientFill(hdc, pVertex, nVertex, pMesh, nMesh, ulMode) : FALSE;
}

BOOL WINAPI Proxy_TransparentBlt(HDC hdcDest, int xoriginDest, int yoriginDest, int wDest, int hDest,
                                 HDC hdcSrc, int xoriginSrc, int yoriginSrc, int wSrc, int hSrc, UINT crTransparent) {
    EnsureRealLoaded();
    return g_TransparentBlt ? g_TransparentBlt(hdcDest, xoriginDest, yoriginDest, wDest, hDest,
                                               hdcSrc, xoriginSrc, yoriginSrc, wSrc, hSrc, crTransparent) : FALSE;
}

BOOL WINAPI Proxy_DllInitialize(HINSTANCE hinst, DWORD reason, LPVOID reserved) {
    EnsureRealLoaded();
    return g_DllInitialize ? g_DllInitialize(hinst, reason, reserved) : TRUE;
}

void WINAPI Proxy_vSetDdrawflag(void) {
    EnsureRealLoaded();
    if (g_vSetDdrawflag) g_vSetDdrawflag();
}

static int EndsWithI(const WCHAR *str, const WCHAR *suffix) {
    int slen = 0, suflen = 0;
    while (str[slen]) slen++;
    while (suffix[suflen]) suflen++;
    if (slen < suflen) return 0;
    const WCHAR *p = str + (slen - suflen);
    for (int i = 0; i < suflen; ++i) {
        WCHAR a = p[i], b = suffix[i];
        if (a >= L'A' && a <= L'Z') a += 32;
        if (b >= L'A' && b <= L'Z') b += 32;
        if (a != b) return 0;
    }
    return 1;
}

static void PatchIsPrintableWChar(void) {
    WCHAR exePath[MAX_PATH];
    if (!GetModuleFileNameW(NULL, exePath, MAX_PATH)) return;
    if (!EndsWithI(exePath, L"\\Merlin.exe") && !EndsWithI(exePath, L"\\Merlin_Unrestricted.exe")) {
        return;
    }

    BYTE *base = (BYTE *)GetModuleHandleW(NULL);
    if (!base) return;
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)base;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return;

    /* Unique 29-byte tail of IsPrintableWChar(wchar_t):
     *   0f b6 04 08             movzx eax, byte ptr [rax+rcx]
     *   83 e0 80                and eax, 0x80
     *   c3                      ret
     *   81 c1 00 e0 ff ff       add ecx, -0x2000
     *   (31|33) d2              xor edx, edx
     *   66 83 f9 70             cmp cx, 0x70
     *   b8 c1 00 00 00          mov eax, 0xc1
     *   0f 43 c2                cmovae eax, edx    <-- PATCH TO 90 90 90
     *   c3                      ret
     */
    static const BYTE patA[14] = { 0x0f, 0xb6, 0x04, 0x08, 0x83, 0xe0, 0x80, 0xc3, 0x81, 0xc1, 0x00, 0xe0, 0xff, 0xff };
    static const BYTE patB[14] = { 0xd2, 0x66, 0x83, 0xf9, 0x70, 0xb8, 0xc1, 0x00, 0x00, 0x00, 0x0f, 0x43, 0xc2, 0xc3 };

    IMAGE_SECTION_HEADER *sec = IMAGE_FIRST_SECTION(nt);
    for (WORD s = 0; s < nt->FileHeader.NumberOfSections; ++s) {
        if (!(sec[s].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        BYTE *start = base + sec[s].VirtualAddress;
        DWORD size = sec[s].Misc.VirtualSize;
        if (size < 29) continue;
        for (DWORD i = 0; i <= size - 29; ++i) {
            if (start[i] != 0x0f || start[i + 6] != 0x80) continue;
            int ok = 1;
            for (int k = 0; k < 14; ++k) {
                if (start[i + k] != patA[k]) { ok = 0; break; }
            }
            if (!ok) continue;
            BYTE b14 = start[i + 14];
            if (b14 != 0x31 && b14 != 0x33) continue;
            for (int k = 0; k < 14; ++k) {
                if (start[i + 15 + k] != patB[k]) { ok = 0; break; }
            }
            if (!ok) continue;

            BYTE *target = start + i + 25; /* 0f 43 c2 */
            DWORD oldProt = 0;
            if (VirtualProtect(target, 3, PAGE_EXECUTE_READWRITE, &oldProt)) {
                target[0] = 0x90;
                target[1] = 0x90;
                target[2] = 0x90;
                VirtualProtect(target, 3, oldProt, &oldProt);
                FlushInstructionCache(GetCurrentProcess(), target, 3);
            }
            return;
        }
    }
}

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved) {
    (void)lpvReserved;
    if (fdwReason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinstDLL);
        PatchIsPrintableWChar();
    } else if (fdwReason == DLL_PROCESS_DETACH) {
        if (g_hReal) {
            FreeLibrary(g_hReal);
            g_hReal = NULL;
        }
    }
    return TRUE;
}
