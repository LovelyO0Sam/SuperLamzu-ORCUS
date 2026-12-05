"""Native report-timer split compare and FLL ownership for DM198 54H20."""
from functools import partial

from superlamzu import advanced as A, native_clock as N, native_plock as P


PERIOD, CONTROLLER, CLOCK_BASE = 44, 88, 68
BYTES = CLOCK_BASE + N.OFFSET + N.BYTES
TRANSPORT = 0x2300E70C
TIMER_START, TIMER_STOP, TIMER_RATE, HFXO_OFF = 0x0E06DD7C, 0x0E06DE10, 0x0E06DE64, 0x0E06E65C
START_CALLS = {0x0E06D3B0: '00f0e4fc', 0x0E06E872: 'fff783fa'}
STOP_CALL, OFF_CALL = 0x0E06D56C, 0x0E06D5F0
RATE_CALLS = {0x0E070522: 'fdf79ffc', 0x0E0705B8: 'fdf754fc',
              0x0E070608: 'fdf72cfc', 0x0E07066C: 'fdf7fafb'}


def install(builder, target, legacy_release):
    call = partial(A.call, target=target)
    addr = A.addr
    state, timer = target.ADV_RAM, target.REPORT_TIMER
    clock = state + CLOCK_BASE
    target.PLOCK_CONTROL_ADDRESS = state + CONTROLLER
    target.NATIVE_CLOCK_DEVICE = 0x0E088AD8
    target.NATIVE_CLOCK_REQUEST = 0x0E084544
    target.NATIVE_CLOCK_RELEASE = 0x0E08452E
    target.NATIVE_CLOCK_MANAGER = 0x0E0844DE
    target.NATIVE_CLOCK_CANCEL = 0x0E080C08
    target.NATIVE_CLOCK_PREIMAGES = {address: bytes.fromhex(data) for address, data in (
        (target.NATIVE_CLOCK_DEVICE, 'a1a3080e849a080ed091080e988e002340d80023a191070e'),
        (target.NATIVE_CLOCK_REQUEST, '10b51446fff7c9ff20b12146'),
        (target.NATIVE_CLOCK_RELEASE, '08b5fff7d5ff18b1bde80840'),
        (target.NATIVE_CLOCK_MANAGER, '10b5044611b900691c3010bd'),
        (target.NATIVE_CLOCK_CANCEL, '38b5a8b1a1b1eff311856022'),
        (0x0E089A84, '0024f4008d45080e7745080e000000000048e8011e000000'),
        (0x0E0891D0, '6b44080e6b44080e000000007144080e0000000000000000000000004545080e2f45080e0745080e'),
        (0x0E06DDC4, 'c3f808154ff48031c3f80002c3f80413c3f810254ff47a72c3f84025'),
        (TIMER_RATE, '88b10122084b7d28da60'), (TIMER_STOP, '10b50024104b4ff4d1701c70'),
        (HFXO_OFF, '0021012270b5134d134bae68'),
    )}
    for site, data in (*START_CALLS.items(), (STOP_CALL, '00f050fc'), (OFF_CALL, '01f034f8'), *RATE_CALLS.items()):
        if builder.image.get(site, 4) != bytes.fromhex(data):
            raise ValueError(f'ORCUS report timer preimage changed at {site:#x}')
    fll = N.install(builder, target=target)
    control = P.install_control(builder, target=target, telemetry=False)

    # IRQ callers may consume an asynchronously signaled request, but only
    # thread callers request/cancel/release a native FLL reference.
    select = builder.code('orcus_plock_select', [
        'push {r4,r5,r6,lr}', 'mov r5,r0',
        '.hword 0xf3ef,0x8410', 'cpsid i', *addr('r3', state),
        f'ldrh r0,[r3,#{PERIOD}]', *addr('r2', target.NATIVE_CLOCK_READY), 'ldrb r2,[r2]',
        'movs r1,#0', 'cmp r0,#0', 'beq done', 'cmp r5,#0', 'beq apply',
        *addr('r5', TRANSPORT), 'ldrb r5,[r5]', 'cmp r5,#1', 'bne apply',
        *addr('r5', target.TICKS_PER_MS), 'ldrb r5,[r5]', 'mul r5,r5,r0',
        'cmp.w r5,#1000', 'bne apply',
        *addr('r5', clock + N.OFFSET), f'ldrb r3,[r5,#{N.FLAGS}]',
        f'and r3,r3,#{N.INITIALIZED | N.WANTED | N.BUSY | N.STALE}',
        f'cmp r3,#{N.INITIALIZED | N.WANTED}', 'bne apply',
        f'ldrb r3,[r5,#{N.PHASE}]', f'cmp r3,#{N.HELD}', 'beq eligible',
        f'cmp r3,#{N.PENDING}', 'bne apply', 'ldr r3,[r5,#8]', 'cmp r3,#0', 'bne apply',
        'dmb sy', 'ldr r3,[r5,#12]', 'cmp r3,#0', 'bmi apply',
        'eligible:', 'movs r1,#1', *addr('r3', state), 'ldrh r5,[r3,#4]', 'cmp r5,#0',
        'it eq', 'moveq r5,#80', 'lsrs r3,r0,#1', 'subs r3,#8', 'cmp r5,r3', 'bhi apply',
        *addr('r3', target.PLOCK_CONTROL_ADDRESS), f'ldrb r3,[r3,#{P.FLAGS}]',
        f'tst r3,#{P.SPLIT}', 'bne apply', 'mov r6,r0', 'mov r5,r2', *call(legacy_release),
        'mov r0,r6', 'mov r2,r5', 'movs r1,#1', 'apply:', *call(control['apply']),
        'done:', '.hword 0xf384,0x8810', 'pop {r4,r5,r6,pc}',
    ])
    disable = builder.code('orcus_plock_disable', [
        'push {r4,lr}', 'movs r0,#0', *call(select), *addr('r0', clock),
        'movs r1,#0', *call(fll['intent']), *addr('r0', clock), *call(fll['reconcile']),
        'pop {r4,pc}',
    ])
    configure = builder.code('orcus_plock_configure', [
        'push {r4,r5,lr}', 'sub sp,#4', *addr('r4', state), '.hword 0xf3ef,0x8510', 'cpsid i',
        *addr('r0', target.PLOCK_CONTROL_ADDRESS), f'ldrb r0,[r0,#{P.FLAGS}]',
        f'tst r0,#{P.SPLIT}', 'bne requested', *call(legacy_release),
        'requested:', '.hword 0xf385,0x8810', 'ldrb r0,[r4,#2]', 'cmp r0,#0', 'beq off',
        *addr('r0', target.NATIVE_CLOCK_READY), 'ldrb r0,[r0]', 'cmp r0,#0', 'beq off',
        *addr('r0', clock), *call(fll['bootstrap']), *addr('r0', clock),
        'movs r1,#2', *call(fll['intent']), 'mov r2,r0', *addr('r0', clock),
        'movs r1,#1', *call(fll['intent']), *addr('r0', clock), *call(fll['reconcile']),
        'movs r0,#1', *call(select), 'b out', 'off:', *call(disable),
        'out:', 'add sp,#4', 'pop {r4,r5,pc}',
    ])
    start = builder.code('orcus_plock_timer_start', [
        'push {r4,r5,r6,lr}', *addr('r4', state), '.hword 0xf3ef,0x8510', 'cpsid i',
        'movs r0,#0', f'strh r0,[r4,#{PERIOD}]',
        'strb r0,[r4,#12]', 'strh r0,[r4,#6]',
        *addr('r2', target.PLOCK_CONTROL_ADDRESS), 'str r0,[r2]', 'str r0,[r2,#4]',
        '.hword 0xf385,0x8810', *call(TIMER_START), 'mov r6,r0',
        'movw r0,#1000', f'strh r0,[r4,#{PERIOD}]',
        'ldrb r0,[r4,#2]', 'cmp r0,#0', 'beq done', *call(configure),
        'done:', 'mov r0,r6', 'pop {r4,r5,r6,pc}',
    ])
    stop = builder.code('orcus_plock_timer_stop', [
        'push {r4,lr}', *addr('r4', state), '.hword 0xf3ef,0x8110', 'cpsid i',
        'movs r0,#0', f'strh r0,[r4,#{PERIOD}]', 'strb r0,[r4,#12]', 'strh r0,[r4,#6]',
        *addr('r2', target.PLOCK_CONTROL_ADDRESS), 'str r0,[r2]', 'str r0,[r2,#4]',
        '.hword 0xf381,0x8810', *call(TIMER_STOP), 'mov r4,r0', *call(disable),
        'mov r0,r4', 'pop {r4,pc}',
    ])
    off = builder.code('orcus_plock_clock_off', [
        'push {r4,lr}', *call(disable), 'pop {r4,lr}', *A.tail(HFXO_OFF, target=target),
    ])
    rate = builder.code('orcus_plock_timer_rate', [
        'cmp r0,#0', 'bne set', 'bx lr', 'set:', 'push {r4-r8,lr}',
        'mov r4,r0', '.hword 0xf3ef,0x8810', 'cpsid i', *addr('r5', state),
        *addr('r6', timer), *addr('r7', target.NATIVE_CLOCK_READY), 'ldrb r7,[r7]',
        'cmp r7,#0', 'beq native', 'movs r0,#1', 'str r0,[r6,#4]', 'str.w r0,[r6,#0x200]',
        'movs r0,#0', 'str.w r0,[r6,#0x144]', 'str.w r0,[r6,#0x544]',
        'native:', 'mov r0,r4', *call(TIMER_RATE), 'cmp r4,#125', 'it eq', 'moveq r4,#115',
        f'strh r4,[r5,#{PERIOD}]', 'movs r1,#0', 'strh r1,[r5,#6]', 'strb r1,[r5,#12]',
        *addr('r2', target.PLOCK_CONTROL_ADDRESS), 'str r1,[r2]', 'str r1,[r2,#4]',
        'cmp r7,#0', 'beq done', 'movs r0,#1', *call(select),
        'ldr.w r0,[r6,#0x200]', 'cmp r0,#1', 'bne done', 'str r0,[r6]',
        'done:', '.hword 0xf388,0x8810', 'pop {r4-r8,pc}',
    ])
    for site in START_CALLS:
        builder.bl(site, start, 'publish native PLOCK clock after report timer starts')
    builder.bl(STOP_CALL, stop, 'clear PLOCK timer ownership and release the native clock')
    builder.bl(OFF_CALL, off, 'return the PLOCK FLL reference before native HFXO off')
    for site in RATE_CALLS:
        builder.bl(site, rate, 'select a native PLOCK timer layout for the requested rate')
    return dict(control, configure=configure, select=select, start=start, stop=stop, rate=rate, fll=fll)
