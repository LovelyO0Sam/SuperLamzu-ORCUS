"""Cumulative coordinates in both native DM198 wireless motion records."""
from functools import partial

from superlamzu import advanced as A

from . import mouse as M

POP = 0x23004CC8
FRAME = 0x230043A8


def install(builder, target):
    call = partial(A.call, target=target)
    # The same radio routine drains the primary and optional secondary
    # four-byte samples. This leaves capture/USB handling and queue indexes
    # in the original code and measures what the radio actually consumes.
    account = builder.code('orcus_abs_account', [
        'push {r4,r5,r6,lr}', 'mov r4,r1', 'mov r5,r3', *call(POP),
        *A.addr('r1', M.TOTAL), 'ldr r2,[r1]', 'cmp r0,#1', 'bne snapshot',
        'ldrh r3,[r4]', 'ldrh r6,[r4,#2]', 'add r3,r3,r2',
        'add r2,r2,r6,lsl #16', 'bfi r2,r3,#0,#16', 'str r2,[r1]',
        'snapshot:', 'str r2,[r1,r5]', 'pop {r4,r5,r6,pc}',
    ])
    # A literal veneer reaches Flash from copied code. Each wrapper replays
    # the complete instructions displaced alongside the original pop call.
    for site, original, offset, args, after in (
            (0x23004304, '029300f0dffcdff82c81', M.FIRST - M.TOTAL,
             ['movs r3,#0', 'str r3,[sp,#8]'], A.addr('r8', 0x23007BF0)),
            (0x2300431C, '02a900f0d3fc431cdbb2', M.SECOND - M.TOTAL,
             ['add r1,sp,#8'], ['adds r3,r0,#1', 'uxtb r3,r3'])):
        patch = builder.code(f'orcus_abs_pop_{offset}', [
            *args, f'movs r3,#{offset}', *call(account), *after, *A.tail(site + 10, target=target),
        ])
        M._veneer(builder, site, patch, original, 'track consumed motion in the radio queue')

    # The 4-byte motion words at sp+4 and sp+8 feed the frame payload.
    # At this common join both are packed into the native transmit buffer
    # from sp+13 and sp+17. Leave button/wheel fields in the stock layout.
    frame = builder.code('orcus_abs_frame', [
        *A.addr('r2', M.STATE), f'ldrb r1,[r2,#{M.ABS}]', f'ldrb r0,[r2,#{M.FRAME_MODE}]',
        f'strb r1,[r2,#{M.FRAME_MODE}]', 'cmp r1,#0', 'beq relative',
        'cmp r0,#0', 'ite eq', 'moveq r1,#26', 'movne r1,#10',
        'ldr r0,[r2,#36]', 'str.w r0,[sp,#13]', 'cmp r3,#2', 'bne marked',
        'ldr r0,[r2,#40]', 'str.w r0,[sp,#17]',
        'marked:', 'b header', 'relative:', 'movs r1,#2',
        'header:', 'movs r2,#2', 'cmp r3,r2', 'strb r2,[r4]', 'strb r1,[r4,#2]',
        *A.tail(FRAME + 8, target=target),
    ])
    M._veneer(builder, FRAME, frame, '022293422270a270', 'mark and encode single or dual ABS motion frames')

