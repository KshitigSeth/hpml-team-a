#!/usr/bin/env python3
"""DATA-07 storage candidates for the same legacy-audit observations.

One restored native capture is converted into several derived layouts. Every
reader returns the same per-frame arrays, so the formats can be compared on
identical records and identical window schedules. The raw 30 Hz capture is
never modified; everything written here is a versioned derivative.

Layouts
  native     published delta stream (sequential only, keyframe every 300 frames)
  jsonl      expanded snapshots, one line per (frame, view), plus a byte-offset index
  jsonl-zst  the same text in one zstd stream (sequential only)
  parquet    frame table and unit table, zstd, fixed-size row groups
  npy        one uncompressed array per column, read through a memory map
  czst       columns cut into fixed frame chunks, each chunk zstd compressed
  czst-shuf  czst with the bytes of each numeric column transposed before zstd
"""
import argparse
import collections
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from state_stream import iter_states

VERSION = 'data07-derived-v1'
RES_KEYS = ('current', 'excess', 'expense', 'income', 'pull', 'received', 'sent', 'share', 'storage')
RES_KINDS = ('energy', 'metal')
N_RES = len(RES_KEYS) * len(RES_KINDS)
F32 = ('buildProgress', 'capture', 'health', 'maxHealth', 'paralyze')  # then x, y, z
F32_COLS = F32 + ('x', 'y', 'z')
I32_COLS = ('id', 'defID', 'teamID')
U8_COLS = ('los_bits', 'queue_state', 'queue_len')
LOS_KEYS = ('los', 'radar', 'typed')
FIELDS = ['buildProgress', 'capture', 'defID', 'health', 'id', 'los', 'maxHealth',
          'paralyze', 'position', 'queue', 'teamID']
BIT = {name: 1 << i for i, name in enumerate(FIELDS)}
QUEUE_ABSENT, QUEUE_EMPTY_OBJECT, QUEUE_LIST = 0, 1, 2
CHUNK_FRAMES = 128
ROW_GROUP = 16384
FORMATS = ('native', 'jsonl', 'jsonl-zst', 'parquet', 'npy', 'czst', 'czst-shuf')
RANDOM_ACCESS = ('jsonl', 'parquet', 'npy', 'czst', 'czst-shuf')


