"""Package the canonical skin working directory without patching a prior ZIP."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED


def build(source, target):
    source, target = Path(source).resolve(), Path(target).resolve()
    manifest = ET.parse(source / 'addon.xml').getroot()
    if manifest.get('id') != 'skin.dexhub':
        raise ValueError('Expected the skin.dexhub working directory')
    if source == target or source in target.parents:
        raise ValueError('The output ZIP must be outside the skin source directory')
    files = [p for p in sorted(source.rglob('*')) if p.is_file()
             and not any(part in ('.git', '__pycache__', '.DS_Store') for part in p.relative_to(source).parts)
             and p.suffix != '.pyc']
    for path in files:
        if path.suffix == '.xml':
            ET.parse(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + '.tmp')
    try:
        with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, 'skin.dexhub/' + path.relative_to(source).as_posix())
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
