"""Launch the optional Windows update client without blocking the application."""
import os
from pathlib import Path
import subprocess
import sys


def launch_update(action, product, line, version):
    if action not in {"settings", "check-ui", "auto"}:
        raise ValueError("未知更新操作。")
    root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    if not getattr(sys, "frozen", False) and root.name == "app":
        root = root.parent
    candidates = [root / "Updater" / "MxToolsUpdate.exe"]
    if "LOCALAPPDATA" in os.environ:
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "MxTools" / "UpdateClient" / "MxToolsUpdate.exe")
    helper = next((path for path in candidates if path.is_file()), None)
    if os.name != "nt" or helper is None:
        if action == "auto":
            return
        raise OSError("请先安装随本版提供的 MxTools 更新组件，然后再打开更新设置。")
    try:
        subprocess.Popen([str(helper), action, "--app", product, "--line", line, "--current-version",
                          version, "--wait-pid", str(os.getpid())], cwd=helper.parent,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        if action != "auto":
            raise
