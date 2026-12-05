"""ORCUS 0.0.1.9 sensor, motion, timing and configuration hooks."""
import struct
from functools import partial
from types import SimpleNamespace

from superlamzu import advanced as A, protocol as P
from superlamzu import native_clock as FLL, native_plock as PLOCK, settings

from . import motion, native_lock, sensor

QUEUE = 0x2300EB3D
QUEUE2 = QUEUE + 2 * 298
STATE = (QUEUE2 + 10 + 8 * 12 + 3) & ~3
TOTAL, FIRST, SECOND = STATE + 32, STATE + 36, STATE + 40
ABS = 16
FRAME_MODE = 17
SMOOTHING = 18
MOTION_STATE = STATE + 19
SNAPSHOT = STATE + 48
SAVED = STATE + 72
SETTINGS, PROFILE_STRIDE = 0x23009C00, 233
RELOAD_DB, SCHEDULE_SAVE = 0x0E06C108, 0x0E0737F4
STATE_BYTES = native_lock.BYTES
PERSIST_OFFSET = 0x1A72D0
NVM_READ, NVM_WRITE = 0x0E07359C, 0x0E0735B8
PACKET = 0x2300D340
GROUP1 = 0x0E070C70
SENSOR_MODE, SENSOR_READY, SET_SENSOR_MODE = 0x2300F381, 0x2300F382, 0x0E07EE48
SENSOR_QUEUE, SENSOR_POST = 0x2300DEB8, 0x0E087D84
RECIPE_PTR = 0x0E07F6A8
TIMER, TIMER_READY = 0x5F9A2000, 0x2300E1F3
RADIO_STATE, SLOT = 0x23007A24, 0x2300444C
DIVIDER, TICKS = 0x2300E713, 0x2300E1F4
FLAGS = (P.F_B | P.F_DB | P.F_MOTION_PATH | P.F_FPS | P.F_FPS_CUSTOM | P.F_LOCK | P.F_ABS |
         P.F_SMOOTHING | P.F_SENSOR_SNAPSHOT | P.F_IDLE_TRACKING | P.F_ADV_SAVED)
IRQ_MASK = ['.hword 0xf3ef,0x8c10', 'cpsid i']  # MRS r12, PRIMASK
IRQ_RESTORE = '.hword 0xf38c,0x8810'           # MSR PRIMASK, r12


def _check(builder, address, original):
    original = bytes.fromhex(original)
    if builder.image.get(sensor.flash_source(address), len(original)) != original:
        raise ValueError(f'ORCUS mouse preimage changed at {address:#x}')


def _veneer(builder, address, destination, original, reason):
    _check(builder, address, original)
    if address & 3:
        raise ValueError('ORCUS ARM veneer must be word-aligned')
    builder.edit(address, bytes.fromhex('5ff800f0') + struct.pack('<I', destination | 1), reason)


