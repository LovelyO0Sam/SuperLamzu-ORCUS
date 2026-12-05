"""Run the ORCUS native instruction paths with modeled SPI, radio and USB."""
import struct

from unicorn import UC_HOOK_MEM_WRITE

from superlamzu import advanced as A, native_clock as FLL, native_plock as PLOCK, protocol as P
from superlamzu.emulation import Arm
from superlamzu.native_plock_checks import Timeline
from superlamzu.settings import decode_record, encode_record
from superlamzu.verify import patched_image, request

from . import motion, mouse as M, native_lock as NL, receiver as R, receiver_abs as RX, sensor

FRAME = 0x23021000
USB_FIFO_NODE = 0x23021100


def _expect(actual, expected, context):
    if actual != expected:
        raise ValueError(f'ORCUS {context}: {actual!r} != {expected!r}')


def _mouse_checks(builder):
    with Arm(patched_image(builder), layout=sensor.LAYOUT) as cpu:
        cpu.stub(M.NVM_READ, value=1)
        init = builder.symbols['orcus_queue_init']
        cpu.uc.mem_write(M.STATE - 4, b'\xa5' * (M.STATE_BYTES + 8))
        cpu.run(init, 2)
        initial = bytes(48) + b'\x01' + bytes(M.STATE_BYTES - 49)
        _expect(cpu.uc.mem_read(M.STATE - 4, M.STATE_BYTES + 8),
                b'\xa5' * 4 + initial + b'\xa5' * 4, 'queue 2 state boundaries')
        _expect(cpu.byte(M.QUEUE2 + 4), 8, 'queue 2 stock capacity')

        def xfer(command, *payload):
            return request(cpu, command, payload, target=M)

        _expect(xfer(P.GET, 0, P.CAPS), (0xA0, P.capabilities(M.FLAGS, len(A.PRESETS))), 'SLZ1 CAPS')
        _expect(xfer(P.SET, 1, P.FPS, 1)[0], 0xA2, 'non-global FPS SET')
        _expect(xfer(P.SET, 0, P.FPS, len(A.PRESETS))[0], 0xA2, 'invalid FPS ID')
        _expect(xfer(P.SET, 0, P.FPS_CUSTOM, 2, 3, 4)[0], 0xA2, 'invalid FPS multipliers')
        _expect(xfer(P.SET, 0, P.LOCK, 1, 0xF4, 1)[0], 0xA2, 'invalid LOCK lead')
        _expect(xfer(P.SET, 0, P.ABS_MOTION, 2)[0], 0xA2, 'invalid ABS value')
        _expect(xfer(P.GET, 0, P.ABS_MOTION), (0xA0, bytes((0, P.ABS_MOTION, 0))), 'stock ABS default')
        _expect(xfer(0x83, 0, 0)[0], 0xA3, 'stock unknown command')
        fps_cases = _fps_checks(cpu, xfer)
        lock_cases = _lock_checks(cpu, builder, xfer)
        smoothing_cases = _smoothing_checks(cpu, xfer)
        snapshot_cases = _snapshot_checks(cpu, xfer)
        debounce_cases = _debounce_checks(cpu, xfer)
        path_cases = _path_checks(cpu, xfer, builder)
        _expect(xfer(P.SET, 0, P.ABS_MOTION, 1), (0xA0, bytes((0, P.ABS_MOTION, 1))), 'ABS enable')
        _expect(xfer(P.SET, 0, P.ABS_MOTION, 0), (0xA0, bytes((0, P.ABS_MOTION, 0))), 'ABS disable')
        persistence_cases = _persistence_checks(cpu, init, xfer)
    return {'fps_cases': fps_cases, 'lock_cases': lock_cases, 'smoothing_cases': smoothing_cases,
            'snapshot_cases': snapshot_cases, 'persistence_cases': persistence_cases,
            'debounce_cases': debounce_cases, 'path_cases': path_cases}


