"""DATA-03 candidate player-observation/memory contract.

Only a player-scoped adapter may label a value observed. Never pass spectator
snapshots as if they were player-scoped input. Audit data is ignored throughout.
"""
from copy import deepcopy
import math

FIELDS = ('defID', 'teamID', 'position', 'position_uncertainty', 'health',
          'maxHealth', 'paralyze', 'capture', 'buildProgress', 'queue', 'alive')
STATUSES = ('observed', 'hidden', 'unavailable', 'not_applicable', 'extraction_failed', 'unsupported')
LEGACY_CANDIDATE = 'data03-candidate-0.2'
RADAR_MASKED_CANDIDATE = 'data03-candidate-0.3'
SCHEMA_CANDIDATES = (LEGACY_CANDIDATE, RADAR_MASKED_CANDIDATE)


def frame_id(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('frame must be a nonnegative integer')
    return value


def finite_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('nonfinite observed value')
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str): raise ValueError('feature keys must be strings')
            finite_json(child)
    elif isinstance(value, list):
        for child in value: finite_json(child)
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        raise ValueError('feature must be JSON-compatible')


def feature(record, frame):
    if not isinstance(record, dict) or record.get('status') not in STATUSES:
        raise ValueError('explicit feature availability status required')
    status = record['status']
    if status != 'observed':
        return {'status': status}  # Drop even an accidentally attached hidden value.
    when = frame_id(record.get('observed_frame'))
    if when > frame: raise ValueError('future feature observation')
    if 'value' not in record: raise ValueError('observed feature needs value')
    finite_json(record['value'])
    return {'status': status, 'value': deepcopy(record['value']), 'observed_frame': when}


class PlayerObservationBuilder:
    """State is per match and perspective; reset explicitly before changing either."""
    def __init__(self, memory_max_age_frames=None, schema_version=LEGACY_CANDIDATE):
        if memory_max_age_frames is not None:
            frame_id(memory_max_age_frames)
        if schema_version not in SCHEMA_CANDIDATES:
            raise ValueError('unknown observation schema candidate')
        self.schema_version = schema_version
        self.memory_max_age_frames = memory_max_age_frames
        self.reset()

    def reset(self):
        self.identity = None
        self.last_frame = None
        self.memory = {}

    def step(self, sample):
        frame = frame_id(sample['frame'])
        identity = sample['match_id'], sample['view_team']
        if not isinstance(identity[0],str) or not identity[0] or isinstance(identity[1],bool) or not isinstance(identity[1],int) or identity[1]<0:
            raise ValueError('match_id and view_team must be explicit valid identifiers')
        if self.identity is not None and identity != self.identity:
            raise ValueError('match/perspective changed without reset')
        if self.last_frame is not None and frame <= self.last_frame:
            raise ValueError('frames must increase strictly')
        # Existing entries are read-only. Copy each entry's feature mapping only
        # when that contact is updated so rejected input cannot change memory.
        memory = self.memory.copy()
        output = []
        seen = set()
        for contact in sample.get('contacts', []):
            key = contact['contact_id']
            if not isinstance(key, str) or not key: raise ValueError('contact_id must be a player-scoped string')
            if key in seen: raise ValueError('duplicate contact ID')
            seen.add(key)
            relation = contact['relation']
            visibility = contact['visibility']
            if visibility == 'radar' and self.schema_version == RADAR_MASKED_CANDIDATE:
                relation = 'unknown'
            elif relation not in ('own', 'allied', 'enemy') or visibility not in ('los', 'radar'):
                raise ValueError('invalid contact relation/visibility')
            values = {}
            for name in FIELDS:
                # Suppress forbidden properties before looking at their payload,
                # so even invalid privileged data cannot change output/errors.
                if visibility == 'radar' and name not in ('position','position_uncertainty'):
                    values[name] = {'status':'hidden'}
                elif relation != 'own' and name == 'queue':
                    values[name] = {'status':'not_applicable'}
                else:
                    values[name] = feature(contact.get('features', {}).get(name, {'status': 'unsupported'}), frame)
            if visibility == 'radar':
                # Radar identity/properties require their own typed-contact audit.
                # Until then, only the adapter's player-scoped position/error survive.
                for name in FIELDS:
                    if name not in ('position', 'position_uncertainty'):
                        values[name] = {'status': 'hidden'}
                if contact.get('position_source') != 'player_engine':
                    raise ValueError('radar position requires player_engine source')
                if values['position']['status'] != 'observed' or values['position_uncertainty']['status'] not in ('observed','unavailable'):
                    raise ValueError('radar needs engine position and explicit observed or unavailable uncertainty')
            current_record = {'contact_id': key, 'relation': relation, 'visibility': visibility, 'features': values}
            if contact.get('position_source') == 'player_engine': current_record['position_source'] = 'player_engine'
            output.append(current_record)
            if relation in ('own', 'allied'):
                # Current observed ownership supersedes stale enemy memory.
                memory.pop(key,None)
            if relation == 'enemy' and visibility == 'los':
                previous = memory.get(key)
                features = previous['features'].copy() if previous else {}
                for name, value in values.items():
                    if value['status'] == 'observed': features[name] = deepcopy(value)
                memory[key] = {'last_seen_frame': frame, 'features': features}
        destroyed = sample.get('observed_destroyed_contacts', [])
        if not isinstance(destroyed, list) or any(not isinstance(key, str) for key in destroyed):
            raise ValueError('destroyed contacts must be player-observed IDs')
        if set(destroyed) & seen: raise ValueError('destroyed contact also appears as current')
        for key in destroyed: memory.pop(key, None)
        if self.memory_max_age_frames is not None:
            memory = {key: value for key,value in memory.items() if frame-value['last_seen_frame'] <= self.memory_max_age_frames}
        output_memory = []
        for key, remembered in sorted(memory.items()):
            current = next((c for c in output if c['contact_id']==key), None)
            if current and current['visibility']=='los': continue
            output_memory.append({'contact_id': key, 'status': 'last_seen',
                'last_seen_frame': remembered['last_seen_frame'],
                'age_frames': frame-remembered['last_seen_frame'],
                'features': {name: dict(deepcopy(value), age_frames=frame-value['observed_frame']) for name,value in remembered['features'].items()}})
        resources = feature(sample.get('resources', {'status': 'unsupported'}), frame)
        result = {'schema_version': self.schema_version, 'match_id': identity[0],
                  'view_team': identity[1], 'frame': frame, 'phase': 'GameFrame',
                  'resources': resources, 'contacts': sorted(output,key=lambda c:c['contact_id']),
                  'memory': output_memory, 'observed_destroyed_contacts': sorted(set(destroyed))}
        self.identity, self.last_frame, self.memory = identity, frame, memory
        return result


def history_window(snapshots, target_frame, length):
    """Fresh causal history only; no future record or other perspective may enter."""
    frame_id(target_frame)
    if isinstance(length, bool) or not isinstance(length,int) or length < 1:
        raise ValueError('history length must be positive integer')
    eligible = [s for s in snapshots if s['frame'] < target_frame]
    identities = {(s['match_id'],s['view_team']) for s in eligible}
    if len(identities)>1: raise ValueError('history crosses match or perspective boundary')
    frames = [s['frame'] for s in eligible]
    if frames != sorted(set(frames)): raise ValueError('history must be ordered and unique')
    return deepcopy(eligible[-length:])