def _configure(builder, configure_lock, save, validate, target):
    call = partial(A.call, target=target)
    cap = builder.alloc('orcus_capabilities', P.capabilities(FLAGS, len(A.PRESETS)))
    fallback = builder.code('orcus_group1_original', [
        'push.w {r4,r5,r6,r7,r8,lr}', *A.tail(GROUP1 + 4, target=target),
    ])
    # Unsigned byte access also works when the Cortex-M unaligned trap is on.
    handler = builder.code('orcus_group1', [
        *A.addr('r3', PACKET), 'ldrb r2,[r3,#5]', f'cmp r2,#{P.GET}', 'beq ext',
        f'cmp r2,#{P.SET}', 'beq ext', *A.tail(fallback, target=target),
        'ext:', 'push {r4,r5,r6,r7,lr}', 'sub sp,#4', 'mov r4,r3', 'mov r5,r2',
        *A.addr('r7', STATE), 'ldrb r6,[r4,#7]', 'ldrb r0,[r4,#6]',
        f'cmp r6,#{P.DEBOUNCE}', 'beq.w debounce', 'cmp r0,#0', 'bne.w reject',
        'ldrb r0,[r4,#3]', f'cmp r5,#{P.GET}', 'beq.w get',
        'cmp r6,#2', 'beq fps_set', 'cmp r6,#5', 'beq custom_set',
        'cmp r6,#3', 'beq.w lock_set', 'cmp r6,#7', 'beq.w smooth_set',
        'cmp r6,#6', 'beq.w snapshot_set', 'cmp r6,#9', 'beq.w track_set', 'cmp r6,#8', 'beq.w save_set',
        f'cmp r6,#{P.MOTION_PATH}', 'beq.w path_set',
        'cmp r6,#11', 'bne.w reject',
        'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#1', 'bhi.w reject',
        f'strb r0,[r7,#{ABS}]', 'b.w abs_get',
        'lock_set:', 'cmp r0,#5', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#1', 'bhi.w reject',
        'ldrb r1,[r4,#9]', 'ldrb r2,[r4,#10]', 'orr r1,r1,r2,lsl #8',
        'movw r2,#499', 'cmp r1,r2', 'bhi.w reject', *IRQ_MASK, 'strb r0,[r7,#2]',
        'strh r1,[r7,#4]', 'movs r1,#0', 'strh r1,[r7,#6]', IRQ_RESTORE,
        *call(configure_lock), 'b.w lock_get',
        'fps_set:', 'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]',
        f'cmp r0,#{len(A.PRESETS)}', 'bhs.w reject', *IRQ_MASK, 'b queue',
        'custom_set:', 'cmp r0,#5', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#0',
        'beq.w reject', 'ldrb r1,[r4,#9]', 'ldrb r2,[r4,#10]', 'cmp r2,#0',
        'beq.w reject', 'cmp r1,r2', 'blo.w reject', *IRQ_MASK,
        'strb r0,[r7,#13]', 'strb r1,[r7,#14]', 'strb r2,[r7,#15]', 'movs r0,#255',
        'queue:', 'strb r0,[r7,#3]', 'movs r0,#1', 'strb r0,[r7,#9]', IRQ_RESTORE,
        'b schedule',
        'smooth_set:', 'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#1', 'bhi.w reject',
        *IRQ_MASK, f'ldrb r1,[r7,#{SMOOTHING}]', 'and r1,r1,#128', 'orrs r0,r1',
        'orr r0,r0,#2', f'strb r0,[r7,#{SMOOTHING}]', IRQ_RESTORE,
        'schedule:',
        *A.addr('r0', SENSOR_MODE), 'ldrb r0,[r0]', 'cmp r0,#2', 'blo queued',
        'cmp r0,#7', 'bhi queued', 'cmp r0,#5', 'beq queued',
        *call(SET_SENSOR_MODE), 'queued:', 'cmp r6,#7', 'beq smooth_get', 'b.w timing_get',
        'get:', 'cmp r0,#2', 'bne.w reject', 'cmp r6,#0', 'beq.w caps',
        'cmp r6,#11', 'beq.w abs_get', 'cmp r6,#3', 'beq.w lock_get',
        'cmp r6,#2', 'beq.w timing_get', 'cmp r6,#5', 'beq.w timing_get',
        'cmp r6,#6', 'beq.w snapshot_get', 'cmp r6,#9', 'beq.w track_get',
        'cmp r6,#8', 'beq.w saved_get', f'cmp r6,#{P.MOTION_PATH}', 'beq.w path_get',
        'cmp r6,#7', 'bne.w reject',
        'smooth_get:', f'ldrb r0,[r7,#{SMOOTHING}]', 'and r0,r0,#127', 'b.w small_reply',
        'track_set:', 'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#1', 'bhi.w reject',
        *IRQ_MASK, f'ldrb r1,[r7,#{SMOOTHING}]', 'and r1,r1,#127',
        'orr r1,r1,r0,lsl #7', f'strb r1,[r7,#{SMOOTHING}]', IRQ_RESTORE,
        'track_get:', f'ldrb r0,[r7,#{SMOOTHING}]', 'lsrs r0,#7',
        'small_reply:', 'strb r0,[r4,#8]', 'movs r0,#3', 'b.w success',
        'path_set:', 'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]',
        'cmp r0,#1', 'bhi.w reject', *IRQ_MASK, f'ldrb r1,[r7,#{MOTION_STATE - STATE}]',
        'bfi r1,r0,#4,#1', f'strb r1,[r7,#{MOTION_STATE - STATE}]', IRQ_RESTORE,
        'path_get:', f'ldrb r0,[r7,#{MOTION_STATE - STATE}]', 'ubfx r0,r0,#4,#1', 'b small_reply',
        'debounce:', 'subs r6,r0,#1', 'cmp r6,#2', 'bhi.w reject',
        *A.addr('r1', SETTINGS), f'movs r2,#{PROFILE_STRIDE}', 'mla r7,r2,r6,r1',
        'ldrb r0,[r4,#3]', f'cmp r5,#{P.GET}', 'beq db_get', 'cmp r0,#6', 'bne.w reject',
        *IRQ_MASK,
        *[op for i in range(4) for op in (f'ldrb r2,[r4,#{8 + i}]', f'strb r2,[r7,#{7 + i}]')],
        IRQ_RESTORE, 'ldrb r0,[r1,#4]', 'cmp r0,r6', 'bne db_save',
        *call(RELOAD_DB), 'db_save:', 'movs r0,#8', 'movs r1,#0', *call(SCHEDULE_SAVE), 'b db_reply',
        'db_get:', 'cmp r0,#2', 'bne.w reject', 'db_reply:',
        *[op for i in range(4) for op in (f'ldrb r2,[r7,#{7 + i}]', f'strb r2,[r4,#{7 + i}]')],
        'movs r0,#5', 'b.w success',
        'snapshot_set:', 'cmp r0,#4', 'bne.w reject', *A.addr('r0', SENSOR_READY),
        'ldrb r0,[r0]', 'cmp r0,#0', 'beq.w reject',
        *A.addr('r5', SNAPSHOT), 'ldrh r1,[r4,#8]', 'cmp r1,#0', 'beq.w reject',
        'ldrb r0,[r5,#1]', 'cmp r0,#1', 'beq busy_snapshot',
        'strh r1,[r5,#4]', 'movs r0,#0', 'strb r0,[r5,#2]', 'movs r0,#1', 'strb r0,[r5,#1]',
        'sub sp,#16', 'movs r0,#11', 'str r0,[sp]', 'movs r2,#0', 'movs r3,#0',
        'str r2,[sp,#4]', 'str r2,[sp,#8]', *A.addr('r0', SENSOR_QUEUE), 'mov r1,sp',
        *call(SENSOR_POST), 'add sp,#16', 'cmp r0,#0', 'beq snapshot_get',
        'ldrh r0,[r5,#4]', 'strh r0,[r5,#6]', 'movs r0,#255', 'strb r0,[r5,#2]',
        'movs r0,#3', 'strb r0,[r5,#1]', 'b snapshot_get',
        'busy_snapshot:', 'ldrh r0,[r5,#4]', 'cmp r0,r1', 'bne.w reject',
        'snapshot_get:', *A.addr('r5', SNAPSHOT), *IRQ_MASK,
        *[op for i in range(0, 24, 4) for op in (f'ldr r0,[r5,#{i}]', f'str r0,[r4,#{8 + i}]')],
        IRQ_RESTORE, 'movs r0,#26', 'b success',
        'save_set:', 'cmp r0,#3', 'bne.w reject', 'ldrb r0,[r4,#8]', 'cmp r0,#1', 'bne.w reject',
        *call(save), 'cmp r0,#0', 'beq.w reject',
        'saved_get:', *A.addr('r0', SAVED), *call(validate), 'strb r0,[r4,#8]',
        *A.addr('r0', SAVED), 'add r1,r4,#9', 'movs r2,#16',
        'saved_copy:', 'ldrb r3,[r0],#1', 'strb r3,[r1],#1', 'subs r2,#1', 'bne saved_copy',
        'movs r0,#19', 'b.w success',
        'caps:', *A.addr('r0', cap), 'adds r1,r4,#6', 'movs r2,#12',
        'caps_copy:', 'ldrb r3,[r0],#1', 'strb r3,[r1],#1', 'subs r2,#1', 'bne caps_copy',
        'movs r0,#12', 'b success',
        'abs_get:', f'ldrb r0,[r7,#{ABS}]', 'strb r0,[r4,#8]', 'movs r0,#3', 'b success',
        'lock_get:', 'ldrb r0,[r7,#2]', 'strb r0,[r4,#8]', 'ldrh r0,[r7,#4]',
        'strb r0,[r4,#9]', 'lsrs r1,r0,#8', 'strb r1,[r4,#10]', 'cmp r0,#0',
        'it eq', 'moveq r0,#80', 'strb r0,[r4,#11]', 'lsrs r0,#8', 'strb r0,[r4,#12]',
        'movs r0,#7', 'b success',
        'timing_get:', *IRQ_MASK, 'ldrb r0,[r7,#3]', 'strb r0,[r4,#8]',
        'ldrb r0,[r7,#8]', 'strb r0,[r4,#9]', 'ldrb r0,[r7,#9]', 'strb r0,[r4,#10]',
        'cmp r6,#5', 'beq custom_get', f'movs r0,#{len(A.PRESETS)}', 'strb r0,[r4,#11]',
        'movs r0,#6', 'b fps_reply',
        'custom_get:', 'ldrb r0,[r7,#13]', 'strb r0,[r4,#11]', 'ldrb r0,[r7,#14]',
        'strb r0,[r4,#12]', 'ldrb r0,[r7,#15]', 'strb r0,[r4,#13]',
        *[op for i in range(4) for op in (f'ldrb r0,[r7,#{24 + i}]', f'strb r0,[r4,#{14 + i}]')],
        'movs r0,#12', 'fps_reply:', IRQ_RESTORE,
        'success:', 'strb r0,[r4,#3]', 'movs r0,#0xa0', 'b done',
        'reject:', 'movs r0,#0xa2', 'done:', 'strb r0,[r4]', 'add sp,#4', 'pop {r4,r5,r6,r7,pc}',
    ])
    _check(builder, GROUP1, '2de9f041ac4c6379')
    builder.branch(GROUP1, handler, 'SLZ1 in the native ORCUS group 1 handler')


