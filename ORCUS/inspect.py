"""Read-only ORCUS stock HEX verification."""
import argparse
import hashlib
import json
import sys

from superlamzu.hexfile import Image

from . import target as T


def inspect_image(role):
    """Verify one archived HEX against the recorded stock-baseline facts."""
    if role not in T.IMAGES:
        raise ValueError(f'unknown image role {role!r}; choose from {sorted(T.IMAGES)}')
    facts = T.IMAGES[role]
    path = facts.path
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != facts.sha256 or len(raw) != facts.size:
        raise ValueError(f'{role}: archived HEX fingerprint changed; refusing to use it')
    image = Image(path)
    observed = dict(base=image.base, end=image.end, span=image.end - image.base,
                    defined_bytes=len(image.mem),
                    gap_bytes=image.end - image.base - len(image.mem),
                    initial_sp=image.u32(image.base),
                    reset_vector=image.u32(image.base + 4), entry=image.entry)
    expected = dict(base=facts.base, end=facts.end, span=facts.span,
                    defined_bytes=facts.defined_bytes, gap_bytes=facts.gap_bytes,
                    initial_sp=facts.initial_sp, reset_vector=facts.reset_vector,
                    entry=facts.entry)
    if observed != expected:
        raise ValueError(f'{role}: parsed image differs from recorded facts: {observed} != {expected}')
    return dict(role=role, path=str(path.resolve()), sha256=digest, size=len(raw),
                base=hex(image.base), end=hex(image.end), span=observed['span'],
                defined_bytes=observed['defined_bytes'], gap_bytes=observed['gap_bytes'],
                initial_sp=hex(observed['initial_sp']),
                reset_vector=hex(observed['reset_vector']),
                entry=hex(observed['entry']), verified=True)


def inventory():
    """Full offline inventory of the registered stock firmware."""
    return dict(device=T.NAME, version=T.VERSION, platform=T.PLATFORM,
                updater_chip_id=T.UPDATER_CHIP_ID,
                vid=hex(T.VID),
                mouse_pid=dict(app=hex(T.MOUSE_APP_PID), bootloader=hex(T.MOUSE_BL_PID)),
                receiver_pid=dict(app=hex(T.RECEIVER_APP_PID), bootloader=hex(T.RECEIVER_BL_PID)),
                images={role: inspect_image(role) for role in T.IMAGES},
                super_adapted=T.SUPER_ADAPTED, preview_available=True, support_status=T.SUPPORT_STATUS,
                safety=T.SAFETY_NOTE,
                bootloader_protocol_verified=False,
                flash_available=False)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m ORCUS inspect', description=__doc__)
    ap.add_argument('--role', choices=sorted(T.IMAGES), help='inspect one image only')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        report = (inspect_image(a.role) if a.role else inventory())
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(report, indent=2))
    elif a.role:
        print(f"{report['role']}: {report['path']}\n"
              f"  {report['base']}..{report['end']} ({report['span']} bytes, "
              f"{report['gap_bytes']} undefined)\n"
              f"  SP {report['initial_sp']}, RESET {report['reset_vector']}, "
              f"SHA256 {report['sha256']}\n  verified: yes")
    else:
        for role, info in report['images'].items():
            print(f"{role:16s} {info['base']}..{info['end']}  "
                  f"{info['span']:>7d} bytes  sha256 {info['sha256'][:12]}...")
        print(f"\n{T.NAME}\n{T.SUPPORT_STATUS}\n{T.SAFETY_NOTE}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