def _fps_checks(cpu, xfer):
    cpu.uc.mem_write(M.SENSOR_MODE, b'\x02')
    cpu.stub(M.SET_SENSOR_MODE)
    page = 0
    registers = {}
    failed = False
    recipes = []

    def original(arm):
        nonlocal page
        recipes.append((arm.reg('r0'), arm.reg('r1')))
        page = 0
        registers.clear()
        return 0x1234

    def write(arm):
        nonlocal page
        reg, value = arm.reg('r0') & 255, arm.reg('r1') & 255
        if reg == 127:
            page = value
        else:
            registers[page, reg] = value
        return 1

    def read(arm):
        value = registers.get((page, arm.reg('r0')), 0)
        arm.uc.mem_write(arm.reg('r1'), bytes([value ^ int(failed)]))
        return 1

    cpu.stub(sensor.DISPATCH, effect=original)
    cpu.stub(sensor.WRITE, effect=write)
    cpu.stub(sensor.READ, effect=read)
    worker = cpu.u32(M.RECIPE_PTR) & ~1
    cases = 0
    for ident, (_, unit, slow, fast) in enumerate(A.PRESETS):
        prior = cpu.byte(M.STATE + 8)
        result = xfer(P.SET, 0, P.FPS, ident)
        _expect(result, (0xA0, bytes((0, P.FPS, ident, prior, 1, len(A.PRESETS)))), 'pending FPS')
        _expect(cpu.calls[-1][:2], (M.SET_SENSOR_MODE, 2), 'mode queue')
        _expect(cpu.run(worker, 2, 1), 0x1234, 'native recipe return')
        _expect(xfer(P.GET, 0, P.FPS)[1][2:5], bytes((ident, ident, 0)), 'FPS applied')
        expected = {(7, 0x42): unit, (6, 0x53): slow, (6, 0x62): fast} if ident else {}
        _expect((page, registers), (0, expected), 'FPS SPI')
        cases += 1
    values = (35, 90, 40)
    _expect(xfer(P.SET, 0, P.FPS_CUSTOM, *values)[0], 0xA0, 'custom FPS request')
    cpu.run(worker, 3, 2)
    _expect(xfer(P.GET, 0, P.FPS_CUSTOM)[1], bytes((0, P.FPS_CUSTOM, 255, 255, 0, *values, *values, 1)),
            'custom FPS readback')
    failed = True
    xfer(P.SET, 0, P.FPS, 3)
    cpu.run(worker, 3, 2)
    _expect((recipes[-2:], registers, page), ([(3, 2), (3, 2)], {}, 0), 'FPS failed-read rollback')
    _expect(xfer(P.GET, 0, P.FPS)[1][2:5], b'\x03\x00\x01', 'FPS pending after failed SPI')
    return cases + 2


def _lock_checks(cpu, builder, xfer):
    timer = M.TIMER
    cpu.uc.mem_map(timer, 4096)
    capture = 40

    def sample(uc, access, address, size, value, _):
        if value == 1:
            uc.mem_write(timer + 0x54C, struct.pack('<I', capture))

    cpu.add_hook(UC_HOOK_MEM_WRITE, sample, begin=timer + 0x4C, end=timer + 0x4C)
    post_state = 4
    cpu.stub(builder.symbols['orcus_slot_original'], effect=lambda a: a.uc.mem_write(
        M.RADIO_STATE + 0x186, bytes([post_state])))
    cpu.uc.mem_write(M.TIMER_READY, b'\x01')
    cpu.uc.mem_write(0x2300E70C, b'\x01')
    cpu.uc.mem_write(M.DIVIDER, b'\x01')
    cpu.uc.mem_write(M.QUEUE2 + 1, b'\0')
    cpu.uc.mem_write(M.RADIO_STATE + 1, b'\x01\x01')
    cpu.stub(0x0E084544, value=0xFFFFFFEA)
    cases = 0
    for rate, period in ((1, 1000), (2, 500), (4, 250), (8, 115)):
        _expect(xfer(P.SET, 0, P.LOCK, 1, 80, 0)[1], bytes((0, P.LOCK, 1, 80, 0, 80, 0)), 'LOCK SET')
        cpu.uc.mem_write(M.TICKS, bytes([rate]))
        cpu.uc.mem_write(M.RADIO_STATE + 0x186, b'\x08')
        cpu.put32(timer + 0x540, period)
        cpu.run(M.SLOT, 0)
        wanted = period + capture - 80 if rate < 8 else period
        _expect(cpu.u32(timer + 0x540), wanted, 'LOCK compare update')
        xfer(P.SET, 0, P.LOCK, 0, 80, 0)
        _expect((cpu.u32(timer + 0x540), cpu.byte(M.STATE + 12)), (period, 0), 'LOCK release')
        cases += 1
    post_state = 8
    cpu.uc.mem_write(M.TICKS, b'\x04')
    cpu.uc.mem_write(M.QUEUE2 + 1, b'\x01')
    cpu.uc.mem_write(M.RADIO_STATE + 0x186, b'\x08')
    capture = 36
    xfer(P.SET, 0, P.LOCK, 1, 80, 0)
    for track, wanted in ((False, 250), (True, 206)):
        _expect(xfer(P.SET, 0, P.IDLE_TRACKING, int(track)),
                (0xA0, bytes((0, P.IDLE_TRACKING, int(track)))), 'idle tracking switch')
        cpu.put32(timer + 0x540, 250)
        cpu.run(M.SLOT, 0)
        _expect(cpu.u32(timer + 0x540), wanted, 'idle LOCK retiming')
    return cases + 2


