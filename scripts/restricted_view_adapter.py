"""Adapt restricted engine records to the candidate player-observation contract.

No spectator truth is accepted. This adapter is validated against the two pinned
replay diagnostics; controlled multi-ally/player-equivalence tests remain pending.
"""
import math
from player_observation import LEGACY_CANDIDATE, RADAR_MASKED_CANDIDATE, PlayerObservationBuilder

RESOURCE_FIELDS = ('current','storage','pull','income','expense','share','sent','received','excess')
OPTIONS = ('alt','ctrl','internal','meta','right','shift')
SCALARS = ('health','maxHealth','paralyze','capture','buildProgress')


def integer(value, label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or int(value)!=value:
        raise ValueError(f'{label} must be a nonnegative integer')
    return int(value)


def number(value, label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError(f'{label} must be a finite number')
    return value


def numeric_array(value, label, size=None):
    if value=={}:value=[]
    if not isinstance(value,list) or (size is not None and len(value)!=size):raise ValueError(f'invalid {label} array')
    return [number(v,label) for v in value]


def observed(value,frame):
    # The adapter constructs these values from validated scalars and new
    # containers. The builder copies them when taking ownership.
    return {'status':'observed','value':value,'observed_frame':frame}


def own_queue(value):
    if value=={}:return []
    if not isinstance(value,list):raise ValueError('own queue must be array or empty object')
    if len(value)>16:raise ValueError('queue exceeds pinned probe cap')
    result=[]
    for item in value:
        if not isinstance(item,dict):raise ValueError('queue entry must be object')
        command=number(item.get('id'),'command id')
        if int(command)!=command:raise ValueError('command ID must be integer')
        entry={'id':int(command),'params':numeric_array(item.get('params',{}),'command params')}
        if 'tag' in item:entry['tag']=integer(item['tag'],'command tag')
        options=item.get('options',{})
        if not isinstance(options,dict):raise ValueError('command options must be object')
        clean={}
        for key in OPTIONS:
            if key in options:
                if not isinstance(options[key],bool):raise ValueError('option flags must be booleans')
                clean[key]=options[key]
        if 'coded' in options:clean['coded']=integer(options['coded'],'option bitmask')
        entry['options']=clean
        result.append(entry)
    return result


class RestrictedViewAdapter:
    def __init__(self,match_id,view_team,ally_team,allied_teams,memory_max_age_frames=None,perspective_mode="restricted_spectator",
                 schema_version=LEGACY_CANDIDATE):
        if perspective_mode not in ('restricted_spectator','active_player'):
            raise ValueError('unknown perspective mode')
        self.perspective_mode=perspective_mode
        self.match_id=match_id
        self.view_team=integer(view_team,'view team')
        self.ally_team=integer(ally_team,'ally team')
        self.allied_teams={integer(t,'allied team') for t in allied_teams}
        if self.view_team not in self.allied_teams:raise ValueError('allied teams must include viewing team')
        self.memory_max_age_frames=memory_max_age_frames
        self.schema_version=schema_version
        self.reset()

    def reset(self):
        self.active={}
        self.serial=0
        self.builder=PlayerObservationBuilder(self.memory_max_age_frames, self.schema_version)

    def step(self,row):
        expected_kind='player_probe' if self.perspective_mode=='active_player' else 'restricted_probe'
        if row.get('kind')!=expected_kind:raise ValueError('unexpected player-view record kind')
        frame=integer(row['frame'],'frame')
        if row.get('phase')!='GameFrame':raise ValueError('unsupported observation phase')
        if row.get('spectating') is not (self.perspective_mode=='restricted_spectator') or row.get('fullView') is not False:
            raise ValueError('restricted viewer guard failed')
        for key,expected in [('viewTeam',self.view_team),('readTeam',self.view_team),('readAllyTeam',self.ally_team)]:
            if integer(row.get(key),key)!=expected:raise ValueError('perspective guard failed')
        units=row.get('units',[])
        if units=={}:units=[]
        if not isinstance(units,list):raise ValueError('unit collection must be array')
        active={};contacts=[];serial=self.serial;seen=set()
        masked_radar = self.schema_version == RADAR_MASKED_CANDIDATE
        # Sorting makes opaque ID assignment independent of input enumeration order.
        ordered=sorted(units,key=lambda u:integer(u.get('id'),'unit ID'))
        for unit in ordered:
            raw_id=integer(unit['id'],'unit ID')
            if raw_id in seen:raise ValueError('duplicate engine contact ID')
            seen.add(raw_id)
            los=unit.get('los',{})
            if not isinstance(los,dict):raise ValueError('LOS flags must be object')
            for key in ('los','radar') if masked_radar else ('los','radar','typed'):
                if key in los and not isinstance(los[key],bool):raise ValueError('LOS flags must be booleans')
            detection='los' if los.get('los',False) else 'radar' if los.get('radar',False) else None
            if detection is None:continue  # No identity allocation for undetected rows.
            if masked_radar and detection == 'radar':
                relation = 'unknown'
            else:
                own_team=unit.get('teamID')
                own_team=integer(own_team,'unit team') if own_team is not None else None
                relation='own' if own_team==self.view_team else 'allied' if own_team in self.allied_teams else 'enemy'
            previous=self.active.get(raw_id)
            continuity = previous is not None
            if continuity and masked_radar:
                continuity = previous['visibility'] == detection
            elif continuity and detection == 'radar' and not los.get('typed', False):
                continuity = previous['visibility'] != 'los'
            if continuity:token=previous['token']
            else:
                serial+=1;token=f'contact-{serial:06d}'
            active[raw_id]={'token':token,'visibility':detection}
            fields={}
            if unit.get('positionAvailable') is True:
                fields['position']=observed(numeric_array(unit.get('position'),'position',3),frame)
            elif 'position' in unit:raise ValueError('position availability contradicts payload')
            else:fields['position']={'status':'extraction_failed'}
            if detection=='radar':
                # The raw engine position already contains its read-team error.
                # No radius/covariance was exported, so explicitly keep it unknown.
                fields['position_uncertainty']={'status':'unavailable'}
            else:
                fields['position_uncertainty']={'status':'not_applicable'}
                for key in ('defID','teamID'):
                    fields[key]=observed(integer(unit[key],key),frame) if key in unit else {'status':'unavailable'}
                masked_health=(relation=='enemy' and unit.get('healthAvailable') is False and all(k in unit for k in ('capture','buildProgress')))
                for key in SCALARS:
                    if masked_health and key in ('health','maxHealth','paralyze'):
                        fields[key]={'status':'hidden'}
                    elif key in unit:fields[key]=observed(number(unit[key],key),frame)
                    else:fields[key]={'status':'extraction_failed' if relation=='own' else 'unavailable'}
                if unit.get('healthAvailable') is True and 'health' not in unit:raise ValueError('health availability contradicts payload')
                if relation=='own' and unit.get('healthAvailable') is False and 'health' in unit:raise ValueError('health availability contradicts payload')
                if relation=='own':fields['queue']=observed(own_queue(unit['queue']),frame) if 'queue' in unit else {'status':'extraction_failed'}
            contacts.append({'contact_id':token,'relation':relation,'visibility':detection,'features':fields,'position_source':'player_engine'})
        # Whitelist only the viewing team's numeric resources. Other-team and
        # unknown/audit fields are never parsed or copied into policy output.
        own=row.get('resourcesByTeam',{}).get(str(self.view_team),{})
        resources={};complete=True
        for resource in ('metal','energy'):
            values=own.get(resource,{})
            resources[resource]={}
            for key in RESOURCE_FIELDS:
                if key not in values:complete=False
                else:resources[resource][key]=number(values[key],f'{resource}.{key}')
        sample={'match_id':self.match_id,'view_team':self.view_team,'frame':frame,'contacts':contacts,
                'resources':observed(resources,frame) if complete else {'status':'extraction_failed'}}
        # No destruction channel exists in this probe. Never synthesize death
        # from disappearance, negative health, or an attached privileged audit.
        result=self.builder.step(sample)
        self.active,self.serial=active,serial
        return result