def _fps(builder, target):
    call = partial(A.call, target=target)
    table = builder.alloc('orcus_fps_table', bytes(v for _, u, s, f in A.PRESETS[1:] for v in (u, s, f)))
    custom = builder.code('orcus_fps_custom', A.without_diagnostic_counters(
        A._custom_fps_lines(target=target)))
    fps = builder.code('orcus_fps_apply', A.without_diagnostic_counters(
        A._fps_lines(table, custom, target=target)))
    smoothing = builder.code('orcus_smoothing_apply', settings._apply_lines(target=target))
    dispatch = builder.code('orcus_recipe_dispatch', [
        'push {r4,r5,r6,lr}', 'mov r4,r0', 'mov r5,r1', *call(sensor.DISPATCH),
        'mov r6,r0', 'cmp r4,#2', 'blo done', 'cmp r4,#7', 'bhi done', 'cmp r4,#5', 'beq done',
        *A.addr('r0', STATE), 'movs r1,#0', 'strb r1,[r0,#27]',
        *call(fps),
        # Stock is a defined fallback if a write or readback failed.
        *A.addr('r0', STATE), 'ldrb r1,[r0,#9]', 'cmp r1,#0', 'beq done',
        'mov r0,r4', 'mov r1,r5', *call(sensor.DISPATCH),
        *A.addr('r0', STATE), 'movs r1,#0', 'strb r1,[r0,#8]',
        'done:', 'mov r0,r4', 'mov r1,r5', *call(smoothing),
        'mov r0,r6', 'pop {r4,r5,r6,pc}',
    ])
    _check(builder, RECIPE_PTR, 'ad4e0023')
    builder.edit(RECIPE_PTR, struct.pack('<I', dispatch | 1), 'apply FPS under native sensor worker')

    snapshot = builder.code('orcus_snapshot_worker', A._snapshot_worker_lines(target=target))
    snapshot_dispatch = builder.code('orcus_snapshot_dispatch', [
        'ldr r3,[sp,#4]', 'cmp r3,#11', 'bne native', *call(snapshot),
        *A.tail(0x0E07F4F0, target=target), 'native:', 'subs r3,#1',
        *A.tail(0x0E07F3E2, target=target),
    ])
    _check(builder, 0x0E07F3DE, '019b013b092b00f28480')
    builder.branch(0x0E07F3DE, snapshot_dispatch, 'read the SPI snapshot inside the native sensor thread')