def dumps(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def as_int(value, what):
    if isinstance(value, bool) or value != int(value) or not -2 ** 31 <= value < 2 ** 31:
        raise ValueError(f'{what} is not an int32 value: {value!r}')
    return int(value)


class Frame:
    """Arrays for one (view, frame). Unit rows keep the engine's order."""
    __slots__ = ('time', 'res', 'f32', 'i32', 'u8', 'mask', 'queues')

    def __init__(self, time_, res, f32, i32, u8, mask, queues=None):
        self.time, self.res, self.f32, self.i32, self.u8, self.mask, self.queues = time_, res, f32, i32, u8, mask, queues


def encode_state(row, with_queues=True):
    """Snapshot dict -> Frame. An empty unit set arrives as {} and becomes zero rows."""
    state = row['state']
    resources = state['resources']
    res = np.array([resources[kind][key] for kind in RES_KINDS for key in RES_KEYS], dtype=np.float32)
    units = state['units']
    if isinstance(units, dict):
        if units:
            raise ValueError('Unit object is not empty')
        units = []
    elif not units:
        raise ValueError('Empty unit list; the exporter writes {} for no units')
    n = len(units)
    f32 = np.zeros((n, len(F32_COLS)), dtype=np.float32)
    i32 = np.zeros((n, len(I32_COLS)), dtype=np.int32)
    u8 = np.zeros((n, len(U8_COLS)), dtype=np.uint8)
    mask = np.zeros(n, dtype=np.uint16)
    queues = [] if with_queues else None
    for j, unit in enumerate(units):
        bits = 0
        for name in unit:
            bits |= BIT[name]
        mask[j] = bits
        for k, name in enumerate(F32):
            if name in unit:
                f32[j, k] = unit[name]
        if 'position' in unit:
            position = unit['position']
            if len(position) != 3:
                raise ValueError('Position is not three numbers')
            f32[j, 5:8] = position
        for k, name in enumerate(I32_COLS):
            if name in unit:
                i32[j, k] = as_int(unit[name], name)
        if 'los' in unit:
            los, packed = unit['los'], 0
            if set(los) - set(LOS_KEYS):
                raise ValueError('Unknown line-of-sight key')
            for k, key in enumerate(LOS_KEYS):
                if key in los:
                    if not isinstance(los[key], bool):
                        raise ValueError('Line-of-sight flag is not a boolean')
                    packed |= 1 << (2 * k)
                    packed |= int(los[key]) << (2 * k + 1)
            u8[j, 0] = packed
        queue_text = ''
        if 'queue' in unit:
            queue = unit['queue']
            if isinstance(queue, dict):
                if queue:
                    raise ValueError('Queue object is not empty')
                u8[j, 1] = QUEUE_EMPTY_OBJECT
            else:
                if not queue or len(queue) > 255:
                    raise ValueError('Unexpected queue list length')
                u8[j, 1], u8[j, 2] = QUEUE_LIST, len(queue)
                queue_text = dumps(queue)
        if with_queues:
            queues.append(queue_text)
    return Frame(np.float32(row['timeSeconds']), res, f32, i32, u8, mask, queues)


def decode_state(frame_number, view, frame, ally, visibility):
    """Frame -> the exact snapshot dict produced by state_stream.iter_states."""
    res = [float(v) for v in frame.res]
    resources = {kind: {key: res[i * len(RES_KEYS) + k] for k, key in enumerate(RES_KEYS)}
                 for i, kind in enumerate(RES_KINDS)}
    units = []
    for j in range(len(frame.mask)):
        bits, unit = int(frame.mask[j]), {}
        for k, name in enumerate(F32):
            if bits & BIT[name]:
                unit[name] = float(frame.f32[j, k])
        if bits & BIT['position']:
            unit['position'] = [float(v) for v in frame.f32[j, 5:8]]
        for k, name in enumerate(I32_COLS):
            if bits & BIT[name]:
                unit[name] = float(frame.i32[j, k])
        if bits & BIT['los']:
            packed = int(frame.u8[j, 0])
            unit['los'] = {key: bool(packed >> (2 * k + 1) & 1) for k, key in enumerate(LOS_KEYS) if packed >> (2 * k) & 1}
        if bits & BIT['queue']:
            unit['queue'] = {} if frame.u8[j, 1] == QUEUE_EMPTY_OBJECT else json.loads(frame.queues[j])
        units.append(unit)
    return {'kind': 'state', 'phase': 'GameFrame', 'frame': float(frame_number), 'timeSeconds': float(frame.time),
            'viewTeam': float(view), 'state': {'teamID': float(view), 'allyTeamID': float(ally), 'resources': resources,
                                               'units': units if units else {}, 'visibility': visibility}}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def tree_bytes(path):
    path = Path(path)
    return path.stat().st_size if path.is_file() else sum(p.stat().st_size for p in path.rglob('*') if p.is_file())


# ---------------------------------------------------------------- conversion

class Columns:
    """Whole-match columns ordered by (view, frame)."""

    def __init__(self, source):
        per_view = collections.defaultdict(lambda: collections.defaultdict(list))
        frames, allies, self.visibility, queue_ids, self.queue_table = [], {}, None, {'': 0}, ['']
        for row in iter_states(source):
            view, number = as_int(row['viewTeam'], 'viewTeam'), as_int(row['frame'], 'frame')
            state = row['state']
            if state['teamID'] != row['viewTeam'] or row['kind'] != 'state' or row['phase'] != 'GameFrame':
                raise ValueError('Unexpected snapshot envelope')
            allies.setdefault(view, as_int(state['allyTeamID'], 'allyTeamID'))
            if allies[view] != state['allyTeamID']:
                raise ValueError('Ally team changed during the match')
            if self.visibility is None:
                self.visibility = state['visibility']
            if state['visibility'] != self.visibility:
                raise ValueError('Visibility label changed during the match')
            if not frames or frames[-1] != number:
                frames.append(number)
            frame = encode_state(row)
            store = per_view[view]
            store['time'].append(frame.time)
            store['res'].append(frame.res)
            store['n'].append(len(frame.mask))
            store['f32'].append(frame.f32)
            store['i32'].append(frame.i32)
            store['u8'].append(frame.u8)
            store['mask'].append(frame.mask)
            refs = np.empty(len(frame.mask), dtype=np.int32)
            for j, text in enumerate(frame.queues):
                index = queue_ids.get(text)
                if index is None:
                    index = queue_ids[text] = len(self.queue_table)
                    self.queue_table.append(text)
                refs[j] = index
            store['qref'].append(refs)
        self.views = sorted(per_view)
        self.allies = [allies[v] for v in self.views]
        self.first_frame, self.frames = frames[0], len(frames)
        if frames != list(range(frames[0], frames[0] + len(frames))):
            raise ValueError('Frames are not consecutive')
        if any(len(per_view[v]['n']) != self.frames for v in self.views):
            raise ValueError('A perspective is missing frames')
        self.time = np.array([per_view[v]['time'] for v in self.views], dtype=np.float32)
        self.res = np.array([per_view[v]['res'] for v in self.views], dtype=np.float32)
        self.n_units = np.array([per_view[v]['n'] for v in self.views], dtype=np.int64)
        self.offsets = np.concatenate([[0], np.cumsum(self.n_units.reshape(-1))]).astype(np.int64)
        cat = lambda key, width, dtype: (np.concatenate([a for v in self.views for a in per_view[v][key]])
                                         if self.offsets[-1] else np.zeros((0,) + width, dtype))
        self.f32 = cat('f32', (len(F32_COLS),), np.float32)
        self.i32 = cat('i32', (len(I32_COLS),), np.int32)
        self.u8 = cat('u8', (len(U8_COLS),), np.uint8)
        self.mask = cat('mask', (), np.uint16)
        self.qref = cat('qref', (), np.int32)

    def meta(self, layout):
        return {'version': VERSION, 'layout': layout, 'views': self.views, 'allies': self.allies,
                'first_frame': self.first_frame, 'frames': self.frames, 'units': int(self.offsets[-1]),
                'visibility': self.visibility, 'observation_hz': 30,
                'source_contract': 'legacy-DATA01-audit-subset; not certified DATA-03 policy input',
                'f32_columns': F32_COLS, 'i32_columns': I32_COLS, 'u8_columns': U8_COLS, 'mask_bits': FIELDS}


def write_jsonl(source, out, compress=False):
    out.mkdir(parents=True)
    offsets, position = [], 0
    if compress:
        import zstandard
        raw = open(out / 'states.jsonl.zst', 'wb')
        stream = zstandard.ZstdCompressor(level=3).stream_writer(raw)
    else:
        raw = stream = open(out / 'states.jsonl', 'wb')
    views, first, count = [], None, 0
    for row in iter_states(source):
        if first is None:
            first = int(row['frame'])
        if int(row['frame']) == first:
            views.append(int(row['viewTeam']))
        line = (dumps(row) + '\n').encode()
        offsets.append(position)
        position += len(line)
        stream.write(line)
        count += 1
    stream.close()
    if compress:
        raw.close()
    else:
        np.save(out / 'line_offsets.npy', np.array(offsets + [position], dtype=np.int64))
    (out / 'meta.json').write_text(dumps({'version': VERSION, 'layout': 'jsonl-zst' if compress else 'jsonl',
                                           'views': views, 'first_frame': first, 'frames': count // len(views),
                                           'line_order': 'frame, then view in the listed order'}) + '\n')


def write_npy(columns, out):
    out.mkdir(parents=True)
    for name in ('time', 'res', 'offsets', 'f32', 'i32', 'u8', 'mask', 'qref'):
        np.save(out / f'{name}.npy', getattr(columns, name))
    (out / 'queues.json').write_text(dumps(columns.queue_table) + '\n')
    (out / 'meta.json').write_text(dumps(columns.meta('npy')) + '\n')


def write_parquet(columns, out):
    import pyarrow as pa
    import pyarrow.parquet as pq
    out.mkdir(parents=True)
    views = np.repeat(np.array(columns.views, dtype=np.int16), columns.frames)
    numbers = np.tile(np.arange(columns.first_frame, columns.first_frame + columns.frames, dtype=np.int32), len(columns.views))
    frame_table = {'view': views, 'frame': numbers, 'time': columns.time.reshape(-1),
                   'n_units': columns.n_units.reshape(-1).astype(np.int32), 'unit_row': columns.offsets[:-1]}
    flat = columns.res.reshape(-1, N_RES)
    for i, kind in enumerate(RES_KINDS):
        for k, key in enumerate(RES_KEYS):
            frame_table[f'{kind}_{key}'] = flat[:, i * len(RES_KEYS) + k]
    pq.write_table(pa.table(frame_table), out / 'frames.parquet', compression='zstd', compression_level=3)
    counts = columns.n_units.reshape(-1)
    unit_table = {'view': np.repeat(views, counts), 'frame': np.repeat(numbers, counts)}
    for group, names in ((columns.f32, F32_COLS), (columns.i32, I32_COLS), (columns.u8, U8_COLS)):
        for k, name in enumerate(names):
            unit_table[name] = np.ascontiguousarray(group[:, k])
    unit_table['mask'] = columns.mask
    table = pa.table(unit_table)
    queue = pa.DictionaryArray.from_arrays(pa.array(columns.qref), pa.array(columns.queue_table, type=pa.string()))
    table = table.append_column('queue', queue)
    pq.write_table(table, out / 'units.parquet', compression='zstd', compression_level=3, row_group_size=ROW_GROUP,
                   use_dictionary=['queue'])
    meta = columns.meta('parquet')
    meta['row_group_rows'] = ROW_GROUP
    (out / 'meta.json').write_text(dumps(meta) + '\n')


def shuffle_bytes(array):
    width = array.dtype.itemsize
    return array.tobytes() if width == 1 else np.ascontiguousarray(array).view(np.uint8).reshape(-1, width).T.tobytes()


def unshuffle_bytes(data, dtype, count):
    width = np.dtype(dtype).itemsize
    if width == 1:
        return np.frombuffer(data, dtype=dtype, count=count)
    return np.ascontiguousarray(np.frombuffer(data, dtype=np.uint8, count=count * width).reshape(width, count).T).view(dtype).reshape(count)


CHUNK_PARTS = (('n', np.uint16, 1), ('time', np.float32, 1), ('res', np.float32, N_RES),
               ('f32', np.float32, len(F32_COLS)), ('i32', np.int32, len(I32_COLS)), ('u8', np.uint8, len(U8_COLS)),
               ('mask', np.uint16, 1), ('qref', np.int32, 1))


def write_czst(columns, out, shuffle):
    import zstandard
    out.mkdir(parents=True)
    compressor = zstandard.ZstdCompressor(level=3)
    index, position = [], 0
    with open(out / 'chunks.bin', 'wb') as stream:
        for vi in range(len(columns.views)):
            for start in range(0, columns.frames, CHUNK_FRAMES):
                stop = min(start + CHUNK_FRAMES, columns.frames)
                a, b = columns.offsets[vi * columns.frames + start], columns.offsets[vi * columns.frames + stop]
                if columns.n_units[vi, start:stop].max(initial=0) > 65535:
                    raise ValueError('Too many units for a uint16 count')
                arrays = {'n': columns.n_units[vi, start:stop].astype(np.uint16), 'time': columns.time[vi, start:stop],
                          'res': columns.res[vi, start:stop], 'f32': columns.f32[a:b], 'i32': columns.i32[a:b],
                          'u8': columns.u8[a:b], 'mask': columns.mask[a:b], 'qref': columns.qref[a:b]}
                parts = []
                for name, dtype, width in CHUNK_PARTS:
                    array = np.ascontiguousarray(arrays[name], dtype=dtype)
                    # Column-major so equal fields sit together; optional byte transposition per column.
                    column_major = np.ascontiguousarray(array.reshape(-1, width).T)
                    parts.append(shuffle_bytes(column_major.reshape(-1)) if shuffle else column_major.tobytes())
                payload = compressor.compress(b''.join(parts))
                stream.write(payload)
                index.append((position, len(payload), stop - start, b - a))
                position += len(payload)
    np.save(out / 'chunk_index.npy', np.array(index, dtype=np.int64))
    (out / 'queues.json').write_text(dumps(columns.queue_table) + '\n')
    meta = columns.meta('czst-shuf' if shuffle else 'czst')
    meta.update(chunk_frames=CHUNK_FRAMES, byte_shuffle=shuffle, zstd_level=3)
    (out / 'meta.json').write_text(dumps(meta) + '\n')


def convert(source, out, layout):
    """Write one layout and return seconds spent, including decoding the source."""
    started = time.perf_counter()
    if layout == 'jsonl':
        write_jsonl(source, out)
    elif layout == 'jsonl-zst':
        write_jsonl(source, out, compress=True)
    else:
        columns = Columns(source)
        if layout == 'npy':
            write_npy(columns, out)
        elif layout == 'parquet':
            write_parquet(columns, out)
        elif layout in ('czst', 'czst-shuf'):
            write_czst(columns, out, layout == 'czst-shuf')
        else:
            raise ValueError(f'Unknown layout {layout}')
    return time.perf_counter() - started


# ------------------------------------------------------------------- readers

class Reader:
    """frames(view, numbers) -> list of Frame; iterate() walks the whole match."""
    random_access = True

    def close(self):
        pass


class NativeReader(Reader):
    random_access = False

    def __init__(self, path):
        self.path = Path(path)
        self.bytes_read = 0

    def iterate(self, with_queues=False):
        for row in iter_states(self.path):
            yield int(row['viewTeam']), int(row['frame']), encode_state(row, with_queues)

    def frames(self, view, numbers):
        """No index exists, so this decodes from the start of the match."""
        wanted, found = set(numbers), {}
        for row in iter_states(self.path):
            number = int(row['frame'])
            if number in wanted and int(row['viewTeam']) == view:
                found[number] = encode_state(row, False)
                if len(found) == len(wanted):
                    break
        return [found[n] for n in numbers]


class JsonlZstReader(NativeReader):
    def _rows(self):
        import io
        import zstandard
        with open(self.path / 'states.jsonl.zst', 'rb') as raw:
            for line in io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(raw), 1 << 20):
                yield json.loads(line)

    def iterate(self, with_queues=False):
        for row in self._rows():
            yield int(row['viewTeam']), int(row['frame']), encode_state(row, with_queues)

    def frames(self, view, numbers):
        wanted, found = set(numbers), {}
        for row in self._rows():
            number = int(row['frame'])
            if number in wanted and int(row['viewTeam']) == view:
                found[number] = encode_state(row, False)
                if len(found) == len(wanted):
                    break
        return [found[n] for n in numbers]


