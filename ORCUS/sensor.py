"""DM198 mouse startup and sensor recipes for stock 0.0.1.9."""
from functools import partial
from types import SimpleNamespace

from superlamzu.emulation import Arm, MemoryLayout, sensor_run
from superlamzu.patch import compress_recipes
from superlamzu.verify import patched_image, recipe_abi

WRITE, READ = 0x0E06DABC, 0x0E06DB2C
WRITE_VENEER, READ_VENEER = 0x0E08F2D0, 0x0E08F2D8
COPY_STARTUP = 0x0E07E5D8
COPIES = ((0x0E08A570, 0x23001C58, 0x4D88), (0x0E08F2F8, 0x230069E0, 0x2B98))
LAYOUT = MemoryLayout(
    ram_regions=((0x23000000, 0x40000),),
    stack=0x23030000, stop=0x2303F000, copies=COPIES,
    site_exclusions=((WRITE_VENEER, READ_VENEER + 8), (0x230069B8, 0x230069C8)),
)

RECIPES = SimpleNamespace(
    WR=WRITE, RD=READ,
    FLASH_RECIPES=(0x0E085ECE, 0x0E086326, 0x0E08677E, 0x0E086BD6,
                   0x0E08702E, 0x0E087486, 0x0E0878E2),
    RECIPE_SIZES=(0x458, 0x458, 0x458, 0x458, 0x458, 0x45C, 0x45C),
)
STARTUP = 0x0E087D96
DISPATCH = 0x23004EAC


def flash_source(address):
    for source, destination, size in COPIES:
        if destination <= address < destination + size:
            return source + address - destination
    return address


RECIPE_DOWNSHIFT = (0x0E085EF0, 0x0E086348, 0x0E0867A0, 0x0E086BF8,
                    0x0E087050, 0x0E0874C4, 0x0E087904)

# Page 5 select, register 0x43, then the 0x44 write. The copied dispatcher
# uses the Flash veneers above and has shared tails for multiple modes.
DOWNSHIFT = {
    0x0E087E30: '05217f20e5f74afe64214320e5f746fe04214420e5f742fe',
    0x0E08D806: '05217f2001f069fd6421432001f065fd0521442001f061fd',
    0x0E08DCB2: '05217f2001f013fb6421432001f00ffb0421442001f00bfb',
    0x0E08E0B2: '05217f2001f013f96421432001f00ff90421442001f00bf9',
    0x0E08E4EE: '05217f2000f0f5fe6421432000f0f1fe0521442000f0edfe',
    0x0E08E946: '05217f2000f0c9fc6421432000f0c5fc0421442000f0c1fc',
    0x0E08ED70: '05217f2000f0b4fa6421432000f0b0fa0421442000f0acfa',
}


def run(image, entry, wr=WRITE, rd=READ, rd_value=0xA5, args=()):
    return sensor_run(image, entry, wr, rd,
                      rd_value, args=args, mapped=True, layout=LAYOUT)


def install(builder):
    expected = bytes.fromhex(
        '0848094a08b5121a084906f044ff0848084a0949121a06f03effbde8084000f065ba'
        '00bfe069002378950023f8f2080e581c0023e069002370a5080e')
    if builder.image.get(COPY_STARTUP, len(expected)) != expected:
        raise ValueError('ORCUS mouse RAM copy routine changed')
    if builder.image.get(WRITE_VENEER, 16) != bytes.fromhex('5ff800f0bdda060e5ff800f05dc1060e'):
        raise ValueError('ORCUS mouse SPI veneers changed')
    result = compress_recipes(builder, target=RECIPES, runner=run)
    for address, original in DOWNSHIFT.items():
        original = bytes.fromhex(original)
        if builder.image.get(address - 16, len(original)) != original:
            raise ValueError(f'ORCUS mouse SPI instruction changed at {address:#x}')
        builder.edit(address, bytes([original[16] | 0x40]), 'sensor downshift B')
    return result


def verify(builder):
    patched = patched_image(builder)
    entries = [(address, ()) for address in (*RECIPES.FLASH_RECIPES, STARTUP)]
    entries += [(DISPATCH, (mode, variant)) for mode in range(1, 9) for variant in range(1, 4)]
    seen = set()
    cases = 0
    for entry, args in entries:
        for read_value in (0, 0xA5, 0xFF):
            before = run(builder.image, entry, rd_value=read_value, args=args)
            after = run(patched, entry, rd_value=read_value, args=args)
            expected = []
            for event in before:
                op, page, reg, value = (event[key] for key in ('op', 'page', 'reg', 'value'))
                if (op, page, reg) == ('write', 5, 0x44):
                    seen.add(flash_source(int(event['site'], 16) - 4))
                    value |= 0x40
                expected.append((op, page, reg, value))
            actual = [tuple(event[k] for k in ('op', 'page', 'reg', 'value')) for event in after]
            if actual != expected:
                raise ValueError(f'ORCUS mouse SPI trace differs at {entry:#x}, args={args}')
            cases += 1
    if seen != {*DOWNSHIFT, *RECIPE_DOWNSHIFT}:
        raise ValueError('ORCUS mouse SPI checks missed a downshift site')
    abi_cases = recipe_abi(builder, target=RECIPES, open_arm=partial(Arm, layout=LAYOUT))
    return dict(spi_cases=cases, recipe_abi_cases=abi_cases, downshift_sites=len(seen))
