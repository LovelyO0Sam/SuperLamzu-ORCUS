"""Repack the two registered Windows updaters with verified ORCUS firmware."""
import argparse
import configparser
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from zlib import crc32

from . import build, target as T

OUTPUT = T.WORKSPACE / 'build' / 'orcus' / 'windows-super'
SOURCE_DIRECTORY = Path('D:/Orcus')
SFX_MAGIC = bytes.fromhex('377abcaf271c')
SFX_CONFIG_START = b';!@Install@!UTF-8!'
SFX_START_COMMAND = b'RunProgram="\\"FirmwareUpdate.exe\\""'
UPDATER = 'FirmwareUpdate.exe'
PAYLOAD = 'XVI.zip'
PAYLOAD_PASSWORD = b'@@88$$'
CONFIG = 'Config.ini'
SUPPORT_FILES = (CONFIG, 'SnxHidLib.DLL', 'log4net.config', 'logo.ico')
UPDATER_HASH = '6d6cc5e96d93cdef089e309539ddff0bac6ea64b023498ddaabd4fe3f24564e7'
PACKAGES = {
    'receiver': {
        'stock_sha256': '7df3f49778a5bc0a0290b6686222636931570a3a5c85e0bfd246d40ff10f8a93',
        'app': T.RECEIVER_APP_PID,
        'bootloader': T.RECEIVER_BL_PID,
        'roles': ('receiver_cpuapp', 'receiver_cpurad'),
        'name': f'01-SuperLamzu-Crystal-8K-Receiver-0.0.1.9-{T.RELEASE}.exe',
        'title': 'SuperLamzu Crystal 8K Receiver SUPER RC1',
    },
    'mouse': {
        'stock_sha256': 'bb2116c25eef415b22a2e9c5104b26c71b52c637d8933ae74a3f81c4a525059c',
        'app': T.MOUSE_APP_PID,
        'bootloader': T.MOUSE_BL_PID,
        'roles': ('mouse',),
        'name': f'02-SuperLamzu-ORCUS-H20-8K-Mouse-0.0.1.9-{T.RELEASE}.exe',
        'title': 'SuperLamzu ORCUS H20 8K Mouse SUPER RC1',
    },
}


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _run(seven_zip, *args, cwd):
    result = subprocess.run([str(seven_zip), *args], capture_output=True, cwd=cwd,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        message = (result.stderr or result.stdout).decode(errors='replace').strip()
        raise ValueError(f'7-Zip {args[0]} failed: {message}')
    return result.stdout


def _sfx_prefix(data):
    offset = data.find(SFX_MAGIC)
    if offset < 0 or len(data) < offset + 32:
        raise ValueError('cannot locate the original 7-Zip archive')
    start_crc, next_offset, next_size, next_crc = struct.unpack_from('<IQQI', data, offset + 8)
    start = offset + 32 + next_offset
    if (crc32(data[offset + 12:offset + 32]) != start_crc or start + next_size != len(data)
            or crc32(data[start:]) != next_crc):
        raise ValueError('invalid 7-Zip archive header or trailing bytes')
    prefix = data[:offset]
    settings = prefix[prefix.index(SFX_CONFIG_START):]
    if SFX_START_COMMAND not in settings or b';!@InstallEnd@!' not in settings:
        raise ValueError('unexpected official SFX launch configuration')
    return prefix


def _payload(raw, names):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) != len(names) or set(archive.namelist()) != names:
            raise ValueError('firmware archive has unexpected or duplicate members')
        return {name: archive.read(name, pwd=PAYLOAD_PASSWORD) for name in names}


def _config(raw, spec, *, manual):
    config = configparser.ConfigParser(interpolation=None, strict=True)
    config.read_string(raw.decode('ascii'))
    nordic, debug = config['Nordic'], config['Debug']
    wanted_pids = {'OldPID': spec['bootloader'], 'BLPID': spec['bootloader'], 'NewPID': spec['app']}
    firmware = [nordic['FWFile'], nordic['FWFile2']]
    expected = [T.IMAGES[role].filename for role in spec['roles']]
    if (config['FWUpdater']['Type'] != 'Nordic' or nordic['ChipName'] != T.UPDATER_CHIP_ID
            or nordic['FwVersion'] != '00.00.01.09'
            or any(int(nordic[k], 16) != T.VID for k in ('OldVID', 'BLVID', 'NewVID'))
            or any(int(nordic[k], 16) != v for k, v in wanted_pids.items())
            or any(nordic[k] for k in ('OldPIDExtra', 'NewPIDExtra', 'FWFile3', 'FWFile4',
                                       'FWFileGX8002_1', 'FWFileGX8002_2'))
            or firmware != expected + [''] * (2 - len(expected))
            or int(debug['ReportID']) != T.REPORT_ID
            or int(debug['ProgramDataSize']) != T.PROGRAM_DATA_SIZE
            or int(debug['ProgramDataSize2']) != T.PROGRAM_DATA_SIZE
            or int(debug['MaxFeatureReportLength']) != T.MAX_FEATURE_REPORT_LENGTH
            or int(debug['MaxFeatureReportLength2']) != T.MAX_FEATURE_REPORT_LENGTH
            or debug['H20_OneMCUMultiHexNoExitBL'] != '1'
            or debug['ATEEnable'] != '0' or debug['IsFactoryProduceMode'] != ('0' if manual else '1')):
        raise ValueError('unexpected updater identity, firmware slots or flash configuration')
    if manual and config['App']['Title'] != spec['title']:
        raise ValueError('unexpected preview updater title')