def _lock(builder, target):
    call = partial(A.call, target=target)
    idle = builder.code('orcus_lock_idle', A._idle_lines(target=target))
    release = builder.code('orcus_lock_release', A._release_lines(target=target))
    phase = builder.code('orcus_lock_phase', A.without_diagnostic_counters(
        A._lock_lines(idle, target=target)))
    timing = native_lock.install(builder, target, release)
    builder.native_lock = timing
    native = builder.code('orcus_slot_original', [
        'push.w {r3,r4,r5,r6,r7,r8,r9,r10,r11,lr}',
        *A.addr('r4', RADIO_STATE), 'ldrb r3,[r4,#2]', *A.tail(SLOT + 8, target=target),
    ])
    slot = builder.code('orcus_radio_slot', [
        *A.addr('r1', STATE), 'ldrb r1,[r1,#2]', 'cmp r1,#0', 'beq native',
        *A.addr('r1', TIMER_READY), 'ldrb r1,[r1]', 'cmp r1,#1', 'bne native',
        'push {r4-r8,lr}', 'mov r8,r0', *A.addr('r4', STATE),
        *A.addr('r5', RADIO_STATE),
        'ldrb.w r6,[r5,#0x186]', 'orr r6,r6,#0x100', 'ldrb r1,[r5,#1]',
        'cmp r1,#0', 'it ne', 'orrne r6,r6,#0x200', *A.addr('r1', QUEUE2),
        'ldrb r1,[r1,#1]', 'cmp r1,#0', 'it eq', 'orreq r6,r6,#0x400',
        *A.addr('r7', STATE + native_lock.CONTROLLER),
        *A.addr('r1', native_lock.TRANSPORT), 'ldrb r1,[r1]', 'cmp r1,#1', 'bne wired',
        f'ldrb r1,[r7,#{PLOCK.FLAGS}]', f'tst r1,#{PLOCK.SPLIT}', 'beq consider',
        f'ldrb r1,[r7,#{PLOCK.COUNTDOWN}]', 'cmp r1,#0', 'beq capture',
        'subs r1,#1', f'strb r1,[r7,#{PLOCK.COUNTDOWN}]', 'b call_only',
        'consider:', *A.addr('r1', STATE + native_lock.CLOCK_BASE + FLL.OFFSET),
        f'ldrb r1,[r1,#{FLL.PHASE}]', f'cmp r1,#{FLL.PENDING}', 'beq select',
        f'cmp r1,#{FLL.HELD}', 'bne legacy', 'select:',
        'movs r0,#1', *call(timing['select']),
        f'ldrb r1,[r7,#{PLOCK.FLAGS}]', f'tst r1,#{PLOCK.SPLIT}', 'bne capture',
        'legacy:', 'mov r0,r8', *call(native), 'mov r8,r0', *call(phase), 'b done',
        'capture:', *A.addr('r1', TIMER), 'movw r0,#65535', 'str.w r0,[r1,#0x548]',
        'movs r0,#1', 'str r0,[r1,#0x48]', 'mov r0,r8', *call(native), 'mov r8,r0',
        'mov r0,r7', *A.addr('r1', TIMER), 'ldrh.w r1,[r1,#0x548]', 'mov r2,r6',
        *call(timing['phase']), 'b done',
        'wired:', f'ldrb r1,[r7,#{PLOCK.FLAGS}]', f'tst r1,#{PLOCK.SPLIT}', 'beq call_only',
        'movs r0,#0', *call(timing['select']), 'call_only:', 'mov r0,r8', *call(native), 'mov r8,r0',
        'done:', 'mov r0,r8', 'pop {r4-r8,pc}',
        'native:', *A.tail(native, target=target),
    ])
    _check(builder, 0x23004A4C, 'fff7fefc')
    _veneer(builder, SLOT, slot, '2de9f84faa4ca378', 'capture phase on native radio slot boundary')
    return timing['configure']


