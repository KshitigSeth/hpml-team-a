"""Bounded native-state decoder and exact engine-float32 canonicalization."""
import math
import struct

FIELDS = ['buildProgress', 'capture', 'defID', 'health', 'id', 'los', 'maxHealth',
          'paralyze', 'position', 'queue', 'teamID']
LIMIT = 8 * 1024 * 1024


def canonical_engine(value):
    """Numbers become exact f32 bits; bools, strings, shapes and missing keys stay distinct."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        return struct.pack('<f', 0.0 if value == 0 else value)
    if isinstance(value, list):
        return [canonical_engine(v) for v in value]
    if isinstance(value, dict):
        return {k: canonical_engine(v) for k, v in value.items()}
    raise ValueError('Unsupported canonical observation type')


def _record(payload, endian):
    if len(payload) < 16:
        raise ValueError('Truncated native record header')
    nt, ni, nn, ns = struct.unpack_from(endian + '4I', payload)
    if 16 + nt + 4 * ni + 4 * nn + ns != len(payload):
        raise ValueError('Native arena lengths disagree')
    tokens = memoryview(payload)[16:16 + nt]
    integers = struct.unpack_from(endian + f'{ni}I', payload, 16 + nt)
    numbers = struct.unpack_from(endian + f'{nn}f', payload, 16 + nt + 4 * ni)
    strings = memoryview(payload)[16 + nt + 4 * ni + 4 * nn:]
    ti = ii = fi = si = 0

    def integer():
        nonlocal ii
        if ii >= ni:
            raise ValueError('Missing native integer')
        value = integers[ii];ii += 1
        return value

    def value(depth=0):
        nonlocal ti, fi, si
        if depth > 64 or ti >= nt:
            raise ValueError('Invalid native nesting or token count')
        tag = chr(tokens[ti]);ti += 1
        if tag == '0':return None
        if tag == 'T':return True
        if tag == 'F':return False
        if tag == 'N':
            if fi >= nn or not math.isfinite(numbers[fi]):
                raise ValueError('Missing or nonfinite native number')
            result = numbers[fi];fi += 1
            return result
        if tag == 'S':
            size = integer()
            if si + size > ns:
                raise ValueError('Native string exceeds its arena')
            result = strings[si:si + size].tobytes().decode('utf-8');si += size
            return result
        if tag in ('A', 'O'):
            count = integer()
            if count > nt - ti:
                raise ValueError('Impossible native collection count')
            if tag == 'A':return [value(depth + 1) for _ in range(count)]
            result = {}
            for _ in range(count):
                key = value(depth + 1)
                if not isinstance(key, str) or key in result:
                    raise ValueError('Invalid or duplicate native object key')
                result[key] = value(depth + 1)
            return result
        raise ValueError('Unknown native token')

    result = value()
    if (ti, ii, fi, si) != (nt, ni, nn, ns):
        raise ValueError('Unconsumed native arena data')
    return result


def _mask(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 2 ** len(FIELDS) or int(value) != value:
        raise ValueError('Invalid native field mask')
    return int(value)


def iter_native_states(stream, header):
    if (header.get('unit_fields') != FIELDS or header.get('observation_hz') != 30 or
            header.get('number_contract') != 'finite-engine-f32-null-nonfinite-positive-zero-v1'):
        raise ValueError('Unsupported native observation contract')
    try:endian = {'little': '<', 'big': '>'}[header['byte_order']]
    except KeyError:raise ValueError('Unsupported native byte order') from None
    caches, orders, previous, teams = {}, {}, None, None
    while prefix := stream.read(4):
        if len(prefix) != 4:
            raise ValueError('Truncated native record length')
        size, = struct.unpack(endian + 'I', prefix)
        if not 16 <= size <= LIMIT:
            raise ValueError('Native record exceeds bounds')
        payload = stream.read(size)
        if len(payload) != size:
            raise ValueError('Truncated native record')
        frame, keyframe, views, timestamp = _record(payload, endian)
        if (isinstance(frame, bool) or frame != int(frame) or frame < 0 or not isinstance(keyframe, bool) or
                (previous is None and not keyframe) or (previous is not None and frame != previous + 1)):
            raise ValueError('Missing keyframe or nonconsecutive native frames')
        previous = frame
        if keyframe:caches, orders = {}, {}
        present = set()
        for team, ally, resources, order, changes, removed in views:
            if team in present:raise ValueError('Duplicate native perspective')
            present.add(team);cache = caches.setdefault(team, {})
            changed = set()
            for identity, sets, deletes, values in changes:
                sets, deletes = _mask(sets), _mask(deletes)
                if identity in changed or sets & deletes or sets.bit_count() != len(values):
                    raise ValueError('Invalid native unit patch')
                changed.add(identity);unit = dict(cache.get(identity, {}));cursor = 0
                for j, name in enumerate(FIELDS):
                    if deletes & (1 << j):
                        if name not in unit:raise ValueError('Deleting an absent native property')
                        del unit[name]
                    if sets & (1 << j):unit[name] = values[cursor];cursor += 1
                if unit.get('id') != identity:raise ValueError('Native unit identity mismatch')
                cache[identity] = unit
            if len(set(removed)) != len(removed) or changed.intersection(removed):
                raise ValueError('Invalid native unit removals')
            for identity in removed:
                if identity not in cache:raise ValueError('Removing an absent native unit')
                del cache[identity]
            if order is not None:orders[team] = order
            if team not in orders or len(set(orders[team])) != len(orders[team]) or set(orders[team]) != set(cache):
                raise ValueError('Native unit order/cache mismatch')
            yield {'kind': 'state', 'phase': 'GameFrame', 'frame': frame, 'timeSeconds': timestamp,
                   'viewTeam': team, 'state': {'teamID': team, 'allyTeamID': ally, 'resources': resources,
                   'units': [cache[i] for i in orders[team]] if orders[team] else {}, 'visibility': header['visibility']}}
        if teams is not None and teams != present:raise ValueError('Missing native perspective')
        teams = present
