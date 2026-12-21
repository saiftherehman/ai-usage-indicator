"""Entry point of the Windows app, AI-Usage-Indicator.exe (built by build_exe.py).

Run from its install folder it is the tray app. Run from anywhere else, such
as the Downloads folder, it opens the setup window; with --uninstall (what
Settings > Apps runs) it opens the removal window.
"""
import sys

import winsetup


def main():
    if "--uninstall" in sys.argv:
        import setup_window
        setup_window.run("uninstall")
    elif getattr(sys, "frozen", False) and not winsetup.running_installed_copy():
        import setup_window
        setup_window.run("install")
    else:
        import usage_tray
        usage_tray.main()


if __name__ == "__main__":
    main()