class JsonlReader(Reader):
    def __init__(self, path):
        path = Path(path)
        self.meta = json.loads((path / 'meta.json').read_text())
        self.offsets = np.load(path / 'line_offsets.npy')
        self.stream = open(path / 'states.jsonl', 'rb')
        self.view_slot = {v: i for i, v in enumerate(self.meta['views'])}
        self.bytes_read = 0

    def close(self):
        self.stream.close()

    def iterate(self, with_queues=False):
        self.stream.seek(0)
        for line in self.stream:
            row = json.loads(line)
            yield int(row['viewTeam']), int(row['frame']), encode_state(row, with_queues)

    def frames(self, view, numbers):
        result, slot, width = [], self.view_slot[view], len(self.view_slot)
        for number in numbers:
            line = (number - self.meta['first_frame']) * width + slot
            a, b = self.offsets[line], self.offsets[line + 1]
            self.stream.seek(a)
            data = self.stream.read(b - a)
            self.bytes_read += b - a
            result.append(encode_state(json.loads(data), False))
        return result


class ColumnReader(Reader):
    def _setup(self, path):
        self.path = Path(path)
        self.meta = json.loads((self.path / 'meta.json').read_text())
        self.view_slot = {v: i for i, v in enumerate(self.meta['views'])}
        self.first, self.count = self.meta['first_frame'], self.meta['frames']
        self.bytes_read = 0
        self._queues = None

    @property
    def queue_table(self):
        if self._queues is None:
            self._queues = json.loads((self.path / 'queues.json').read_text())
        return self._queues

    def iterate(self, with_queues=False):
        for view in self.meta['views']:
            for start in range(0, self.count, CHUNK_FRAMES):
                numbers = range(self.first + start, self.first + min(start + CHUNK_FRAMES, self.count))
                for number, frame in zip(numbers, self.frames(view, numbers, with_queues)):
                    yield view, number, frame