def _native_lock_checks(builder):
    with Arm(patched_image(builder), layout=sensor.LAYOUT) as cpu:
        cpu.uc.mem_map(M.TIMER, 4096)
        timeline = Timeline(cpu, M.TIMER)
        target = builder.native_lock
        clock = M.STATE + NL.CLOCK_BASE + FLL.OFFSET
        ctrl = M.STATE + NL.CONTROLLER
        timer = M.TIMER
        calls = []
        delay = False

        def request_fll(arm):
            client = arm.reg('r2')
            _expect((arm.reg('r0'), arm.reg('r1'), client, arm.u32(client + 20)),
                    (0x0E088AD8, clock + FLL.SPEC, clock, 30), 'native high accuracy clock request')
            calls.append('request')
            if not delay:
                arm.put32(client + 8, 0)

        def release_fll(arm):
            _expect(arm.u32(timer + 0x200), 1 if arm.byte(M.TIMER_READY) else 0,
                    'native timer safe before clock release')
            calls.append('release')

        def start_timer(arm):
            arm.put32(timer + 0x200, 1)
            arm.put32(timer + 0x540, 1000)
            arm.uc.mem_write(M.TICKS, b'\x01')
            arm.uc.mem_write(M.TIMER_READY, b'\x01')

        def stop_timer(arm):
            arm.put32(timer + 0x200, 0)
            arm.uc.mem_write(M.TIMER_READY, b'\0')

        def slot(arm):
            arm.uc.mem_write(M.RADIO_STATE + 0x186, b'\x04')
            return 0x81

        cpu.stub(0x0E084544, effect=request_fll)
        cpu.stub(0x0E08452E, effect=release_fll)
        cpu.stub(0x0E0844DE, value=0x23020000)
        cpu.stub(0x0E080C08, value=0xFFFFFF88)
        cpu.stub(NL.TIMER_START, effect=start_timer)
        cpu.stub(NL.TIMER_STOP, effect=stop_timer)
        cpu.stub(builder.symbols['orcus_slot_original'], effect=slot)
        cpu.uc.mem_write(M.DIVIDER, b'\x01')
        cpu.uc.mem_write(NL.TRANSPORT, b'\x01')
        cpu.uc.mem_write(M.RADIO_STATE + 1, b'\x01\x01')
        cpu.uc.mem_write(M.QUEUE2 + 1, b'\0')

        def lock(enabled, lead=80):
            _expect(request(cpu, P.SET, (0, P.LOCK, enabled, lead, 0), target=M)[0], 0xA0, 'LOCK reply')

        def layout(shortcut, compare, wrap):
            return (cpu.u32(timer + 0x200), cpu.u32(timer + 0x540), cpu.u32(timer + 0x544)) == (shortcut, compare, wrap)

        cpu.run(target['start'])
        _expect((layout(1, 1000, 0), calls), (True, []), 'lock off at factory boot')
        lock(1)
        _expect((layout(2, 920, 1000), calls), (True, ['request']), '1 kHz split compare')
        for period in (500, 250):
            cpu.run(target['rate'], period)
            _expect(layout(2, period - 80, period), True, 'native rate switch')
        timeline.now = timeline.origin = timeline.count = 0
        timeline.advance(1040)
        _expect(timeline.reads, [170, 420, 670, 920], '4 kHz native report cadence')
        for moment in (1040, 1290):
            timeline.advance(moment)
            cpu.put32(timer + 0x140, 0)  # The native IRQ consumed compare 0.
            cpu.uc.mem_write(M.RADIO_STATE + 0x186, b'\x08')
            _expect(cpu.run(M.SLOT, 0), 0x81, 'native slot return')
        _expect(bool(cpu.byte(ctrl + PLOCK.FLAGS) & PLOCK.CALIBRATED), True, 'native slot phase acquisition')
        _expect(cpu.u32(timer + 0x200), 2, 'phase trim retains split compare')
        lock(1, 125)
        _expect(cpu.u32(timer + 0x200), 1, 'large lead falls back to legacy')
        lock(1)
        _expect(layout(2, 170, 250), True, 'new lead restores split')
        cpu.run(target['rate'], 125)
        _expect(layout(1, 115, 0), True, '8 kHz preserves stock compare')
        cpu.run(target['rate'], 250)
        cpu.uc.mem_write(NL.TRANSPORT, b'\0')
        cpu.run(M.SLOT)
        _expect(cpu.u32(timer + 0x200), 1, 'wired fallback')
        cpu.uc.mem_write(NL.TRANSPORT, b'\x01')
        cpu.run(M.SLOT)
        _expect(layout(2, 170, 250), True, 'wireless resumes split')
        lock(0)
        _expect((cpu.u32(timer + 0x200), cpu.u32(timer + 0x540), calls),
                (1, 250, ['request', 'release']), 'LOCK off returns the clock reference')
        delay = True
        lock(1)
        _expect(cpu.u32(timer + 0x200), 1, 'pending clock stays legacy')
        cpu.put32(clock + 8, 0)
        cpu.run(M.SLOT)
        _expect(layout(2, 170, 250), True, 'IRQ observes completed clock request')
        cpu.run(target['stop'])
        _expect((cpu.u32(timer + 0x200), cpu.byte(ctrl + PLOCK.FLAGS), calls),
                (0, 0, ['request', 'release', 'request', 'release']), 'native stop clears request and ownership')
    return 16


