"""Verified stock inputs for the ORCUS / Crystal 8K 0.0.1.9 offline build."""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
STOCK_DIRECTORY = WORKSPACE / 'firmware' / 'ORCUS'
FIRMWARE = WORKSPACE / 'firmware'

NAME = 'LAMZU ORCUS H20 8K / Crystal 8K Receiver 54H20 0.0.1.9'
VERSION = '0.0.1.9'
RELEASE = 'SUPER-RC1'
UPDATER_CHIP_ID = '00052840'
PLATFORM = '54H20, dual core (CPUAPP + CPURAD)'
VID = 0x37B0
MOUSE_APP_PID, MOUSE_BL_PID = 0x0042, 0x0043
RECEIVER_APP_PID, RECEIVER_BL_PID = 0x0036, 0x0037
REPORT_ID = 0
PROGRAM_DATA_SIZE = 32
MAX_FEATURE_REPORT_LENGTH = 65

SUPER_ADAPTED = True
SUPPORT_STATUS = ('SUPER RC1: native LOCK, motion path, debounce, FPS, ABS and receiver SOF; '
                  'Windows installers available; single-device hardware validation done '
                  'except end-to-end latency testing')
SAFETY_NOTE = ('Do not run THORN V2 / MAYA flashers on ORCUS hardware; '
               'their bundled firmware and PIDs belong to other devices.')


@dataclass(frozen=True)
class ImageFacts:
    role: str
    filename: str
    sha256: str
    size: int
    base: int
    end: int
    span: int
    defined_bytes: int
    gap_bytes: int
    initial_sp: int
    reset_vector: int
    entry: int

    @property
    def path(self):
        folder = 'mouse' if self.role == 'mouse' else 'receiver'
        return STOCK_DIRECTORY / folder / self.filename


IMAGES = {
    'mouse': ImageFacts(
        role='mouse',
        filename='DM198_8K_Mouse_54H20_capurad_code_v0.0.1.9_20261018.hex',
        sha256='a79c4593c4ba882f5119e69f28aeb5789821b66d2359c0ffce1cfc85624ad7ed',
        size=494603, base=0x0E067000, end=0x0E091EA4, span=175780,
        defined_bytes=175770, gap_bytes=10,
        initial_sp=0x2301B9E0, reset_vector=0x0E075651, entry=235361873),
    'receiver_cpuapp': ImageFacts(
        role='receiver_cpuapp',
        filename='DM198_8K_Dongle_54H20_capuapp_code_v0.0.1.9_20261018.hex',
        sha256='d4745dbdb5012d638a963428730ee2d0ebb26ad59096d44a9236c1c89eb63cf1',
        size=121267, base=0x0E03A800, end=0x0E045044, span=43076,
        defined_bytes=43056, gap_bytes=20,
        initial_sp=0x2F043230, reset_vector=0x0E03CD35, entry=235130165),
    'receiver_cpurad': ImageFacts(
        role='receiver_cpurad',
        filename='DM198_8K_Dongle_54H20_capurad_code_v0.0.1.9_20261018.hex',
        sha256='3c78ed550e27544dda29ad9ac573768f2088fd6fc899fa7114a72496266bf4d3',
        size=263337, base=0x0E0B1000, end=0x0E0C7D84, span=93572,
        defined_bytes=93564, gap_bytes=8,
        initial_sp=0x230130C0, reset_vector=0x0E0B5585, entry=235623813),
}

# Same-platform reference used only by the offline relocation analysis.
REFERENCE = {
    'mouse': FIRMWARE / 'LAMZU_Thorn_V2_8K_Mouse_radcode_54H20_v00.00.01.16_20260731.hex',
    'receiver_cpuapp': FIRMWARE / 'LAMZU_Thorn_Dongle_capuapp_code_V2_v0.0.1.16_20260730.hex',
    'receiver_cpurad': FIRMWARE / 'LAMZU_Thorn_Dongle_capurad_code_V2_v0.0.1.16_20260730.hex',
}
REFERENCE_VERSION = '0.0.1.16'
REFERENCE_PATCH_MODULES = {
    'mouse': WORKSPACE / 'superlamzu' / 'target.py',
    'receiver_cpurad': WORKSPACE / 'superlamzu' / 'receiver.py',
}
