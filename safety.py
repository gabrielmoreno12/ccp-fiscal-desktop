import shutil
import tempfile
from pathlib import Path
from datetime import datetime

def fiscal_status(result):
    if not result['complete']:
        return 'Parcial — conferir'
    if result['counts'].get('A CONFERIR',0):
        return 'Concluída — notas a conferir'
    if not result['rows']:
        return 'Sem notas localizadas'
    return 'Consulta concluída'

def backup_settings(base):
    base=Path(base)
    root=base/'Backups'
    root.mkdir(parents=True,exist_ok=True)
    target=Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y%m%d-%H%M%S-'),dir=root))
    for name in ('configuracoes.json','aparencia.json'):
        source=base/name
        if source.is_file():
            shutil.copy2(source,target/name)
    return target


def atomic_document(path, data):
    """Preserve existing fiscal files; publish complete new files without overwrite."""
    import os
    path=Path(path)
    if path.is_symlink(): raise OSError('Destino simbólico não permitido')
    if path.exists():
        if path.read_bytes()!=data: raise OSError('Documento existente divergente')
        return
    fd,tmp=tempfile.mkstemp(prefix='.ccp-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        try: os.link(tmp,path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes()!=data: raise OSError('Documento existente divergente')
    finally:
        Path(tmp).unlink(missing_ok=True)
