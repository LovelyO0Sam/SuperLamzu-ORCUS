"""Use the stock done callback directly when its wireless queue is idle."""
from superlamzu.advanced import addr, call, tail
from superlamzu.motion import DIRECT, OWNER


TRANSPORT = 0x2300E70C
QUEUE = 0x2300DE70
CALLBACK, SAMPLE = 0x2300DF70, 0x2300E04E
NATIVE_CALLBACK = 0x0E072D64
POST_SITE, POST = 0x0E07EF34, 0x0E087D84
REPORT_SITE, REPORT = 0x0E06DD02, 0x0E072A7C
REPORT_OWNER = 0x40


def install(builder, state):
    for site, original in (
        (POST_SITE, '08f026ff'), (REPORT_SITE, '04f0bbfe'),
        (0x0E07EF20, '0e4b1b684bb1ff230d4c0193'),
        (0x0E07EF58, '4ee0002370df002370de0023'),
        (0x0E07EF64, '73b5084e084d094c4ff0ff334ff0ff32304601a9fef78cfa2b68002bf4d020469847f1e7'),
        (0x0E07F206, '082304223049304806f0f5f9'),
        (0x0E07F2CC, '98de002370de0023'),
        (0x0E07D494, 'f7b50446084604f10807eff31186602181f31288bff36f8f216a0029'),
        (0x0E089FB0, '652d070e'),
    ):
        preimage = bytes.fromhex(original)
        if builder.image.get(site, len(preimage)) != preimage:
            raise ValueError(f'ORCUS motion preimage changed at {site:#x}')

    # The queue head is the done thread's wait node only while the thread has
    # completed its previous callback. The native producer owns SAMPLE until
    # this call returns. Snapshot it before running code that can reschedule.
    post = builder.code('orcus_motion_post', [
        'push {r0-r7,lr}', 'sub sp,#12', '.hword 0xf3ef,0x8610', 'cpsid i',
        *addr('r4', state), 'ldrb r5,[r4]', f'and r5,r5,#{DIRECT | OWNER | REPORT_OWNER}',
        f'cmp r5,#{DIRECT}', 'bne fallback', *addr('r5', TRANSPORT),
        'ldrb r5,[r5]', 'cmp r5,#1', 'bne fallback',
        'ldr r2,[r0,#32]', 'cmp r2,#0', 'bne fallback',
        'ldr r2,[r0]', 'cmp r2,#0', 'beq fallback', 'cmp r2,r0', 'beq fallback',
        *addr('r2', CALLBACK), 'ldr r3,[r2]', *addr('r2', NATIVE_CALLBACK | 1),
        'cmp r3,r2', 'bne fallback',
        *addr('r0', SAMPLE), 'ldrh r1,[r0]', 'ldrh r2,[r0,#2]', 'ldrh r5,[r0,#4]',
        'strh r1,[sp]', 'strh r2,[sp,#2]', 'strh r5,[sp,#4]',
        'ldrb r5,[r4]', f'orr r5,r5,#{OWNER}', 'strb r5,[r4]', '.hword 0xf386,0x8810',
        'mov r0,sp', 'blx r3', 'cpsid i', 'ldrb r5,[r4]', f'bic r5,r5,#{OWNER}',
        'strb r5,[r4]', '.hword 0xf386,0x8810', 'movs r0,#0',
        'add sp,#28', 'pop {r4-r7,pc}',
        'fallback:', '.hword 0xf386,0x8810', 'add sp,#12', 'pop.w {r0-r7,lr}', *tail(POST),
    ])
    report = builder.code('orcus_motion_report', [
        'push {r4,r5,r6,lr}', *addr('r4', state), '.hword 0xf3ef,0x8510', 'cpsid i',
        'ldrb r6,[r4]', f'tst r6,#{OWNER | REPORT_OWNER}', 'bne busy',
        f'orr r6,r6,#{REPORT_OWNER}', 'strb r6,[r4]', '.hword 0xf385,0x8810',
        *call(REPORT), 'cpsid i', 'ldrb r6,[r4]', f'bic r6,r6,#{REPORT_OWNER}', 'strb r6,[r4]',
        'busy:', '.hword 0xf385,0x8810', 'pop {r4,r5,r6,pc}',
    ])
    builder.bl(POST_SITE, post, 'direct wireless motion callback with stock thread fallback')
    builder.bl(REPORT_SITE, report, 'serialize direct motion and the stock report timer')