def _debounce_checks(cpu, xfer):
    saved = []
    cpu.stub(M.SCHEDULE_SAVE, effect=lambda arm: saved.append((arm.reg('r0'), arm.reg('r1'))))
    cpu.uc.mem_write(M.SETTINGS + 4, b'\x01')
    cache = 0x2300E1BB
    cpu.uc.mem_write(cache, b'\x01\x02\x03\x04\x44\x55')
    cpu.uc.mem_write(M.SETTINGS + M.PROFILE_STRIDE + 11, b'\x44\x55')
    for profile in (1, 2, 3):
        address = M.SETTINGS + (profile - 1) * M.PROFILE_STRIDE + 7
        values = (0, 255, 20, profile)
        _expect(xfer(P.SET, profile, P.DEBOUNCE, *values), (0xA0, bytes((profile, *values))), 'DB SET')
        _expect(xfer(P.GET, profile, P.DEBOUNCE), (0xA0, bytes((profile, *values))), 'DB GET')
        _expect(bytes(cpu.uc.mem_read(address, 4)), bytes(values), 'native profile storage')
        expected = b'\x01\x02\x03\x04' if profile == 1 else b'\x00\xff\x14\x02'
        _expect(bytes(cpu.uc.mem_read(cache, 6)), expected + b'\x44\x55', 'active profile cache only')
    for profile in (0, 4, 255):
        _expect(xfer(P.GET, profile, P.DEBOUNCE)[0], 0xA2, 'invalid debounce profile')
    _expect(xfer(P.SET, 1, P.DEBOUNCE, 1, 2, 3)[0], 0xA2, 'short debounce payload')
    _expect(saved, [(8, 0)] * 3, 'stock profile save')
    return 7