def _persistence(builder, target):
    call = partial(A.call, target=target)
    # Native profile writes end at 0x1A72D0. The next factory region starts
    # at 0x1A8000, and this MRAM driver copies 16-byte aligned spans directly.
    for address, original in (
        (0x0E07359C, '30b4134604460448826815680a46ac46214630bc6047'),
        (0x0E0735B8, '30b4134604460448826855680a46ac46214630bc6047'),
        (0x0E088F18, 'f090080e'), (0x0E0890F0, '7947080e9f47080e'),
        (0x0E08479E, '0846b0f5001f114610b51a4610d2c0f500139a420cd800f1606042ea000414f00f0405d103f01bffbff35f8f204610bd6ff01500fbe7'),
        (0x0E07365C, '4ff43475'), (0x0E0736D0, '4ff43475'),
        (0x0E07367A, '0c482a462146fff79aff'),
        (0x0E0736AC, '00701a00'), (0x0E07370C, '00701a00'),
        (0x0E0736F6, '05482a462146fff75cff'),
        (0x0E073740, '4ff4d410fff738ff'),
        (0x0E07395A, '4ff4347221463048fff71bfe'),
        (0x0E073A24, '00701a00'),
    ):
        _check(builder, address, original)
    validate = builder.code('orcus_saved_validate', settings._validate_lines(len(A.PRESETS)))
    save = builder.code('orcus_save', [
        'push {r4,r5,r6,lr}', 'sub sp,#32', 'add r4,sp,#15', 'bic r4,r4,#15',
        *A.addr('r0', int.from_bytes(P.ADV_MAGIC, 'little')), 'str r0,[r4]',
        f'movs r0,#{P.ADV_RECORD_VERSION}', 'strb r0,[r4,#4]',
        *A.addr('r5', STATE), *IRQ_MASK,
        f'ldrb r0,[r5,#{SMOOTHING}]', 'and r1,r0,#1', 'strb r1,[r4,#5]', 'lsrs r1,r0,#7',
        f'ldrb r0,[r5,#{ABS}]', 'orr r1,r1,r0,lsl #2',
        f'ldrb r0,[r5,#{MOTION_STATE - STATE}]', 'ubfx r0,r0,#4,#1',
        'orr r1,r1,r0,lsl #1', 'strb r1,[r4,#11]',
        'ldrh r0,[r5,#4]', 'strh r0,[r4,#12]',
        *[op for src, dst in ((3, 6), (2, 7), (13, 8), (14, 9), (15, 10))
          for op in (f'ldrb r0,[r5,#{src}]', f'strb r0,[r4,#{dst}]')],
        IRQ_RESTORE, 'movs r0,#0', 'movw r1,#0x5a5a',
        'sum:', 'ldrb r2,[r4,r0]', 'adds r1,r2', 'adds r0,#1', 'cmp r0,#14', 'blo sum',
        'strh r1,[r4,#14]',
        *A.addr('r0', PERSIST_OFFSET), 'mov r1,r4', 'movs r2,#16', *call(NVM_WRITE),
        'cmp r0,#0', 'bne fail', *A.addr('r0', PERSIST_OFFSET), *A.addr('r5', SAVED),
        'mov r1,r5', 'movs r2,#16', *call(NVM_READ), 'cmp r0,#0', 'bne fail',
        'movs r1,#0', 'compare:', 'ldrb r2,[r4,r1]', 'ldrb r3,[r5,r1]', 'cmp r2,r3',
        'bne fail', 'adds r1,#1', 'cmp r1,#16', 'blo compare', 'movs r0,#1', 'b out',
        'fail:', 'movs r0,#0', 'out:', 'add sp,#32', 'pop {r4,r5,r6,pc}',
    ])
    load = builder.code('orcus_saved_load', [
        'push {r4,r5,r6,lr}', *A.addr('r0', PERSIST_OFFSET), *A.addr('r4', SAVED),
        'mov r1,r4', 'movs r2,#16', *call(NVM_READ), 'cmp r0,#0', 'bne fail',
        'mov r0,r4', *call(validate), 'cmp r0,#0', 'beq out',
        *A.addr('r5', STATE),
        *[op for src, dst in ((6, 3), (7, 2), (8, 13), (9, 14), (10, 15))
          for op in (f'ldrb r0,[r4,#{src}]', f'strb r0,[r5,#{dst}]')],
        'ldrh r0,[r4,#12]', 'strh r0,[r5,#4]',
        'ldrb r0,[r4,#11]', 'ubfx r1,r0,#2,#1', f'strb r1,[r5,#{ABS}]',
        'and r1,r0,#2', 'lsls r1,r1,#3', f'strb r1,[r5,#{MOTION_STATE - STATE}]',
        'and r0,r0,#1', 'ldrb r1,[r4,#5]', 'orr r1,r1,r0,lsl #7',
        'orr r1,r1,#2', f'strb r1,[r5,#{SMOOTHING}]',
        'movs r0,#1', 'strb r0,[r5,#9]', 'b out',
        'fail:', 'movs r0,#0', 'str r0,[r4]', 'out:', 'pop {r4,r5,r6,pc}',
    ])
    return load, save, validate


