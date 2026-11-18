"""Hash/bundle only explicit sandbox artifacts; never traverse shared asset links."""
import json
from pathlib import Path
import tarfile
from run_data01 import sha256


def finalize_run(out):
    names=['manifest.json','startscript.txt','metrics.json','pool-validation.json','validation.json',
      'engine-metrics.json','engine.stdout.log','engine.stderr.log','data/infolog.txt',
      'data/data03_restricted_view.jsonl','data/games/bar-data03-controlled-0.2.sdz','data/springsettings.cfg','data/LuaUI/Config/BYAR.lua']
    files={name:{'bytes':(out/name).stat().st_size,'sha256':sha256(out/name)} for name in names if (out/name).is_file() and not (out/name).is_symlink()}
    (out/'artifacts.json').write_text(json.dumps(files,indent=2)+'\n')
    with tarfile.open(out/'controlled-results.tar.gz','x:gz') as archive:
        for name in [*files,'artifacts.json']:archive.add(out/name,arcname=name,recursive=False)
    return files


def bundle_suite(out):
    with tarfile.open(out/'controlled-suite-results.tar.gz','x:gz') as archive:
        archive.add(out/'suite-validation.json',arcname='suite-validation.json',recursive=False)
        for name in ('perspective-comparison.json','queue-diagnostic.json'):
            if (out/name).is_file():archive.add(out/name,arcname=name,recursive=False)
        for mode in ('spectator','player'):
            run=out/mode;index=run/'artifacts.json'
            if not index.is_file():continue
            files=json.loads(index.read_text())
            for name in [*files,'artifacts.json']:
                relative=Path(name)
                if relative.is_absolute() or '..' in relative.parts:raise ValueError('unsafe artifact path')
                path=run/relative
                if path.is_file() and not path.is_symlink():archive.add(path,arcname=mode+'/'+name,recursive=False)