def _path_checks(cpu, xfer, builder):
    post = builder.symbols['orcus_motion_post']
    report = builder.symbols['orcus_motion_report']
    sample = b'\x01\x01\xfa\x00\xe1\xff'
    seen = []

    def direct(arm):
        seen.append(bytes(arm.uc.mem_read(arm.reg('r0'), 6)))
        _expect((arm.byte(M.MOTION_STATE), arm.reg('primask')),
                (motion.DIRECT | motion.OWNER, 0), 'callback ownership and native interrupt mask')

    cpu.stub(motion.NATIVE_CALLBACK, effect=direct)
    cpu.stub(motion.POST, value=0x55)
    cpu.stub(motion.REPORT, value=0x83)
    cpu.put32(motion.CALLBACK, motion.NATIVE_CALLBACK | 1)
    cpu.uc.mem_write(motion.SAMPLE, sample)
    cpu.put32(motion.QUEUE, 0x2300B808)
    cpu.uc.mem_write(motion.TRANSPORT, b'\x01')
    _expect(xfer(P.GET, 0, P.MOTION_PATH), (0xA0, bytes((0, P.MOTION_PATH, 0))), 'default thread')
    _expect(cpu.run(post, motion.QUEUE, FRAME, 0, 0), 0x55, 'thread calls stock post')
    _expect(xfer(P.SET, 0, P.MOTION_PATH, 2)[0], 0xA2, 'invalid path')
    _expect(xfer(P.SET, 0, P.MOTION_PATH, 1), (0xA0, bytes((0, P.MOTION_PATH, 1))), 'direct selection')
    _expect(cpu.run(post, motion.QUEUE, FRAME, 0, 0), 0, 'direct consumes sample')
    _expect((seen, cpu.byte(M.MOTION_STATE)), ([sample], motion.DIRECT), 'sample snapshot and release')
    for transport, waiter, used, callback in ((0, 0x2300B808, 0, motion.NATIVE_CALLBACK | 1),
                                               (1, motion.QUEUE, 0, motion.NATIVE_CALLBACK | 1),
                                               (1, 0x2300B808, 1, motion.NATIVE_CALLBACK | 1),
                                               (1, 0x2300B808, 0, 0)):
        cpu.uc.mem_write(motion.TRANSPORT, bytes([transport]))
        cpu.put32(motion.QUEUE, waiter)
        cpu.put32(motion.QUEUE + 32, used)
        cpu.put32(motion.CALLBACK, callback)
        _expect(cpu.run(post, motion.QUEUE, FRAME, 0, 0), 0x55, 'motion queue reports fallback')
    _expect(cpu.run(report), 0x83, 'idle timer report calls native')
    cpu.uc.mem_write(M.MOTION_STATE, bytes([motion.DIRECT | motion.OWNER]))
    previous_calls = len(cpu.calls)
    cpu.run(report)
    _expect(len(cpu.calls), previous_calls, 'timer defers during direct callback')
    cpu.uc.mem_write(M.MOTION_STATE, bytes([motion.DIRECT]))
    return 9


def _native_motion_checks(builder):
    image = patched_image(builder)
    for x, y, lift in ((20, -51, 0), (-32768, 32767, 1), (0, 0, 0)):
        reports = []
        for direct in (False, True):
            with Arm(image, layout=sensor.LAYOUT) as cpu:
                cpu.put32(motion.CALLBACK, motion.NATIVE_CALLBACK | 1)
                cpu.put32(motion.QUEUE, 0x2300B808)
                cpu.uc.mem_write(motion.SAMPLE, struct.pack('<BBhh', 1, lift, x, y))
                cpu.uc.mem_write(motion.TRANSPORT, b'\x01')
                for function in (0x0E068C0C, 0x0E06D678, 0x0E06A0A4, 0x0E06A0DC):
                    cpu.stub(function)
                cpu.stub(0x0E088848, value=8)
                packets = []

                def put(arm):
                    packets.append((arm.reg('r0'), bytes(arm.uc.mem_read(arm.reg('r1') + 4, 4))))
                    return 1

                cpu.stub(0x0E088808, effect=put)
                if direct:
                    cpu.uc.mem_write(M.MOTION_STATE, bytes([motion.DIRECT]))
                    cpu.run(builder.symbols['orcus_motion_post'], motion.QUEUE, 0, 0, 0)
                else:
                    cpu.run(motion.NATIVE_CALLBACK, motion.SAMPLE)
                reports.append(packets)
        expected = [(9, struct.pack('<hh', x, y))] if x or y else []
        _expect(reports, [expected, expected], 'native callback packet from both motion paths')
    return 3