class NpyReader(ColumnReader):
    def __init__(self, path):
        self._setup(path)
        self.a = {name: np.load(self.path / f'{name}.npy', mmap_mode='r')
                  for name in ('time', 'res', 'offsets', 'f32', 'i32', 'u8', 'mask', 'qref')}

    def frames(self, view, numbers, with_queues=False):
        a, vi, result = self.a, self.view_slot[view], []
        for number in numbers:
            t = number - self.first
            lo, hi = int(a['offsets'][vi * self.count + t]), int(a['offsets'][vi * self.count + t + 1])
            self.bytes_read += 4 + 4 * N_RES + 16 + (hi - lo) * 53
            queues = [self.queue_table[i] for i in a['qref'][lo:hi]] if with_queues else None
            result.append(Frame(a['time'][vi, t], np.array(a['res'][vi, t]), np.array(a['f32'][lo:hi]),
                                np.array(a['i32'][lo:hi]), np.array(a['u8'][lo:hi]), np.array(a['mask'][lo:hi]), queues))
        return result


    def block(self, view, first, count):
        """Contiguous frames as one slice: (n_units[count], time, res, f32, i32, u8)."""
        a, row = self.a, self.view_slot[view] * self.count + first - self.first
        vi, t = self.view_slot[view], first - self.first
        starts = np.asarray(a['offsets'][row:row + count + 1])
        lo, hi = int(starts[0]), int(starts[-1])
        self.bytes_read += count * (4 + 4 * N_RES + 8) + (hi - lo) * 47
        return (np.diff(starts), a['time'][vi, t:t + count], a['res'][vi, t:t + count],
                a['f32'][lo:hi], a['i32'][lo:hi], a['u8'][lo:hi])