def install(builder):
    if STATE + STATE_BYTES > QUEUE2 + 298:
        raise ValueError('ORCUS extension state exceeds the unused queue 2 tail')
    _check(builder, 0x0E0745BC, '30b54ff49574012104fb00f50d4b0228')
    _check(builder, 0x0E074600, '3deb0023')
    _check(builder, 0x0E0745DC, '16bf1821082211714ff00c0104fb00f008bf83f85822')
    _check(builder, 0x0E0805EA, 'f3f7e7ff')
    _check(builder, RELOAD_DB, 'e920094b094a197900fb0133d9795170197a9170597ad170997a1171d97a1b7b51719371704700bf009c0023bae10023')
    _check(builder, SCHEDULE_SAVE, '10b50446fcf7e6fb012801d1f9f73aff')
    target = SimpleNamespace(BASE=builder.image.base, SPAN=len(builder.image.data),
                             ADV_RAM=STATE, WR=sensor.WRITE, RD=sensor.READ,
                             CUSTOM_READBACK=24, SMOOTHING_STATE=STATE + SMOOTHING,
                             SNAPSHOT_ADDRESS=SNAPSHOT, SENSOR_MODE=SENSOR_MODE,
                             SENSOR_VARIANT=0x2300F380,
                             SENSOR_CPI_X=0x2300E056, SENSOR_CPI_Y=0x2300E054,
                             REPORT_TIMER=TIMER, REPORT_DIVIDER=DIVIDER, TICKS_PER_MS=TICKS,
                             NATIVE_CLOCK_READY=TIMER_READY, RADIO_STATE=RADIO_STATE,
                             flash_source=sensor.flash_source)
    load, save, validate = _persistence(builder, target)
    init = builder.code('orcus_queue_init', [
        'push {r4,lr}', 'mov r4,r0', *A.call(0x0E0745BC, target=target), 'cmp r4,#2', 'bne done',
        *A.addr('r0', STATE), 'movs r1,#0',
        *[f'str r1,[r0,#{offset}]' for offset in range(0, STATE_BYTES, 4)],
        'movs r1,#1', 'strb r1,[r0,#48]',
        *A.call(load, target=target),
        'done:', 'pop {r4,pc}',
    ])
    builder.bl(0x0E0805EA, init, 'initialize ORCUS session state before radio startup')
    _fps(builder, target)
    configure_lock = _lock(builder, target)
    _configure(builder, configure_lock, save, validate, target)
    motion.install(builder, MOTION_STATE)
    from .mouse_abs import install as install_abs
    install_abs(builder, target)
