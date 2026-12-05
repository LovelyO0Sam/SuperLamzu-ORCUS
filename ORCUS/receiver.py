"""Crystal 8K 0.0.1.9 CPURAD USB SOF adaptation."""
import itertools
import struct

from unicorn import UC_HOOK_MEM_WRITE

from superlamzu.common import assemble
from superlamzu.emulation import Arm, MemoryLayout
from superlamzu.receiver import sof_capture_lines
from superlamzu.verify import patched_image

TIMER = 0x5F9A3000
ENABLE, STATE = 0x23004568, 0x23004790
CALLBACK, CALLBACK_END = 0x0E0C5718, 0x0E0C57E8
CALLBACK_RAM, VENEER = 0x230033FC, 0x0E0C2970
IRQ, IRQ_PATCH = 0x0E0B7CD0, 0x0E0B7CF2
LAYOUT = MemoryLayout(
    ram_regions=((0x23000000, 0x40000),), stack=0x23030000, stop=0x2303F000,
    copies=((0x0E0C3ABC, 0x230017A0, 0x2240), (0x0E0C5CFC, 0x230039E0, 0x2080)),
)


def flash_source(address):
    for source, destination, size in LAYOUT.copies:
        if destination <= address < destination + size:
            return source + address - destination
    return address


PREIMAGES = {
    0x0E0BC568: (
        '0848094a08b5121a084905f085fc0848084a0949121a05f07ffcbde8084000f06bba'
        '00bfe0390023605a0023fc5c0c0ea0170023e0390023bc3a0c0e'),
    0x0E0B1B50: (
        '03220d4b0421c3f8082500220120c3f80022c3f80423c3f81015c3f84025c3f84425'
        'c3f84825fa22c3f84c25d8605860024b1870704700bf00309a5f68450023'),
    VENEER: '5ff800f0fd330023',
    IRQ: (
        '1bf0080f16d00823019a20465361d2f80838029ac3f30d23a2f868330023cde90b33'
        '052322698df82c300d94d2f898300ba99847'),
    CALLBACK: (
        '10b52b4b1b78002b3dd02a4a1378032b0bd101232848294903640b78284cdbb22370'
        'd0f84035dbb20b7026490b7853b32548038801339bb2402b038023d91378012bd8b2'
        '04d11c4bd860022313701ae01378022b17d10120174b1864d3f840457a2c11d9d3f8'
        '40457f2c0dd8fa24d860c3f84c450824c3f800420323137000230b70124b187010bd'
        '40f2e530d3f8404584420ad940f2ea30d3f84045844204d801204ff47a74d860e2e7'
        '0123cee700bf684500239047002300309a5f9d4700239e4700238e4700238c4700238f470023'),
}


def install(builder):
    for address, preimage in PREIMAGES.items():
        original = bytes.fromhex(preimage)
        if builder.image.get(address, len(original)) != original:
            raise ValueError(f'ORCUS receiver SOF preimage changed at {address:#x}')

    # The callback is called via its RAM alias. Reuse its former literal
    # table for the Flash ISR helper. The helper uses no PC-relative data.
    callback = assemble(f"""
        push {{r4,lr}}
        ldr r2,={STATE:#x}
        ldr r3,={ENABLE:#x}
        ldrb r3,[r3]
        cmp r3,#0
        beq out
        ldrb r3,[r2]
        cmp r3,#3
        bne acquire
        ldr r0,={TIMER:#x}
        ldr r3,[r0,#0x548]
        strb r3,[r2,#13]
        ldr r3,[r0,#0x544]
        strb r3,[r2,#14]
    acquire:
        subs r1,r2,#4
        ldrb r3,[r1,#2]
        cbz r3,out
        ldrh r3,[r1]
        adds r3,#1
        uxth r3,r3
        strh r3,[r1]
        cmp r3,#64
        bls out
        ldrb r3,[r2]
        cmp r3,#1
        bne second
        ldr r0,={TIMER:#x}
        str r3,[r0,#12]
        movs r3,#2
        b set_state
    second:
        cmp r3,#2
        bne out
        movs r0,#1
        ldr r3,={TIMER:#x}
        str r0,[r3,#0x40]
        ldr r4,[r3,#0x540]
        cmp r4,#122
        bls slow
        ldr r4,[r3,#0x540]
        cmp r4,#127
        bhi slow
        movs r4,#250
        b commit
    slow:
        movw r0,#997
        ldr r4,[r3,#0x540]
        cmp r4,r0
        bls retry
        movw r0,#1002
        ldr r4,[r3,#0x540]
        cmp r4,r0
        bhi retry
        movs r0,#1
        movw r4,#1000
    commit:
        str r0,[r3,#12]
        str r4,[r3,#0x54c]
        movs r4,#8
        str r4,[r3,#0x200]
        movs r3,#3
        strb r3,[r2]
        movs r3,#0
        strb r3,[r1,#2]
        strb r0,[r1,#3]
    out:
        pop {{r4,pc}}
    retry:
        movs r3,#1
    set_state:
        strb r3,[r2]
        b out
        .ltorg
    """, CALLBACK_RAM)
    helper = (CALLBACK + len(callback) + 3) & ~3
    capture = assemble(sof_capture_lines(TIMER), helper)
    if helper + len(capture) > CALLBACK_END:
        raise ValueError('ORCUS receiver SOF code exceeds the native callback allocation')
    builder.edit(CALLBACK, callback, 'SOF callback; use IRQ captures in the steady state')
    builder.edit(helper, capture, 'SOF capture in native USB IRQ')
    builder.edit(IRQ_PATCH, assemble(f'bl #{helper:#x}', IRQ_PATCH), 'capture before the deferred callback')
    builder.symbols.update(sof_callback=CALLBACK_RAM, sof_irq=helper)