class ParquetReader(ColumnReader):
    def __init__(self, path, cache=8):
        import pyarrow.parquet as pq
        self._setup(path)
        frames = pq.read_table(self.path / 'frames.parquet')
        self.bytes_read += (self.path / 'frames.parquet').stat().st_size
        self.time = frames['time'].to_numpy().reshape(len(self.view_slot), self.count)
        self.unit_row = np.append(frames['unit_row'].to_numpy(), self.meta['units'])
        self.res = np.stack([frames[f'{kind}_{key}'].to_numpy() for kind in RES_KINDS for key in RES_KEYS], axis=1)
        self.file = pq.ParquetFile(self.path / 'units.parquet')
        self.group_rows = self.meta['row_group_rows']
        self.cache, self.cache_size = collections.OrderedDict(), cache
        self.numeric = list(F32_COLS + I32_COLS + U8_COLS) + ['mask']

    def _group(self, index, with_queues):
        key = (index, with_queues)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        columns = self.numeric + (['queue'] if with_queues else [])
        table = self.file.read_row_group(index, columns=columns)
        group = self.file.metadata.row_group(index)
        wanted = set(columns)
        self.bytes_read += sum(group.column(i).total_compressed_size for i in range(group.num_columns)
                               if group.column(i).path_in_schema in wanted)
        value = {'f32': np.stack([table[c].to_numpy() for c in F32_COLS], axis=1),
                 'i32': np.stack([table[c].to_numpy() for c in I32_COLS], axis=1),
                 'u8': np.stack([table[c].to_numpy() for c in U8_COLS], axis=1),
                 'mask': table['mask'].to_numpy(),
                 'queue': table['queue'].to_pylist() if with_queues else None}
        self.cache[key] = value
        if len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return value

    def _rows(self, lo, hi, with_queues):
        if lo == hi:
            return (np.zeros((0, len(F32_COLS)), np.float32), np.zeros((0, len(I32_COLS)), np.int32),
                    np.zeros((0, len(U8_COLS)), np.uint8), np.zeros(0, np.uint16), [] if with_queues else None)
        pieces = []
        for index in range(lo // self.group_rows, (hi - 1) // self.group_rows + 1):
            group, base = self._group(index, with_queues), index * self.group_rows
            a, b = max(lo, base) - base, min(hi, base + self.group_rows) - base
            pieces.append((group['f32'][a:b], group['i32'][a:b], group['u8'][a:b], group['mask'][a:b],
                           group['queue'][a:b] if with_queues else None))
        if len(pieces) == 1:
            return pieces[0]
        return (np.concatenate([p[0] for p in pieces]), np.concatenate([p[1] for p in pieces]),
                np.concatenate([p[2] for p in pieces]), np.concatenate([p[3] for p in pieces]),
                [q for p in pieces for q in p[4]] if with_queues else None)

    def frames(self, view, numbers, with_queues=False):
        vi, result = self.view_slot[view], []
        for number in numbers:
            row = vi * self.count + number - self.first
            f32, i32, u8, mask, queues = self._rows(int(self.unit_row[row]), int(self.unit_row[row + 1]), with_queues)
            result.append(Frame(self.time[vi, number - self.first], self.res[row], f32, i32, u8, mask, queues))
        return result


class CzstReader(ColumnReader):
    def __init__(self, path, cache=8):
        import zstandard
        self._setup(path)
        self.index = np.load(self.path / 'chunk_index.npy')
        self.stream = open(self.path / 'chunks.bin', 'rb')
        self.decompressor = zstandard.ZstdDecompressor()
        self.shuffle = self.meta['byte_shuffle']
        self.chunk_frames = self.meta['chunk_frames']
        self.per_view = -(-self.count // self.chunk_frames)
        self.cache, self.cache_size = collections.OrderedDict(), cache

    def close(self):
        self.stream.close()

    def _chunk(self, index):
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        position, size, frames, units = (int(v) for v in self.index[index])
        self.stream.seek(position)
        data = memoryview(self.decompressor.decompress(self.stream.read(size)))
        self.bytes_read += size
        value, cursor = {}, 0
        for name, dtype, width in CHUNK_PARTS:
            rows = frames if name in ('n', 'time', 'res') else units
            length = rows * width * np.dtype(dtype).itemsize
            piece = data[cursor:cursor + length]
            flat = unshuffle_bytes(piece, dtype, rows * width) if self.shuffle else np.frombuffer(piece, dtype=dtype)
            array = flat.reshape(width, rows).T
            value[name] = np.ascontiguousarray(array) if width > 1 else array.reshape(rows)
            cursor += length
        if cursor != len(data):
            raise ValueError('Chunk length disagrees with its index')
        value['start'] = np.concatenate([[0], np.cumsum(value['n'], dtype=np.int64)])
        self.cache[index] = value
        if len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return value

    def frames(self, view, numbers, with_queues=False):
        vi, result = self.view_slot[view], []
        for number in numbers:
            t = number - self.first
            chunk, k = self._chunk(vi * self.per_view + t // self.chunk_frames), t % self.chunk_frames
            lo, hi = int(chunk['start'][k]), int(chunk['start'][k + 1])
            queues = [self.queue_table[i] for i in chunk['qref'][lo:hi]] if with_queues else None
            result.append(Frame(chunk['time'][k], chunk['res'][k], chunk['f32'][lo:hi], chunk['i32'][lo:hi],
                                chunk['u8'][lo:hi], chunk['mask'][lo:hi], queues))
        return result


    def block(self, view, first, count):
        vi, t, parts = self.view_slot[view], first - self.first, []
        while count:
            chunk, k = self._chunk(vi * self.per_view + t // self.chunk_frames), t % self.chunk_frames
            take = min(count, len(chunk['n']) - k)
            lo, hi = int(chunk['start'][k]), int(chunk['start'][k + take])
            parts.append((chunk['n'][k:k + take], chunk['time'][k:k + take], chunk['res'][k:k + take],
                          chunk['f32'][lo:hi], chunk['i32'][lo:hi], chunk['u8'][lo:hi]))
            t, count = t + take, count - take
        if len(parts) == 1:
            return parts[0]
        return tuple(np.concatenate([p[i] for p in parts]) for i in range(6))


def open_reader(layout, path):
    return {'native': NativeReader, 'jsonl': JsonlReader, 'jsonl-zst': JsonlZstReader, 'parquet': ParquetReader,
            'npy': NpyReader, 'czst': CzstReader, 'czst-shuf': CzstReader}[layout](path)


def layout_path(root, replay_id, layout, restored=None):
    if layout == 'native':
        return Path(restored) / replay_id / 'data' / 'bar_state_frames.native.bin'
    return Path(root) / layout / replay_id


def verify_lossless(source, layout, path):
    """Rebuild every snapshot from a derived layout and compare it with the source decoder."""
    reader = open_reader(layout, path)
    meta = reader.meta
    allies = dict(zip(meta['views'], meta['allies']))
    derived = {}
    for view, number, frame in reader.iterate(with_queues=True):
        derived[(number, view)] = frame
    count = 0
    for row in iter_states(source):
        key = (int(row['frame']), int(row['viewTeam']))
        if decode_state(key[0], key[1], derived.pop(key), allies[key[1]], meta['visibility']) != row:
            raise ValueError(f'{layout} differs from the source at frame {key[0]}, view {key[1]}')
        count += 1
    if derived:
        raise ValueError(f'{layout} holds snapshots the source does not')
    reader.close()
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--restored', type=Path, required=True, help='directory written by restore_data05.py')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--match', action='append', required=True)
    parser.add_argument('--layout', action='append', choices=FORMATS[1:])
    parser.add_argument('--verify', action='store_true', help='rebuild and compare every snapshot')
    parser.add_argument('--check', action='store_true', help='convert nothing; compare existing layouts in --out with the source')
    args = parser.parse_args()
    if args.check:
        for replay_id in args.match:
            source = layout_path(args.out, replay_id, 'native', args.restored)
            for layout in args.layout or ['parquet', 'npy', 'czst', 'czst-shuf']:
                count = verify_lossless(source, layout, layout_path(args.out, replay_id, layout))
                print(f'{replay_id} {layout}: {count} snapshots identical to the restored capture', flush=True)
        return
    for replay_id in args.match:
        source = layout_path(args.out, replay_id, 'native', args.restored)
        for layout in args.layout or FORMATS[1:]:
            target = layout_path(args.out, replay_id, layout)
            seconds = convert(source, target, layout)
            line = f'{replay_id} {layout}: {seconds:.1f}s, {tree_bytes(target)} bytes'
            if args.verify and layout not in ('jsonl', 'jsonl-zst'):
                line += f', {verify_lossless(source, layout, target)} snapshots identical'
            print(line, flush=True)


if __name__ == '__main__':
    main()
