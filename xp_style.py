"""Windows XP palettes. Control colors follow the supplied Luna and dark samples."""
from PySide6.QtGui import QColor, QFont, QPalette

LUNA = 'Windows XP – Luna Blue'
BLACK = 'Windows XP – Retro Black'
THEMES = (LUNA, BLACK)
PARTNER = {LUNA: BLACK, BLACK: LUNA}
DIVERGENCE = '#a10e08'


def migrate_theme(name):
    return BLACK if is_dark(name) else LUNA


def is_dark(name):
    return name in ('Escuro', BLACK)


def is_xp(name):
    return name in (LUNA, BLACK)


def gradient(*colors, horizontal=False):
    end = 'x2:1,y2:0' if horizontal else 'x2:0,y2:1'
    stops = ','.join(f'stop:{i/(len(colors)-1):.3f} {c}' for i,c in enumerate(colors))
    return f'qlineargradient(x1:0,y1:0,{end},{stops})'


def apply(app, dark, size, compact):
    if dark:
        bg, surface, alt, menu = '#1e2025', '#252830', '#2b2f39', '#23262e'
        line, edge, entry, outline = '#434957', '#3d4351', '#55627a', '#5d6a82'
        text, muted, link, active, soft = '#e6eaf2', '#aeb8cc', '#7bb0ff', '#2c5cc5', '#253657'
        panel, outline_nav, nav_text, category = '#1c2333', '#334263', '#c9d9f8', '#a8c8ff'
        pane = gradient('#1e2840', '#161e31')
        head = gradient('#2a3859', '#1f2b46', horizontal=True)
        title = gradient('#345395', '#1b3061', '#14244b')
        bar = gradient('#2e323c', '#23262e')
        button = gradient('#444b5b', '#303541', '#262a33')
        primary = gradient('#356acc', '#21458f')
        shine, danger = '#6c768c', '#ff9595'
    else:
        bg, surface, alt, menu = '#ece9d8', '#ffffff', '#f7f6f0', '#ece9d8'
        line, edge, entry, outline = '#aca899', '#c7c5b6', '#7f9db9', '#003c74'
        text, muted, link, active, soft = '#101010', '#555555', '#0046d5', '#316ac5', '#dce8fa'
        panel, outline_nav, nav_text, category = '#d6dff7', '#ffffff', '#164ea9', '#144ca4'
        pane = gradient('#7ba2e7', '#6375d6')
        head = gradient('#ffffff', '#c6d3f7', horizontal=True)
        title = ('qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #0997ff,stop:0.1 #0053ee,'
                 'stop:0.4 #0050ee,stop:0.88 #0066ff,stop:1 #003dd7)')
        bar = gradient('#fbfbf8', '#ece9d8')
        button = gradient('#ffffff', '#f0efea', '#e3e1d6', '#d6d2c2')
        primary = gradient('#e8f2ff', '#c6ddfb', '#b1d0fa', '#9bc2f8')
        shine, danger = '#ffffff', '#a81818'

    palette = app.palette()
    for role, color in dict(Window=bg, WindowText=text, Base=surface, AlternateBase=alt,
                            Text=text, Button=menu, ButtonText=text, Highlight=active,
                            HighlightedText='#ffffff', Link=link, PlaceholderText=muted).items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    font = QFont('Tahoma', size)
    font.setFamilies(['Tahoma','Verdana','Segoe UI','Arial'])
    app.setFont(font)
    pad = 4 if compact else 7
    small = max(9, size-1)
    key = (bool(dark), int(size), bool(compact))
    sheet = f"""
    QMainWindow, QDialog, QMessageBox, QStatusBar {{background:{bg};color:{text}}}
    QMenu, QToolTip {{background:{surface};color:{text};border:1px solid {outline};padding:3px}}
    QMenu::item {{padding:4px 24px 4px 8px}}
    QMenu::item:selected, QMenuBar::item:selected {{background:{active};color:white}}
    QMenuBar {{background:{menu};color:{text};padding:1px 4px}}
    QMenuBar::item {{padding:3px 9px}}
    QFrame#xpTitle {{background:{title};border-top:1px solid #5682cc;border-bottom:1px solid #173a84}}
    QFrame#xpTitle QLabel {{color:white;font-weight:bold}}
    QToolBar#xpTools {{background:{bar};border:0;border-top:1px solid {edge};
                       border-bottom:1px solid {line};padding:3px 6px;spacing:3px}}
    QToolBar::separator {{background:{line};width:1px;margin:3px}}
    QToolBar QToolButton {{border:1px solid transparent;padding:3px 5px;color:{text}}}
    QToolBar QToolButton:hover,QToolBar QToolButton:focus {{background:{soft};border:1px solid {entry}}}
    QToolBar QToolButton:pressed {{background:{active};color:white}}
    QStatusBar::item {{border:1px inset {line}}}
    QStatusBar QLabel {{padding:2px 8px;font-size:{small}pt}}
    QFrame#sidebar {{background:{pane};border-right:1px solid {outline_nav}}}
    QFrame#sidebar QScrollArea, QWidget#navCanvas, QFrame#sidebar QWidget#qt_scrollarea_viewport {{background:transparent}}
    QFrame#navGroup {{background:{panel};border:1px solid {outline_nav};
                     border-top-left-radius:6px;border-top-right-radius:6px}}
    QFrame#sidebar QPushButton#xpCategory {{background:{head};color:{category};font-weight:bold;
        border:none;border-top-left-radius:5px;border-top-right-radius:5px;
        padding:{pad+2}px 26px {pad+2}px 9px;text-align:left}}
    QFrame#sidebar QPushButton#xpCategory:hover,QFrame#sidebar QPushButton#xpCategory:focus {{color:{link};background:{soft}}}
    QFrame#sidebar QPushButton#terminalNav {{background:transparent;color:{nav_text};text-align:left;
        border:1px solid transparent;border-radius:2px;padding:{pad+1}px 7px;margin:0 4px}}
    QFrame#sidebar QPushButton#terminalNav:hover,QFrame#sidebar QPushButton#terminalNav:focus {{background:{soft};border-color:{entry}}}
    QFrame#sidebar QPushButton#terminalNav:checked {{background:{active};color:white;font-weight:bold}}
    QLabel#heading {{font-size:{size+4}pt;font-weight:bold;color:{link}}}
    QLabel#pgdasClockCaption {{color:{muted};font-weight:bold}}
    QLabel#pgdasClock {{font-family:Consolas,"Courier New",monospace;font-size:{size+8}pt;font-weight:bold;color:{link};padding:2px 8px}}
    QLabel#statsMuted, QLabel#xpHint {{color:{muted};font-size:{small}pt}}
    QLabel#statsTitle {{font-weight:bold;font-size:{size+1}pt}}
    QFrame#metric, QGroupBox {{border:1px solid {edge};border-radius:3px}}
    QGroupBox {{margin-top:0.7em}}
    QGroupBox::title {{subcontrol-origin:margin;left:10px;color:{link};padding:0 5px;font-weight:bold}}
    QFrame#metric {{background:{surface}}}
    QLabel#stat, QLabel#metricValue {{font-size:{size+4}pt;font-weight:bold;color:{link}}}
    QLabel#divergenceStat {{color:{link if dark else DIVERGENCE};font-size:{size+4}pt;font-weight:bold}}
    QLabel#highlight {{background:{soft};border:1px solid {entry};color:{text};padding:5px;font-weight:bold}}
    QPushButton, QToolButton {{background:{button};border:1px solid {outline};border-radius:3px;
                              padding:{pad}px 10px;color:{text}}}
    QPushButton#primary, QPushButton:checked {{background:{primary};color:{'white' if dark else '#053575'};font-weight:bold}}
    QPushButton#cancelBatch {{color:{danger};border-color:{danger}}}
    QPushButton:hover, QPushButton#primary:hover, QPushButton#cancelBatch:hover {{border-color:#edaa32;background:{soft};color:{text}}}
    QPushButton:focus, QPushButton#primary:focus, QToolButton:focus {{border-color:{link}}}
    QPushButton:pressed, QPushButton#primary:pressed {{background:{active};color:white}}
    QPushButton:disabled, QPushButton#primary:disabled, QPushButton#cancelBatch:disabled {{
        color:{muted};background:{menu};border-color:{line}}}
    QPushButton#dasMetric {{text-align:left;padding:6px 4px;background:{bar}}}
    QPushButton#dasMetric:checked,QPushButton#dasMetric:hover {{border-color:{link};background:{soft}}}
    QLineEdit, QSpinBox, QComboBox {{padding:{pad-1}px 5px}}
    QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QAbstractItemView {{
        background:{surface};color:{text};border:1px solid {entry};alternate-background-color:{alt};
        selection-background-color:{active};selection-color:white}}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QPlainTextEdit:disabled {{color:{muted}}}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{border-color:{link}}}
    QPlainTextEdit#xpConsole {{background:#0c0c0c;color:#f0f0f0;border:1px inset {entry};
        padding:4px;font-family:Consolas,"Courier New",monospace;font-size:{small}pt}}
    QTableView {{border:1px solid {line};gridline-color:{edge}}}
    QTableView#dasFrozen {{border:0}}
    QTableView::item {{border-right:1px solid {edge};border-bottom:1px solid {edge};padding:0 4px}}
    QHeaderView::section, QTableCornerButton::section {{background:{button};color:{text};font-weight:bold;
        border:0;border-right:1px solid {line};border-bottom:1px solid {line};
        border-top:1px solid {shine};padding:{pad}px 4px}}
    QTabWidget::pane {{border:1px solid {edge}}}
    QTabBar::tab {{background:{button};color:{text};border:1px solid {line};padding:{pad}px 12px}}
    QTabBar::tab:selected {{background:{surface};border-top:2px solid #e68b2c;color:{link}}}
    QProgressBar {{background:{surface};color:{text};border:1px inset {entry};text-align:center;padding:1px}}
    QProgressBar::chunk {{width:8px;margin-right:2px;background:{gradient('#7ee067','#24bc32','#189e28')}}}
    """
    # Reapplying the same large stylesheet while earlier offscreen windows are
    # still being destroyed has crashed Qt on Windows CI.
    if getattr(app, '_ccp_xp_style', None) != key or app.styleSheet() != sheet:
        app.setStyleSheet(sheet)
        app._ccp_xp_style = key