def _smoothing_checks(cpu, xfer):
    class Model:
        page = 0
        value = 0
        stock = 0

    model = Model()

    def original(arm):
        model.page, model.value = 0, model.stock
        return 0x1234

    def write(arm):
        reg, value = arm.reg('r0') & 255, arm.reg('r1') & 255
        if reg == 127:
            model.page = value
        elif (model.page, reg) == (12, 0x4D):
            model.value = value
        return 1

    def read(arm):
        arm.uc.mem_write(arm.reg('r1'), bytes([model.value]))
        return 1

    cpu.stub(sensor.DISPATCH, effect=original)
    cpu.stub(sensor.WRITE, effect=write)
    cpu.stub(sensor.READ, effect=read)
    cpu.run(cpu.u32(M.RECIPE_PTR) & ~1, 2, 1)
    xfer(P.SET, 0, P.FPS, 0)
    cases = 0
    for mode, model.stock in ((4, 144), (6, 19), (7, 39)):
        cpu.uc.mem_write(M.SENSOR_MODE, bytes([mode]))
        for setting in (1, 0):
            _expect(xfer(P.SET, 0, P.SMOOTHING, setting),
                    (0xA0, bytes((0, P.SMOOTHING, setting | 2))), 'smoothing request')
            cpu.run(cpu.u32(M.RECIPE_PTR) & ~1, mode, 2)
            _expect(model.value, 2 if setting else model.stock, 'smoothing SPI')
            status = xfer(P.GET, 0, P.SMOOTHING)[1][2]
            _expect((status & 7, model.page), (setting | 4, 0), 'smoothing readback and page restore')
            cases += 1
    return cases


def _snapshot_checks(cpu, xfer):
    _expect(xfer(P.GET, 0, P.SENSOR_SNAPSHOT)[1][2:4], b'\x01\0', 'empty snapshot')
    cpu.uc.mem_write(M.SENSOR_READY, b'\x01')
    posted = []

    def post(arm):
        posted.append((arm.reg('r0'), bytes(arm.uc.mem_read(arm.reg('r1'), 12))))
        return 0

    cpu.stub(M.SENSOR_POST, effect=post)
    _expect(xfer(P.SET, 0, P.SENSOR_SNAPSHOT, 0x31, 0x12)[1][2:4], b'\x01\x01', 'pending snapshot')
    _expect(posted, [(M.SENSOR_QUEUE, struct.pack('<III', 11, 0, 0))], 'native sensor message')
    _expect(xfer(P.SET, 0, P.SENSOR_SNAPSHOT, 0x32, 0x12)[0], 0xA2, 'snapshot token isolation')
    page = 0
    recorded = []

    def write(arm):
        nonlocal page
        _expect(arm.reg('r0'), 127, 'snapshot page select only')
        page = arm.reg('r1')
        return 1

    def read(arm):
        register = arm.reg('r0')
        recorded.append((page, register))
        arm.uc.mem_write(arm.reg('r1'), bytes([register]))
        return 1

    cpu.stub(sensor.WRITE, effect=write)
    cpu.stub(sensor.READ, effect=read)
    cpu.uc.mem_write(sensor.LAYOUT.stack + 4, struct.pack('<I', 11))
    cpu.ends.add(0x0E07F4F0)
    cpu.run(0x0E07F3DE)
    cpu.ends.remove(0x0E07F4F0)
    _expect((recorded, page), (list(P.SENSOR_REGISTERS), 0), 'snapshot register order')
    status, reply = xfer(P.GET, 0, P.SENSOR_SNAPSHOT)
    _expect((status, reply[2:4], reply[6:10]), (0xA0, b'\x01\x02', b'\x31\x12\x31\x12'),
            'snapshot completion')
    _expect(reply[14:22], bytes(reg for _, reg in P.SENSOR_REGISTERS), 'snapshot readback')
    cpu.stub(M.SENSOR_POST, value=1)
    _expect(xfer(P.SET, 0, P.SENSOR_SNAPSHOT, 2, 0)[1][2:5], b'\x01\x03\xff', 'snapshot queue failure')
    return 4


