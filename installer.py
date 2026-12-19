"""Windows PC Installer for VENDOR MANAGEMENT SYSTEM (VMS)."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

APP_NAME = "VMS - Vendor Management"
APP_VERSION = "2.1.0"
PUBLISHER = "VMS"
EXE_NAME = "VMS.exe"


def _msgbox(title: str, text: str, flags: int = 0x40) -> int:
    return ctypes.windll.user32.MessageBoxW(0, text, title, flags)


def _install_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    return Path(local_app) / "Programs" / "VMS"


def _desktop_shortcut() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop" / f"{APP_NAME}.lnk"


def _start_menu_dir() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "VMS"


def _create_shortcut(lnk_path: Path, target_exe: Path, work_dir: Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        f'$s=(New-Object -COM WScript.Shell).CreateShortcut("{lnk_path}");'
        f'$s.TargetPath="{target_exe}";'
        f'$s.WorkingDirectory="{work_dir}";'
        f'$s.Description="{APP_NAME}";'
        f'$s.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True)


def _register_uninstall(install_dir: Path, uninstaller_exe: Path) -> None:
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VMS_Vendor_Management"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller_exe}" --uninstall')
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def _uninstall() -> None:
    install_dir = _install_dir()
    for lnk in (_desktop_shortcut(), _start_menu_dir() / f"{APP_NAME}.lnk"):
        if lnk.exists():
            lnk.unlink()
    sm_dir = _start_menu_dir()
    if sm_dir.exists():
        shutil.rmtree(sm_dir, ignore_errors=True)
    if install_dir.exists():
        shutil.rmtree(install_dir, ignore_errors=True)
    try:
        winreg.DeleteKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VMS_Vendor_Management",
        )
    except FileNotFoundError:
        pass
    _msgbox("VMS Uninstalled", f"{APP_NAME} has been removed from this PC.", 0x40)


def _install() -> None:
    res_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent / "dist"))
    bundled_exe = res_dir / EXE_NAME
    if not bundled_exe.exists():
        _msgbox("Install Error", f"Bundled {EXE_NAME} not found.", 0x10)
        sys.exit(1)

    install_dir = _install_dir()
    install_dir.mkdir(parents=True, exist_ok=True)
    target_exe = install_dir / EXE_NAME
    shutil.copy2(bundled_exe, target_exe)

    uninstaller_exe = install_dir / "VMS_Setup.exe"
    if getattr(sys, "frozen", False):
        shutil.copy2(Path(sys.executable), uninstaller_exe)

    _create_shortcut(_desktop_shortcut(), target_exe, install_dir)
    _create_shortcut(_start_menu_dir() / f"{APP_NAME}.lnk", target_exe, install_dir)
    _register_uninstall(install_dir, uninstaller_exe if uninstaller_exe.exists() else target_exe)

    # 0x24 = MB_YESNO | MB_ICONQUESTION
    res = _msgbox(
        "VMS Installation Complete",
        f"{APP_NAME} v{APP_VERSION} has been installed successfully!\n\n"
        f"Location: {install_dir}\n"
        "Shortcuts added to Desktop and Start Menu.\n\n"
        "Do you want to launch VMS now?",
        0x24,
    )
    if res == 6:  # IDYES
        subprocess.Popen([str(target_exe)], cwd=str(install_dir))


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        _uninstall()
    else:
        _install()
