"""Build and verify the ORCUS 0.0.1.9 three-image offline candidate."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from superlamzu.common import Builder
from superlamzu.hexfile import Image

from . import target as T
from .inspect import inspect_image

OUTPUT = T.WORKSPACE / 'build' / 'orcus' / 'super'
FILENAMES = {
    'mouse': f'ORCUS_MOUSE_{T.RELEASE}_0.0.1.9.hex',
    'receiver_cpuapp': 'CRYSTAL_8K_CPUAPP_STOCK_0.0.1.9.hex',
    'receiver_cpurad': 'CRYSTAL_8K_CPURAD_PREVIEW_0.0.1.9.hex',
}
MANIFEST = f'ORCUS_0.0.1.9_{T.RELEASE}.json'


def _candidate():
    from . import advanced_checks, mouse, receiver, receiver_abs, sensor

    builders = {}
    protected_sources = tuple(image.path for image in T.IMAGES.values())
    for role, facts in T.IMAGES.items():
        inspect_image(role)
        identity = SimpleNamespace(
            NAME=f'{T.NAME} {role}', STOCK=facts.path, BASE=facts.base,
            SP=facts.initial_sp, RESET=facts.reset_vector, SPAN=facts.span,
            flash_source={'mouse': sensor.flash_source, 'receiver_cpurad': receiver.flash_source}.get(
                role, lambda address: address),
            PROTECTED_SOURCES=protected_sources,
        )
        builders[role] = Builder(facts.path, target=identity)

    mouse_builder, radio = builders['mouse'], builders['receiver_cpurad']
    recipes = sensor.install(mouse_builder)
    mouse.install(mouse_builder)
    receiver.install(radio)
    receiver_abs.install(radio)
    checks = {
        'mouse': sensor.verify(mouse_builder),
        'advanced': advanced_checks.verify(mouse_builder, radio),
        'receiver_cpurad': receiver.verify(radio),
        'receiver_cpuapp': {'stock_unchanged': True},
    }
    report = dict(device=T.NAME, stock_version=T.VERSION, profile=T.RELEASE,
                  features={'mouse': ['downshift B', 'sensor recipe compression',
                                      'ABS', 'native 1 MHz LOCK at 1/2/4 kHz with legacy fallback',
                                      'thread/direct wireless motion path', 'four-parameter profile debounce',
                                      'FPS presets/custom',
                                      'stock/reduced smoothing', 'SPI snapshot', 'idle tracking',
                                      'advanced settings save and readback'],
                            'receiver_cpurad': ['USB SOF IRQ capture', 'ABS decoding'],
                            'receiver_cpuapp': ['stock'],
                            'host': ['target-specific named configuration presets']},
                  mouse_recipes=recipes, verification=checks, settings='session with explicit save',
                  full_super=T.SUPER_ADAPTED, hardware_validated=False, flash_available=False)
    return builders, report


def _verify_files(directory, builders, report):
    artifacts = {}
    for role, builder in builders.items():
        path = directory / FILENAMES[role]
        image = Image(path)
        expected = builder.image.mem | builder.changes
        if image.mem != expected or image.entry != builder.image.entry:
            raise ValueError(f'{role}: HEX differs from the verified sparse build')
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if role == 'receiver_cpuapp' and digest != T.IMAGES[role].sha256:
            raise ValueError('receiver CPUAPP must match the original HEX byte for byte')
        artifacts[role] = dict(file=path.name, sha256=digest, changed_bytes=len(builder.changes),
                               stock_sha256=T.IMAGES[role].sha256)
    return dict(report, artifacts=artifacts)


def build(directory=OUTPUT):
    directory = Path(directory).resolve()
    for protected in (T.FIRMWARE, T.WORKSPACE / 'backups'):
        if directory.is_relative_to(protected.resolve()):
            raise ValueError('ORCUS output must be outside original firmware and backups')
    builders, report = _candidate()
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        staging = Path(staging)
        for role, builder in builders.items():
            builder.write(staging / FILENAMES[role])
        report = _verify_files(staging, builders, report)
        (staging / MANIFEST).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        for name in (*FILENAMES.values(), MANIFEST):
            os.replace(staging / name, directory / name)
    return dict(report, output_directory=str(directory))


def verify(directory=OUTPUT):
    directory = Path(directory).resolve()
    builders, report = _candidate()
    report = _verify_files(directory, builders, report)
    manifest = json.loads((directory / MANIFEST).read_text(encoding='utf-8'))
    if manifest != report:
        raise ValueError('ORCUS build manifest differs from the verified artifacts')
    return dict(report, output_directory=str(directory))


def main(command, argv):
    parser = argparse.ArgumentParser(prog=f'python -m ORCUS {command}', description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT, help='paired firmware directory')
    args = parser.parse_args(argv)
    try:
        report = (build if command == 'patch' else verify)(args.output_dir)
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0