def _persistence_checks(cpu, init, xfer):

    nvm = bytearray(b'\xff' * 16)

    def transfer(arm, write):
        offset, address, size = (arm.reg(reg) for reg in ('r0', 'r1', 'r2'))
        _expect((offset, size), (M.PERSIST_OFFSET, 16), 'bounded MRAM access')
        if write:
            _expect(address % 16, 0, 'aligned MRAM save buffer')
            nvm[:] = arm.uc.mem_read(address, size)
        else:
            arm.uc.mem_write(address, bytes(nvm))
        return 0

    cpu.stub(M.NVM_WRITE, effect=lambda arm: transfer(arm, True))
    cpu.stub(M.NVM_READ, effect=lambda arm: transfer(arm, False))
    _expect(xfer(P.GET, 0, P.SAVE_ADVANCED)[1][2], 0, 'factory empty saved record')
    for version in range(1, 6):
        nvm[:] = encode_record(fps=6, lock=1, lead=80, version=version)
        cpu.run(init, 2)
        _expect((cpu.byte(M.STATE + 3), cpu.byte(M.MOTION_STATE)), (6, 0),
                'earlier records restore configuration and retain the stock path')
    xfer(P.SET, 0, P.FPS_CUSTOM, 80, 10, 8)
    xfer(P.SET, 0, P.IDLE_TRACKING, 1)
    xfer(P.SET, 0, P.LOCK, 1, 125, 0)
    xfer(P.SET, 0, P.SMOOTHING, 1)
    xfer(P.SET, 0, P.ABS_MOTION, 1)
    xfer(P.SET, 0, P.MOTION_PATH, 1)
    status, reply = xfer(P.SET, 0, P.SAVE_ADVANCED, 1)
    _expect((status, reply[2], reply[3:]), (0xA0, 1, bytes(nvm)), 'MRAM save and readback')
    record = decode_record(nvm)
    _expect((record['fps'], record['custom'], record['lead'], record['tracking'],
             record['abs_motion'], record['motion_path']), (255, (80, 10, 8), 125, 1, 1, 1), 'saved settings contents')
    cpu.run(init, 2)
    _expect((cpu.byte(M.STATE + 3), cpu.byte(M.STATE + M.ABS)), (255, 1), 'saved settings at startup')
    _expect(cpu.byte(M.MOTION_STATE), motion.DIRECT, 'saved motion path at startup')
    nvm[14] ^= 0x80
    cpu.run(init, 2)
    _expect((cpu.byte(M.STATE + 3), cpu.byte(M.STATE + M.ABS)), (0, 0), 'corrupt record fallback')
    _expect(cpu.byte(M.MOTION_STATE), 0, 'corrupt record falls back to the stock path')
    return 9


