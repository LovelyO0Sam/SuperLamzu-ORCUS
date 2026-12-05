"""Offline relocation study: THORN V2 0.0.1.16 -> ORCUS 0.0.1.9.

Byte-level matching only. A candidate is a place where the stock bytes around
a THORN symbol also occur in ORCUS; it is NOT evidence that the function, hook
site, RAM variable or protocol is equivalent. Nothing here builds a patch.
"""
import argparse
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

from . import target as T

if str(T.WORKSPACE) not in sys.path:
    sys.path.insert(0, str(T.WORKSPACE))
from superlamzu.hexfile import Image  # noqa: E402


class Dense:
    def __init__(self, path):
        self.image = Image(Path(path))
        self.data = self.image.data

    def segment(self, address, limit=48):
        mem = self.image.mem
        out = bytearray()
        for a in range(address, min(address + limit, self.image.end)):
            if a not in mem:
                break
            out.append(mem[a])
        return bytes(out)

    def find_all(self, needle, alignment=2):
        hits, pos = [], 0
        while True:
            p = self.data.find(needle, pos)
            if p < 0:
                break
            if p % alignment == 0:
                hits.append(self.image.base + p)
            pos = p + 1
        return hits

    def word_hits(self, value):
        needle = struct.pack('<I', value)
        return self.data.count(needle)


def local_score(ref, new, old, candidate, width=64):
    same = total = 0
    for k in range(width):
        a, b = old + k, candidate + k
        if a in ref.image.mem and b in new.image.mem:
            total += 1
            same += ref.data[a - ref.image.base] == new.data[b - new.image.base]
    return same / total if total else 0.0


def flash_constants(paths):
    values = set()
    for path in paths:
        text = Path(path).read_text(encoding='utf-8')
        values.update(int(m.group(1), 16) for m in
                      re.finditer(r'0[xX](0[Ee][0-9A-Fa-f]{6})', text))
    return sorted(values)


def ram_constants(paths):
    values = set()
    for path in paths:
        text = Path(path).read_text(encoding='utf-8')
        values.update(int(m.group(1), 16) for m in
                      re.finditer(r'0[xX](230[0-9A-Fa-f]{5})', text))
    return sorted(values)


def preimages(paths):
    """Literal byte preimages used by the THORN checks, eight bytes or longer."""
    out = set()
    for path in paths:
        text = Path(path).read_text(encoding='utf-8')
        for call in re.findall(r'bytes\.fromhex\((.*?)\)', text, re.S):
            chunks = re.findall(r"['\"]([0-9A-Fa-f\s]*)['\"]", call)
            try:
                raw = bytes.fromhex(''.join(chunks))
            except ValueError:
                continue
            if len(raw) >= 8:
                out.add(raw)
    return sorted(out, key=len, reverse=True)


def relocate_flash(reference, target, constants):
    rows, status = [], Counter()
    for address in constants:
        if address not in reference.image.mem:
            status['outside_reference_image'] += 1
            continue
        candidates, used = [], None
        for width in (48, 24, 16, 12, 8):
            segment = reference.segment(address, width)
            if len(segment) < width:
                continue
            hits = target.find_all(segment)
            scored = [(h, round(score, 3)) for h in hits
                      if (score := local_score(reference, target, address, h)) >= 0.90]
            if scored:
                candidates, used = scored, width
                break
        if len(candidates) == 1:
            status['unique'] += 1
        elif candidates:
            status['ambiguous'] += 1
        else:
            status['missing'] += 1
        rows.append(dict(old=hex(address), matched_window=used,
                        candidates=[dict(address=hex(a), local_score=s,
                                         delta=hex(a - address))
                                    for a, s in candidates[:6]]))
    deltas = Counter(row['candidates'][0]['delta'] for row in rows
                     if len(row['candidates']) == 1)
    return dict(reference=reference.image.path.name, target=target.image.path.name,
                constants=len(constants), status=dict(status),
                dominant_deltas=deltas.most_common(8), rows=rows)


def analyze():
    report = dict(scope='offline byte-level relocation study; no semantic verification',
                  reference_version=T.REFERENCE_VERSION, target_version=T.VERSION,
                  warning='Candidates are not validated hook sites. Do not use them to build firmware.',
                  roles={}, block_similarity={})
    for role, module in T.REFERENCE_PATCH_MODULES.items():
        ref, new = Dense(T.REFERENCE[role]), Dense(T.IMAGES[role].path)
        report['roles'][role] = relocate_flash(ref, new, flash_constants([module]))
    # Long shared code blocks: how much of the reference survives verbatim.
    for role in T.IMAGES:
        ref, new = Dense(T.REFERENCE[role]), Dense(T.IMAGES[role].path)
        index = {}
        for i in range(0, len(new.data) - 32, 2):
            index.setdefault(new.data[i:i + 32], []).append(i)
        blocks = matches = unique = 0
        for i in range(0, len(ref.data) - 32, 16):
            blocks += 1
            hits = index.get(ref.data[i:i + 32])
            if hits:
                matches += 1
                unique += len(hits) == 1
        report['block_similarity'][role] = dict(sampled=blocks, matched=matches, unique=unique)
    # RAM layout drift: literal-pool words for THORN RAM symbols.
    modules = list(T.REFERENCE_PATCH_MODULES.values())
    ram = ram_constants(modules)
    mouse_ref, mouse_new = Dense(T.REFERENCE['mouse']), Dense(T.IMAGES['mouse'].path)
    words = [dict(address=hex(a), thorn_words=mouse_ref.word_hits(a),
                  orcus_words=mouse_new.word_hits(a)) for a in ram
             if mouse_ref.word_hits(a)]
    report['ram_words'] = dict(collected=len(ram), referenced_in_thorn=len(words),
                               still_present_in_orcus=sum(w['orcus_words'] > 0 for w in words))
    # Preimages: literal byte checks that could be reused verbatim.
    pimgs = preimages([T.WORKSPACE / 'superlamzu' / 'target.py',
                       T.WORKSPACE / 'superlamzu' / 'receiver.py'])
    present = sum(mouse_new.find_all(p) != [] for p in pimgs)
    report['preimages'] = dict(long_literals=len(pimgs), present_verbatim_in_orcus_mouse=present)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m ORCUS relocate', description=__doc__)
    ap.add_argument('--output', type=Path, help='also write the full JSON study here')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        report = analyze()
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    payload = json.dumps(report, indent=2) + '\n'
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(payload, encoding='utf-8')
    if a.json:
        print(payload, end='')
    else:
        for role, info in report['roles'].items():
            s = info['status']
            print(f"{role:16s} flash constants {info['constants']:>4}: "
                  f"unique {s.get('unique', 0)}, ambiguous {s.get('ambiguous', 0)}, "
                  f"missing {s.get('missing', 0)}, "
                  f"outside {s.get('outside_reference_image', 0)}")
        for role, b in report['block_similarity'].items():
            print(f"{role:16s} verbatim 32B blocks: {b['matched']}/{b['sampled']} "
                  f"matched ({b['unique']} unique)")
        print(f"RAM literal words still present: "
              f"{report['ram_words']['still_present_in_orcus']}/"
              f"{report['ram_words']['referenced_in_thorn']}; "
              f"long preimages verbatim: "
              f"{report['preimages']['present_verbatim_in_orcus_mouse']}/"
              f"{report['preimages']['long_literals']}")
        print(report['warning'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