def _manual_config(original, spec):
    _config(original, spec, manual=False)
    raw, titles = re.subn(rb'(?m)^Title[^\r\n]*', ('Title =' + spec['title']).encode('ascii'), original)
    raw, switches = re.subn(rb'(?m)^IsFactoryProduceMode =1(?=\r?$)', b'IsFactoryProduceMode =0', raw)
    if (titles, switches) != (1, 1):
        raise ValueError('could not switch the factory updater to explicit Update mode')
    _config(raw, spec, manual=True)
    return raw


def _package(source, prefix, spec, preview, report, seven_zip, staging):
    names = {*SUPPORT_FILES, *(T.IMAGES[role].filename for role in spec['roles'])}
    official_updater = _run(seven_zip, 'x', '-so', str(source), UPDATER, cwd=staging)
    if _sha256(official_updater) != UPDATER_HASH:
        raise ValueError('official updater executable does not match the registered Windows binary')
    stock_zip = _run(seven_zip, 'x', '-so', str(source), PAYLOAD, cwd=staging)
    files = _payload(stock_zip, names)
    for role in spec['roles']:
        fact = T.IMAGES[role]
        if _sha256(files[fact.filename]) != fact.sha256:
            raise ValueError(f'{role}: official package differs from the registered stock HEX')
        artifact = report['artifacts'][role]
        data = (preview / artifact['file']).read_bytes()
        if _sha256(data) != artifact['sha256']:
            raise ValueError(f'{role}: preview artifact changed after verification')
        files[fact.filename] = data
    files[CONFIG] = _manual_config(files[CONFIG], spec)

    with tempfile.TemporaryDirectory(dir=staging) as package_dir:
        package_dir = Path(package_dir)
        for name, payload in files.items():
            (package_dir / name).write_bytes(payload)
        (package_dir / UPDATER).write_bytes(official_updater)
        _run(seven_zip, 'a', '-tzip', '-mx=7', '-mem=ZipCrypto',
             '-p' + PAYLOAD_PASSWORD.decode('ascii'), PAYLOAD, *sorted(files), cwd=package_dir)
        _run(seven_zip, 'a', '-t7z', '-mx=7', 'package.7z', UPDATER, PAYLOAD, cwd=package_dir)
        destination = staging / spec['name']
        destination.write_bytes(prefix + (package_dir / 'package.7z').read_bytes())

    _run(seven_zip, 't', str(destination), cwd=staging)
    if (_sfx_prefix(destination.read_bytes()) != prefix
            or _run(seven_zip, 'x', '-so', str(destination), UPDATER, cwd=staging) != official_updater):
        raise ValueError('repacked updater changed the original launcher or signed executable')
    packed = _run(seven_zip, 'x', '-so', str(destination), PAYLOAD, cwd=staging)
    if _payload(packed, names) != files:
        raise ValueError('repacked installer failed its embedded firmware round-trip')
    return {
        'file': destination.name,
        'sha256': _sha256(destination.read_bytes()),
        'original': source.name,
        'original_sha256': spec['stock_sha256'],
        'app_usb_id': f'{T.VID:04X}:{spec["app"]:04X}',
        'bootloader_usb_id': f'{T.VID:04X}:{spec["bootloader"]:04X}',
        'images_in_order': list(spec['roles']),
    }


def package(source_directory, preview, directory, seven_zip):
    source_directory, preview, directory = (Path(p).resolve() for p in (source_directory, preview, directory))
    protected = (source_directory, preview, T.FIRMWARE, T.WORKSPACE / 'backups')
    if any(directory.is_relative_to(path.resolve()) for path in protected):
        raise ValueError('installer output must be outside stock packages, preview inputs and backups')
    verified = build.verify(preview)
    sources = {_sha256(p.read_bytes()): p for p in sorted(source_directory.glob('*.exe'))}
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        staging = Path(staging)
        results = {}
        for role, spec in PACKAGES.items():
            source = sources.get(spec['stock_sha256'])
            if source is None:
                raise ValueError(f'{role}: the matching original 0.0.1.9 updater was not found')
            results[role] = _package(source, _sfx_prefix(source.read_bytes()), spec,
                                     preview, verified, seven_zip, staging)
        report = dict(device=T.NAME, stock_version=T.VERSION, release=T.RELEASE, update_mode='explicit Update button',
                      hardware_flash_tested=False, vendor_updater_sha256=UPDATER_HASH,
                      installers=results, firmware=verified['artifacts'],
                      offline_verification=verified['verification'])
        readme = T.ROOT / 'windows-flashing.md'
        shutil.copyfile(readme, staging / '刷写说明.md')
        (staging / 'installers.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        for name in (*(spec['name'] for spec in PACKAGES.values()), '刷写说明.md', 'installers.json'):
            os.replace(staging / name, directory / name)
    return dict(report, output_directory=str(directory))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m ORCUS package', description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=SOURCE_DIRECTORY)
    parser.add_argument('--firmware-dir', '--preview-dir', dest='preview_dir', type=Path, default=build.OUTPUT)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--7zip', dest='seven_zip', type=Path)
    args = parser.parse_args(argv)
    seven_zip = args.seven_zip or shutil.which('7z') or Path('C:/Program Files/7-Zip/7z.exe')
    try:
        result = package(args.source_dir, args.preview_dir, args.output_dir, seven_zip)
    except (OSError, ValueError, KeyError, configparser.Error, zipfile.BadZipFile, RuntimeError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0