def _motion_checks(mouse, radio):
    with Arm(mouse.image, layout=sensor.LAYOUT) as stock, \
            Arm(patched_image(mouse), layout=sensor.LAYOUT) as tx, \
            Arm(radio.image, layout=R.LAYOUT) as stock_rx, \
            Arm(patched_image(radio), layout=R.LAYOUT) as rx:
        frames = []
        messages = []
        usb = []

        def make_frame(cpu, samples, absolute, enabled=True):
            remaining = iter(samples)
            queue = 0x23004CC8

            def pop(arm):
                index = arm.reg('r0')
                if index == 0:
                    arm.uc.mem_write(arm.reg('r1'), b'\x01')
                    return 1 if enabled else 0
                sample = next(remaining, None) if index == 2 else None
                if sample is None:
                    return 0
                arm.uc.mem_write(arm.reg('r1'), struct.pack('<hh', *sample))
                return 1

            cpu.stub(queue, effect=pop)
            cpu.uc.mem_write(M.STATE + M.ABS, bytes([absolute]))
            cpu.uc.mem_write(FRAME, bytes(32))
            _expect(cpu.run(0x23004260, FRAME, 1), 1, 'native motion frame')
            frame = bytes(cpu.uc.mem_read(FRAME, 12))
            cpu.uc.mem_write(0x23007D0B, b'\0')
            return frame

        def transfer(arm):
            node = arm.u32(arm.reg('r0'))
            frame = frames[-1]
            # The transmitter length counts S1. The RX motion record starts
            # with the resulting payload length, then the protocol header.
            arm.uc.mem_write(node, bytes([frame[0] - 1]) + frame[2:])
            return 1

        def publish(arm):
            messages.append(bytes(arm.uc.mem_read(arm.reg('r1') + 6, 9)))

        def deliver(arm):
            usb.append(struct.unpack('<hh', arm.uc.mem_read(arm.reg('r0') + 2, 4)))

        for cpu in (stock_rx, rx):
            cpu.stub(0x23002974, effect=transfer)
            cpu.stub(0x23003990, value=USB_FIFO_NODE)
            cpu.stub(0x23003930, effect=publish)
            cpu.stub(RX.RING_PUSH, effect=deliver)
            cpu.uc.mem_write(0x23008C0A, b'\x01')
        patched = make_frame(tx, [(5, -7)], False)
        original = make_frame(stock, [(5, -7)], False)
        _expect(patched, original, 'relative frame encoding')
        frames.append(make_frame(stock, [(5, -7), (10, -11)], False))
        stock_rx.run(RX.FRAME)
        expected_relative = messages.copy()
        messages.clear()
        rx.run(RX.FRAME)
        _expect(messages, expected_relative, 'relative dual reception compared with stock')

        sequences = (
            ([(10, -20), (33, -44)], True, [(0, 0), (33, -44)]),
            ([(2, 1)], True, [(2, 1)]),
            ([], True, [(0, 0)]),
            ([(-100, 200)], False, [(-100, 200)]),
            ([(1, 2), (-2, -3)], True, [(0, 0), (-2, -3)]),
        )
        for samples, enabled, expected in sequences:
            messages.clear()
            usb.clear()
            frames.append(make_frame(tx, samples, enabled))
            rx.run(RX.FRAME)
            for report in messages:
                rx.uc.mem_write(USB_FIFO_NODE + 6, report)
                rx.run(radio.symbols['rx_abs_deliver'], USB_FIFO_NODE + 6)
            _expect(usb, expected, f'paired motion via native frame/FIFO {frames[-1].hex()}')
        # Duplicate totals produce no motion. A lost frame is recovered by
        # the next cumulative frame, and an oversized jump rebases to zero.
        for samples, expected, deliver_frame in (
            ([(77, 45)], [(0, 0)], False),
            ([(8, -9)], [(85, 36)], True),
            ([(0x4000, 1)], [(0, 0)], True),
        ):
            frame = make_frame(tx, samples, True)
            if not deliver_frame:
                continue
            for retry in (False, True):
                messages.clear()
                usb.clear()
                frames.append(frame)
                rx.run(RX.FRAME)
                for report in messages:
                    rx.uc.mem_write(USB_FIFO_NODE + 6, report)
                    rx.run(radio.symbols['rx_abs_deliver'], USB_FIFO_NODE + 6)
                _expect(usb, [(0, 0)] if retry else expected, 'ABS loss, duplicate or jump recovery')
        _usb_checks(radio, rx)
        return len(sequences) + 1 + 4 + 2


def _usb_checks(radio, rx):
    # Execute the alternate native USB-report adapter through its real
    # acceptance call. Only the USB queue boundary is modeled here.
    accepted = False
    captured = []

    def submit(arm):
        captured.append(struct.unpack('<hh', arm.uc.mem_read(arm.reg('r1') + 2, 4)))
        return int(accepted)

    rx.stub(RX.USB_REPORT, effect=submit)
    consumer = radio.symbols['rx_abs_deliver'] + 4
    rx.uc.mem_write(RX.BASELINE, b'\x08')
    rx.uc.mem_write(RX.X, struct.pack('<H', 0xFFFF))
    rx.uc.mem_write(RX.Y, struct.pack('<H', 0))
    for accepted in (False, True):
        rx.uc.mem_write(USB_FIFO_NODE + 6, struct.pack('<BBHHBBB', 1, 0, 2, 0xFFFC, 0, 0, 8))
        rx.run(consumer, 2, USB_FIFO_NODE + 6, 8)
        _expect(captured[-1], (3, -4), 'alternate USB queue wraparound')
        _expect(tuple(struct.unpack('<H', rx.uc.mem_read(a, 2))[0] for a in (RX.X, RX.Y)),
                (2, 0xFFFC) if accepted else (0xFFFF, 0), 'USB rejection leaves ABS baseline')


def verify(mouse, receiver):
    return dict(_mouse_checks(mouse), native_lock_cases=_native_lock_checks(mouse),
                native_motion_cases=_native_motion_checks(mouse),
                paired_abs_cases=_motion_checks(mouse, receiver))