def _compare_callbacks(stock, patched):
    capture = 0

    def capture_on_write(uc, access, address, size, value, _):
        if value == 1:
            uc.mem_write(TIMER + 0x540, struct.pack('<I', capture))

    for arm in (stock, patched):
        arm.uc.mem_map(TIMER, 4096)
        arm.add_hook(UC_HOOK_MEM_WRITE, capture_on_write, begin=TIMER + 0x40, end=TIMER + 0x40)

    cases = 0
    for enabled, state, acquiring, counter, capture in itertools.product(
            (0, 1), range(6), (0, 1), (0, 63, 64, 65, 65535),
            (0, 122, 123, 127, 128, 997, 998, 1002, 1003)):
        results = []
        for arm in (stock, patched):
            arm.uc.mem_write(0x23004000, b'\xa5' * 4096)
            arm.uc.mem_write(ENABLE, bytes([enabled]))
            arm.uc.mem_write(STATE - 4, struct.pack('<HBBBB', counter, acquiring, 0, state, 0))
            arm.uc.mem_write(TIMER, bytes(4096))
            arm.uc.mem_write(TIMER + 0x544, struct.pack('<II', 0x1234, 0x5678))
            arm.setreg('r4', 0x12345678)
            arm.run(VENEER)
            if arm.reg('r4') != 0x12345678 or arm.reg('sp') != LAYOUT.stack:
                raise ValueError('ORCUS receiver callback changed the ABI')
            results.append((arm.uc.mem_read(0x23004000, 4096), arm.uc.mem_read(TIMER, 4096)))
        (stock_ram, stock_mmio), (patched_ram, patched_mmio) = results
        if enabled and state == 3:
            offset = STATE - 0x23004000
            if patched_ram[offset + 13:offset + 15] != b'\x78\x34' or any(patched_mmio[0x40:0x44]):
                raise ValueError('ORCUS receiver callback did not consume the IRQ capture pair')
            stock_ram[offset + 13:offset + 15] = b'\x78\x34'
            stock_mmio[0x40:0x44] = bytes(4)
            stock_mmio[0x540:0x544] = bytes(4)
        if (stock_ram, stock_mmio) != (patched_ram, patched_mmio):
            raise ValueError(f'ORCUS receiver acquisition differs at {enabled, state, acquiring, counter, capture}')
        cases += 1
    return cases


def _verify_irq(arm):
    capture = 0

    def timer_capture(uc, access, address, size, value, _):
        if value == 1:
            uc.mem_write(TIMER + 0x544, struct.pack('<I', capture))

    arm.add_hook(UC_HOOK_MEM_WRITE, timer_capture, begin=TIMER + 0x44, end=TIMER + 0x44)
    arm.ends.add(IRQ_PATCH + 4)
    previous = 0xEE
    cases = (0, 1, 124, 249, 0, 25, 0xFFFFFFFF)
    for capture in cases:
        arm.uc.mem_write(TIMER, bytes(4096))
        arm.put32(TIMER + 0x544, previous)
        arm.put32(0x23020010, 0x12345678)
        registers = {f'r{i}': 0x200 + i for i in (0, 1, *range(4, 12))}
        registers['r4'] = 0x23020000
        for register, value in registers.items():
            arm.setreg(register, value)
        arm.run(IRQ_PATCH)
        if (arm.reg('r2'), arm.reg('r3')) != (0x12345678, 5):
            raise ValueError('ORCUS receiver IRQ did not replay the original instructions')
        if any(arm.reg(reg) != value for reg, value in registers.items()) or arm.reg('sp') != LAYOUT.stack:
            raise ValueError('ORCUS receiver IRQ changed live registers')
        result = arm.u32(TIMER + 0x544), arm.u32(TIMER + 0x548), arm.u32(TIMER + 0x40)
        if result != (capture, previous, 0):
            raise ValueError('ORCUS receiver IRQ did not update the capture pair')
        previous = capture
    return len(cases)


def verify(builder):
    with Arm(builder.image, layout=LAYOUT) as stock, Arm(patched_image(builder), layout=LAYOUT) as patched:
        return dict(sof_callback_cases=_compare_callbacks(stock, patched), sof_irq_cases=_verify_irq(patched))
