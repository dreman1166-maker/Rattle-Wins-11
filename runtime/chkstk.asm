; chkstk.asm - minimal x64 stack probe for no-CRT builds.
; On entry rax = bytes to allocate. Touches each page below rsp, preserves all registers.
PUBLIC __chkstk
.code
__chkstk PROC
    push    rcx
    push    rax
    cmp     rax, 1000h
    lea     rcx, [rsp+18h]
    jb      last
pages:
    sub     rcx, 1000h
    test    dword ptr [rcx], eax
    sub     rax, 1000h
    cmp     rax, 1000h
    ja      pages
last:
    sub     rcx, rax
    test    dword ptr [rcx], eax
    pop     rax
    pop     rcx
    ret
__chkstk ENDP
END
