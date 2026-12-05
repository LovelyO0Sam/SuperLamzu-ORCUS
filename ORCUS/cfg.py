"""Configure the wired ORCUS app firmware's SLZ1 session features."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from superlamzu import cfg, config_registry as registry

from . import target as T

PRESET_FIELDS = ('debounce', 'fps', 'lock', 'lock-lead', 'tracking', 'path', 'abs', 'smoothing')
PRESET_DIRECTORY = Path(os.environ.get('SUPERLAMZU_PRESETS', T.WORKSPACE / '.panel' / 'presets')) / 'orcus'


def _print(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _write_preset(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        pending.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(pending, path)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m ORCUS cfg', description=__doc__)
    parser.add_argument('--node', help='HID path from cfg list')
    parser.add_argument('--profile', type=int, choices=(1, 2, 3), metavar='1..3', help='profile for debounce')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('list', 'caps', 'fps-list', 'fps-status', 'fps-custom-status', 'lock-status',
                 'smoothing-status', 'sensor-snapshot', 'sensor-snapshot-status', 'tracking-status',
                 'save-advanced', 'saved-advanced', 'debounce-status'):
        commands.add_parser(name)
    commands.add_parser('fps-set').add_argument('preset', type=int)
    commands.add_parser('fps-custom').add_argument('values', type=int, nargs=3,
                                                  metavar=('UNIT', 'SLOW', 'FAST'))
    lock = commands.add_parser('lock-set')
    lock.add_argument('enabled', choices=('on', 'off'))
    lock.add_argument('lead', type=int, nargs='?', default=0)
    commands.add_parser('abs').add_argument('enabled', nargs='?', choices=('on', 'off'))
    commands.add_parser('smoothing-set').add_argument('mode', choices=('stock', 'reduced'))
    commands.add_parser('tracking-set').add_argument('enabled', choices=('on', 'off'))
    commands.add_parser('path').add_argument('mode', nargs='?', choices=('thread', 'direct'))
    commands.add_parser('debounce-set').add_argument('values', type=int, nargs=4,
                                                     metavar=('PRE', 'POST', 'PLOCK', 'RELOCK'))
    preset = commands.add_parser('preset')
    preset_commands = preset.add_subparsers(dest='action', required=True)
    preset_commands.add_parser('list')
    for action in ('save', 'show', 'load', 'delete'):
        sub = preset_commands.add_parser(action)
        sub.add_argument('name')
        if action == 'load':
            sub.add_argument('--dry-run', action='store_true')
            sub.add_argument('--save', action='store_true', help='persist the applied advanced settings')
    args = parser.parse_args(argv)
    try:
        document = None
        path = None
        if args.command == 'preset':
            if args.action == 'list':
                _print(sorted(path.stem for path in PRESET_DIRECTORY.glob('*.json')))
                return 0
            if args.action == 'save':
                path = registry.preset_path(args.name, directory=PRESET_DIRECTORY, must_exist=False)
            else:
                document = registry.load_preset(args.name, target=T.NAME, directory=PRESET_DIRECTORY)
                if args.action == 'show':
                    _print(document)
                    return 0
                if args.action == 'delete':
                    registry.preset_path(args.name, directory=PRESET_DIRECTORY).unlink()
                    return 0
        nodes = cfg.hid.find_nodes(T.VID, T.MOUSE_APP_PID)
        if args.command == 'list':
            for node in nodes:
                print(node.describe())
            if not nodes:
                print(f'No wired ORCUS APP interface ({T.VID:04X}:{T.MOUSE_APP_PID:04X})')
            return 0
        if args.node:
            nodes = [node for node in nodes if node.path == args.node]
        else:
            # Hardware enumeration exposes three vendor collections. Only
            # interface 2 answers the 65-byte config feature report.
            nodes = [node for node in nodes if node.exact or
                     (node.iface, node.usage_page, node.usage) == ('2', 0xFFFF, 0)]
        if not nodes:
            raise cfg.CfgError(f'Connect the ORCUS mouse by USB ({T.VID:04X}:{T.MOUSE_APP_PID:04X})')
        device = cfg.hid.open_node(cfg.hid.pick_config_node(nodes))
        try:
            mouse = cfg.Mouse(cfg.Link(device, .02, False), 0, profile=args.profile)
            if args.command == 'preset':
                if args.action == 'save':
                    document = registry.make_preset(mouse, path.stem, target=T.NAME, fields=PRESET_FIELDS)
                    if 'debounce' in document['settings']:
                        document['debounce_profile'] = mouse.profile
                    _write_preset(path, document)
                    _print(dict(path=str(path)))
                    return 0
                if 'debounce' in document['settings'] and args.profile is None:
                    mouse = cfg.Mouse(mouse.l, 0, profile=cfg.profile_number(document.get('debounce_profile')))
                result = registry.do_apply(mouse, document, target=T.NAME, fields=PRESET_FIELDS,
                                           dry_run=args.dry_run, save=args.save)
                _print(result)
                return 0 if result['complete'] else 1
            actions = {
                'caps': mouse.capabilities,
                'fps-list': mouse.fps_presets,
                'fps-status': mouse.fps_status,
                'fps-set': lambda: mouse.fps_set(args.preset),
                'fps-custom': lambda: mouse.fps_custom_set(dict(zip(('unit', 'slow', 'fast'), args.values))),
                'fps-custom-status': mouse.fps_custom_status,
                'lock-status': mouse.lock_status,
                'lock-set': lambda: mouse.set_lock(args.enabled, args.lead),
                'abs': lambda: mouse.abs_motion(args.enabled),
                'smoothing-status': mouse.smoothing_status,
                'smoothing-set': lambda: mouse.smoothing_set(args.mode),
                'sensor-snapshot': mouse.sensor_snapshot,
                'sensor-snapshot-status': mouse.sensor_snapshot_status,
                'tracking-status': mouse.tracking_status,
                'tracking-set': lambda: mouse.tracking_set(args.enabled),
                'save-advanced': mouse.save_advanced,
                'saved-advanced': mouse.saved_advanced,
                'debounce-status': mouse.click_debounce,
                'debounce-set': lambda: dict(zip(cfg.abi.DB_NAMES, mouse.set_debounce(args.values))),
                'path': lambda: mouse.motion_path(args.mode),
            }
            _print(actions[args.command]())
        finally:
            device.close()
    except cfg.Unsupported as exc:
        print(f'unsupported: {exc}', file=sys.stderr)
        return 3
    except (cfg.CfgError, cfg.hid.HidOpenError, OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    return 0
