"""Every file imported by the Bridge SW or listed in the manifest ships with the installer."""
from pathlib import Path
import json
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / 'chrome-bridge'
ISS = (ROOT / 'installer' / 'CCP.iss').read_text(encoding='utf-8')
INSTALLER_SMOKE = (ROOT / 'tests' / 'installer_smoke.ps1').read_text(encoding='utf-8')
INSTALAR = (ROOT / 'instalar.ps1').read_text(encoding='utf-8')


def _imported_scripts():
    background = (BRIDGE / 'background.js').read_text(encoding='utf-8')
    names = set(re.findall(r"""importScripts\(\s*['"]([^'"]+)['"]\s*\)""", background))
    manifest = json.loads((BRIDGE / 'manifest.json').read_text(encoding='utf-8'))
    names.add(manifest['background']['service_worker'])
    names.add(manifest['action']['default_popup'])
    popup = (BRIDGE / 'popup.html').read_text(encoding='utf-8')
    names.update(re.findall(r"""<script src=["']([^"']+)["']""", popup))
    monitor = (BRIDGE / 'monitor.html').read_text(encoding='utf-8')
    names.update(re.findall(r"""<script src=["']([^"']+)["']""", monitor))
    names.update(re.findall(r"""href=["']([^"']+\.css)["']""", popup + monitor))
    return names


class BridgePackagingTests(unittest.TestCase):
    def test_imported_and_manifest_files_exist(self):
        for name in sorted(_imported_scripts()):
            self.assertTrue((BRIDGE / name).is_file(), name)

    def test_installer_ships_imported_and_manifest_files(self):
        for name in sorted(_imported_scripts()):
            self.assertIn(
                f'..\\chrome-bridge\\{name}',
                ISS,
                f'{name} missing from installer/CCP.iss extension-update list',
            )
            self.assertTrue((BRIDGE / name).is_file(), name)

    def test_source_installer_copies_extension_scripts(self):
        self.assertIn("$_.Extension -in '.js','.css','.html','.json'", INSTALAR)
        self.assertIn("$_.Extension -in '.css','.html','.js','.json'", INSTALLER_SMOKE)
        self.assertIn('reinf_pdf.js', ISS)
