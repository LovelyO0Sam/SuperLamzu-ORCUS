"""ORCUS offline inspection, candidate construction and verification."""
import importlib
import sys
from . import target as T


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print('Usage: python -m ORCUS {inspect|relocate|patch|verify|package|cfg} ...\n'
              '  inspect    verify the three archived stock HEX files (read-only)\n'
              '  relocate   offline THORN V2 -> ORCUS relocation study (read-only)\n'
              '  patch      build the ORCUS SUPER mouse and Crystal 8K receiver firmware\n'
              '  verify     check all three exported HEX files and the manifest\n'
              '  package    build two Windows installers from the original update packages\n'
              '  cfg        access SLZ1 settings on the wired ORCUS APP interface\n'
              f'{T.SUPPORT_STATUS}\n{T.SAFETY_NOTE}')
        return 0
    command, rest = argv[0], argv[1:]
    if command in ('patch', 'verify'):
        from .build import main as build_main
        return build_main(command, rest)
    if command not in ('inspect', 'relocate', 'package', 'cfg'):
        print(f'unknown command {command!r}; choose inspect, relocate, patch, verify, package or cfg',
              file=sys.stderr)
        return 2
    return importlib.import_module(f'ORCUS.{command}').main(rest)


if __name__ == '__main__':
    raise SystemExit(main())
