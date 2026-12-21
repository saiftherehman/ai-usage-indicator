"""Build the Windows app, dist/AI-Usage-Indicator.exe, on Windows:

    py -m pip install --only-binary :all: --require-hashes -r requirements.txt -r requirements-build.txt
    py build_exe.py

It draws the icon, writes the file details Windows shows under Properties,
runs PyInstaller and prints the file's size and SHA-256.
"""
import hashlib
import sys
from pathlib import Path

import PyInstaller.__main__

import winsetup
from usage_tray import draw_marks

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
DIST = HERE / "dist"
NUMBERS = (int(winsetup.VERSION), 0, 0, 0)

VERSION_INFO = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={NUMBERS}, prodvers={NUMBERS}),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{winsetup.PUBLISHER}'),
      StringStruct('FileDescription', '{winsetup.NAME}'),
      StringStruct('FileVersion', '{winsetup.VERSION}'),
      StringStruct('ProductName', '{winsetup.NAME}'),
      StringStruct('ProductVersion', '{winsetup.VERSION}'),
      StringStruct('LegalCopyright', 'MIT License'),
      StringStruct('OriginalFilename', '{winsetup.EXE_NAME}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main():
    if sys.platform != "win32":
        sys.exit("Build the Windows app on Windows.")
    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "app.ico"
    draw_marks(["blue"]).save(icon, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])
    version = BUILD / "version.txt"
    version.write_text(VERSION_INFO, encoding="utf-8")
    PyInstaller.__main__.run([
        str(HERE / "app.py"), "--onefile", "--windowed", "--noconfirm", "--clean",
        "--name", Path(winsetup.EXE_NAME).stem, "--icon", str(icon), "--version-file", str(version),
        "--paths", str(HERE), "--hidden-import", "pystray._win32",
        "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD),
    ])
    exe = DIST / winsetup.EXE_NAME
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (DIST / f"{winsetup.EXE_NAME}.sha256").write_text(f"{digest}  {winsetup.EXE_NAME}\n", encoding="utf-8")
    print(f"{exe}  {exe.stat().st_size / 1e6:.1f} MB\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
