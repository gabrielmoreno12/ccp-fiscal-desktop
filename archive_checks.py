"""Local PDF checks. Listing never reads the contents of the entire archive."""
from pathlib import Path
from stat import S_ISREG

LIMIT = 30 * 1024 * 1024


def inspect_pdf(path, *, header=False):
    try:
        file = Path(path)
        if not file.is_absolute() or file.suffix.lower() != '.pdf' or ':' in file.name:
            return None
        info = file.lstat()
        if not S_ISREG(info.st_mode) or not 0 < info.st_size <= LIMIT:
            return None
        if header:
            with file.open('rb') as src:
                if src.read(5) != b'%PDF-':
                    return None
        return info
    except (OSError, TypeError, ValueError):
        return None


def accessible(path, *, header=False):
    return inspect_pdf(path, header=header) is not None


def inspect_pair(files, *, header=False):
    """Return available kinds and whether both records point at one physical file."""
    valid = {}
    for kind in ('receipt', 'guide'):
        if kind in files:
            info = inspect_pdf(files[kind], header=header)
            if info is not None:
                valid[kind] = info
    if len(valid) == 2:
        a, b = valid['receipt'], valid['guide']
        if a.st_ino and b.st_ino:
            duplicate = (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
        else:
            try:
                duplicate = Path(files['receipt']).samefile(files['guide'])
            except OSError:
                return set(), True
        if duplicate:
            return set(), True
    return set(valid), False
