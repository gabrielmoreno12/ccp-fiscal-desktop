"""Small vector icons for the Desktop navigation and the batch toolbar."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Shared 24 px drawing space. No dependency on emoji fonts or OS theme packs.
PAPER = '<path fill="url(#paper)" stroke="#52749d" d="M5 2h10l4 4v16H5z"/><path d="M15 2v5h4M8 9h8M8 12h6" stroke="#5f80a4" fill="none"/>'
FOLDER = '<path fill="#efad35" stroke="#966326" d="M2 5h8l2 2h10v13H2z"/><path fill="url(#gold)" stroke="#bd8128" d="M1 9h22l-2 11H3z"/>'
SYMBOLS = {
    'sun': '<path stroke="#ffae19" stroke-width="2" d="M12 0v4m0 16v4M0 12h4m16 0h4M3 3l3 3m12 12 3 3M3 21l3-3M18 6l3-3"/><circle cx="12" cy="12" r="6" fill="url(#gold)" stroke="#ec9000"/><path d="M8 11q1-4 5-3" fill="none" stroke="#fff9cf" stroke-width="2"/>',
    'moon': '<path d="M15 2a10 10 0 1 0 7 13A9 9 0 0 1 15 2" fill="url(#blue)" stroke="#18367b"/><path d="M18 3v6m-3-3h6M8 10v4m-2-2h4" stroke="#ffbc18" stroke-width="2"/>',
    0: PAPER + '<path fill="#3ab055" d="M7 15h10v5H7z"/><path d="m10 17 1 1 3-2" fill="none" stroke="white"/>',
    1: '<path fill="url(#steel)" stroke="#486281" d="M10 1h4l1 4 4-1 2 3-3 3 4 1v4l-4 1 2 3-3 2-3-2-1 4H9l-1-4-4 1-2-3 3-3-4-1V9l4-1-2-3 3-2 3 2z"/><circle cx="12" cy="12" r="4" fill="#355680" stroke="white"/>',
    2: '<rect x="2" y="4" width="20" height="16" rx="2" fill="#233852" stroke="#82b2df"/><path d="M4 13h4l2-5 3 9 2-5h5" fill="none" stroke="#61ed9d" stroke-width="2"/>',
    3: '<path fill="url(#gold)" stroke="#996136" d="m2 7 10-5 10 5v11l-10 5-10-5z"/><path fill="#c27b2e" d="m12 12 10-5v11l-10 5z"/><path d="M2 7l10 5 10-5M7 5l10 5v5" fill="none" stroke="#fff4ba" stroke-width="2"/>',
    4: '<rect x="4" y="2" width="16" height="20" rx="2" fill="url(#steel)" stroke="#466382"/><path fill="#e3ffc6" stroke="#699050" d="M7 5h10v5H7z"/><path stroke="#25437b" stroke-width="2" d="M7 13h2m2 0h2m2 0h2M7 17h2m2 0h2"/><path stroke="#d25032" stroke-width="2" d="M15 17h2"/>',
    5: '<path d="M4 22V5l11-3v20M15 9h6v13h-6" fill="url(#steel)" stroke="#48648b"/><path stroke="#2157a0" stroke-width="2" d="M7 8h2m2 0h2m-6 4h2m2 0h2m-6 4h2m2 0h2m-4 5h3"/>',
    6: '<path d="M12 3v17M4 6h16M7 21h10" stroke="#986730" stroke-width="2"/><path d="m5 6-4 9h8zm14 0-4 9h8z" fill="none" stroke="#d09933"/><path d="M1 14a4 4 0 0 0 8 0m6 0a4 4 0 0 0 8 0" fill="#ecaa28"/><circle cx="12" cy="5" r="3" fill="url(#gold)"/>',
    7: '<path fill="url(#blue)" stroke="#184981" d="M2 10h20v11H2z"/><path fill="#ffe4a7" d="M3 11h18l-9 7z"/><path fill="#e1532e" stroke="white" d="M9 12V7H5l7-6 7 6h-4v5z"/>',
    8: '<path fill="url(#paper)" stroke="#996e36" d="M5 10 12 4l7 6v11H5z"/><path fill="#bd4324" stroke="#963312" d="M1 11 12 1l11 10-2 2-9-8-9 8z"/><path fill="#3874bd" d="M10 13h5v8h-5z"/><path fill="#53ad42" d="M1 19h8v3H1z"/>',
    9: '<circle cx="12" cy="12" r="10" fill="url(#paper)" stroke="#5492dc" stroke-width="2"/><path fill="none" stroke="#274c7a" stroke-width="2" d="M12 5v8l5 3"/><path stroke="#c52c27" d="m12 12-5 4"/>',
    10: FOLDER,
    11: '<rect x="2" y="2" width="20" height="20" rx="3" fill="url(#blue)" stroke="#285897"/><path fill="white" d="M10 5h4v8h5l-7 6-7-6h5z"/>',
    12: '<path fill="url(#paper)" d="M2 3h20v18H2z"/><path fill="#4381c7" d="M4 10h4v9H4z"/><path fill="#58b649" d="M10 5h4v14h-4z"/><path fill="#eb643c" d="M16 12h4v7h-4z"/>',
    13: '<rect x="2" y="4" width="20" height="17" rx="2" fill="url(#paper)" stroke="#4374af"/><path fill="#e05b49" d="M2 4h20v5H2z"/><path stroke="#4e89cf" d="M9 9v12m6-12v12M2 15h20"/><path fill="#37b458" d="M10 10h4v4h-4z"/>',
    14: '<path fill="url(#gold)" stroke="#ac7011" d="M12 2 23 21H1z"/><path fill="#5f3e16" d="M10 8h4l-1 7h-2zm1 9h2v2h-2z"/>',
    15: PAPER + '<path d="m8 16 4 4 10-11" stroke="#2bad49" fill="none" stroke-width="4"/>',
    16: PAPER + '<path d="M8 9h8M8 12h6M8 15h7" stroke="#5f80a4" fill="none"/><path fill="#3ab055" d="M7 16h10v4H7z"/>',
    'panel': '<path fill="url(#paper)" stroke="#416db2" d="M2 4h20v16H2z"/><path fill="url(#blue)" d="M3 5h7v14H3z"/><path stroke="#4e79c9" d="M12 8h7m-7 4h7m-7 4h5"/>',
    'backup': '<path fill="#766198" stroke="#483969" d="M2 2h18l2 3v17H2z"/><path fill="url(#paper)" d="M6 2h11v8H6zm0 12h12v7H6z"/><path fill="#4e4277" d="M13 3h3v5h-3z"/>',
    'search': '<circle cx="10" cy="10" r="7" fill="url(#paper)" stroke="#4a88c7" stroke-width="2"/><path d="m15 15 7 7" stroke="#3569ad" stroke-width="4"/>',
    'play': '<path fill="#3fb957" stroke="#1c7638" d="M5 2 21 12 5 22z"/>',
    'pause': '<path fill="#efb038" stroke="#915c12" d="M4 3h6v18H4zm10 0h6v18h-6z"/>',
    'stop': '<rect x="4" y="4" width="16" height="16" rx="2" fill="#eb604b" stroke="#982b25"/>',
    'retry': '<path fill="none" stroke="#529ae0" stroke-width="3" d="M20 13a8 8 0 1 1-2-6"/><path fill="#529ae0" d="M20 1v9h-9z"/>',
}


@lru_cache(maxsize=32)
def icon(key):
    defs = ''.join(f'<linearGradient id="{name}" x2="0%" y2="100%">'
                   f'<stop stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'
                   for name,a,b in [('paper','#ffffff','#cee3ff'), ('blue','#70caff','#215dc6'),
                                    ('gold','#fff89a','#f4a727'), ('steel','#e6f2ff','#78a3d9')])
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><defs>{defs}</defs>{SYMBOLS[key]}</svg>'
    canvas = QPixmap(48,48)
    canvas.fill(Qt.GlobalColor.transparent)
    with QPainter(canvas) as painter:
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
    return QIcon(canvas)
