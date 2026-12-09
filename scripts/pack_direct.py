from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import tarfile
root=Path(__file__).resolve().parents[1]
skill=root/'skills/geo-crowd'
with ZipFile(root/'frontend/dist/geo-agent.zip','w',compression=ZIP_DEFLATED) as z:
    for f in [skill/'SKILL.md',skill/'scripts/client.py',*sorted((skill/'references').glob('*'))]:
        if f.is_file():
            z.write(f,'geo-agent/'+f.relative_to(skill).as_posix())
with tarfile.open(root/'direct.tgz','w:gz') as t:
    for pattern in ['backend/**/*.py','core/**/*.py','frontend/dist/**/*']:
        for f in root.glob(pattern):
            if f.is_file():
                t.add(f,arcname=f.relative_to(root).as_posix())
