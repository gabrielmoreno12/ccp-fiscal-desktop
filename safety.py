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
