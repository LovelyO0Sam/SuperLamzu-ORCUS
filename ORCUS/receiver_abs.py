"""Decode DM198 wireless ABS in the native input FIFO and USB motion ring."""
from types import SimpleNamespace

from superlamzu import receiver_abs as reference
from superlamzu.common import assemble

from . import receiver as R

QUEUE = 0x23007AFC
BASELINE = QUEUE + 12 + 25 * 25
X, Y = BASELINE + 1, BASELINE + 641
RAW, PREFIX, OBJECT, END = 0x23003714, 0x23003774, 0x230037FC, 0x23003870
FRAME, REPORT, PUBLISH = 0x23001F04, 0x230017A0, 0x23003930
RING_PUSH, USB_REPORT = 0x23001CE2, 0x230018BC
CLEAR_BSS, QUEUE_INIT = 0x0E0BB150, 0x0E0B494C
JUMP_LIMIT = 0x4000


def _check(builder, address, expected):
    if builder.image.get(R.flash_source(address), len(expected)) != expected:
        raise ValueError(f'ORCUS receiver ABS preimage changed at {address:#x}')


def install(builder):
    # DM198's three adapters have the same code as THORN apart from their
    # local memcpy calls and queue base. Check every reclaimed byte.
    original = bytearray(reference.R.QUEUE_ORIGINAL)
    for offset, replacement in (
            (0x2C, '00f03ef9'), (0x5C, 'fc7a0023'), (0xB0, '00f0fcf8'),
            (0xE4, 'fc7a0023'), (0x128, '00f0c0f8'), (0x158, 'fc7a0023')):
        original[offset:offset + 4] = bytes.fromhex(replacement)
    _check(builder, RAW, original)
    _check(builder, CLEAR_BSS, bytes.fromhex('08b50548054a0021121a06f08ffebde8084007f049bb00bf605a0023808e0023'))
    _check(builder, QUEUE_INIT, bytes.fromhex('4ff420734ff480715843054b195041f61911c2180c30184491809060704700bffc7a0023'))
    for address, original_hex in (
        (0x23001F90, 'fff706fc'), (0x23001FB6, 'fff7f3fb'), (0x230017E0, '02f0a6f8'),
        (0x230019FE, '00f070f9'), (0x23001A88, 'fff718ff'),
    ):
        _check(builder, address, bytes.fromhex(original_hex))

    prefix_source = [
        'cbz r1,fail', 'cbz r2,fail', 'push {r4,lr}',
        '.hword 0xf3ef,0x8411', 'movs r3,#0x60', '.hword 0xf383,0x8812',
        'isb', 'mov r3,r2', 'bl #CORE', '.hword 0xf384,0x8811',
        'isb', 'pop {r4,pc}', 'fail:', 'movs r0,#0', 'bx lr',
    ]
    prefix_size = len(assemble([line.replace('CORE', hex(PREFIX)) for line in prefix_source], PREFIX))
    core = (PREFIX + prefix_size + 3) & ~3
    prefix = [line.replace('CORE', hex(core)) for line in prefix_source]
    raw = ['mov.w r3,#-1', f'b.w #{core:#x}']
    obj = [
        'cbz r1,fail', 'ldrb ip,[r1]', 'mov r1,r2', 'mov r2,r3', 'mov r3,ip',
        f'b.w #{core:#x}', 'fail:', 'movs r0,#0', 'bx lr',
    ]
    queue_target = SimpleNamespace(QUEUE_STRIDE=640, QUEUE_BASE=QUEUE, QUEUE_HEADER=12,
                                  QUEUE_RECORD=25, QUEUE_MEMCPY=0x230039C0, runtime=lambda a: a)
    # Each helper is bounded by the next native entry. None of the veneer,
    # USB, or link-table bytes outside these allocations are reclaimed.
    spans = {}

    def emit(address, limit, name, lines):
        data = assemble(lines, address)
        if address + len(data) > limit:
            raise ValueError(f'ORCUS receiver {name} needs {len(data)} bytes; allocation has {limit - address}')
        builder.edit(address, data, name)
        builder.symbols[name] = address
        spans[name] = (address + len(data) + 1) & ~1
        return address

    emit(RAW, PREFIX, 'rx_queue_raw', raw)
    emit(PREFIX, core, 'rx_queue_prefix', prefix)
    emit(core, OBJECT, 'rx_queue_core', reference._queue_core(target=queue_target))
    emit(OBJECT, END, 'rx_queue_object', obj)
    producer = emit(spans['rx_queue_raw'], PREFIX, 'rx_abs_tag', [
        # Return addresses 0x...1F95 and 0x...1FBB distinguish the records.
        'push {r8,lr}', 'ldrb.w r8,[sp,#0x19]', 'tst lr,#0x20', 'ite eq',
        'andeq r8,r8,#0x18', 'andne r8,r8,#8',
        f'bl #{REPORT:#x}', 'pop {r8,pc}',
    ])
    publish = emit(spans['rx_queue_core'], OBJECT, 'rx_abs_publish', [
        'strb.w r8,[r1,#14]', f'b.w #{PUBLISH:#x}',
    ])
    # Both the USBHS motion ring and its alternate USB report queue must
    # difference against the same last accepted coordinates. The first ABS
    # record establishes a baseline. Relative records clear it.
    difference = emit(spans['rx_abs_tag'], PREFIX, 'rx_abs_difference', [
        'ldrh r0,[r4,#2]', 'ldrh r1,[r4,#4]', 'ldrb r2,[r5]', 'cbz r2,zero',
        'ldrh r2,[r5,#1]', 'ldrh.w r3,[r5,#641]',
        'subs r0,r0,r2', 'subs r1,r1,r3',
        f'movw r3,#{JUMP_LIMIT - 1}', 'add r2,r0,r3', 'uxth r2,r2',
        'cmp.w r2,r3,lsl #1', 'bhi zero', 'add r2,r1,r3', 'uxth r2,r2',
        'cmp.w r2,r3,lsl #1', 'bls store',
        'zero:', 'movs r0,#0', 'movs r1,#0',
        'store:', 'strh r0,[r4,#2]', 'strh r1,[r4,#4]', 'bx lr',
    ])
    ring = spans['rx_queue_object']
    consumer = ring + 4
    emit(ring, END, 'rx_abs_deliver', [
        'mov r1,r0', 'movs r0,#0',
        'push {r4,r5,r6,r7,r8,lr}', 'mov r4,r1', 'mov r8,r0',
        f'ldr r5,={BASELINE:#x}', 'ldrb r7,[r4,#8]',
        'ldrh r6,[r4,#2]', 'ldrh r1,[r4,#4]', 'orr r6,r6,r1,lsl #16',
        'cbz r7,report', 'cmp r7,#24', 'bne delta', 'movs r0,#0', 'str.w r0,[r4,#2]',
        'b report', 'delta:', f'bl #{difference:#x}',
        'report:', 'cmp r8,#2', 'beq usb', 'mov r0,r4', f'bl #{RING_PUSH:#x}',
        'b commit', 'usb:', 'movs r0,#2', 'mov r1,r4', 'movs r2,#8',
        f'bl #{USB_REPORT:#x}', 'cbz r0,out',
        'commit:', 'strb r7,[r5]', 'cbz r7,out', 'strh r6,[r5,#1]',
        'lsrs r6,#16', 'strh.w r6,[r5,#641]',
        'out:', 'pop {r4,r5,r6,r7,r8,pc}', '.ltorg',
    ])
    for address, destination in (
        (0x23001F90, producer), (0x23001FB6, producer), (0x230017E0, publish),
        (0x230019FE, ring), (0x23001A88, consumer),
    ):
        builder.bl(address, destination, 'receiver cumulative motion FIFO and USB delivery')
