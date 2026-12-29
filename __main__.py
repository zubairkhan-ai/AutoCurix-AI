"""Install from the downloaded ZIP without relying on an extraction directory."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

from apply_autocurix import CHANGES, install


if sys.argv[1:] not in ([], ["--open"]):
    raise SystemExit("Use no argument for install only or --open to install and launch AutoCurix AI.")

try:
    archive = Path(sys.argv[0]).resolve()
    if archive.is_dir():
        install()
    else:
        with TemporaryDirectory(prefix="autocurix_install_") as folder, zipfile.ZipFile(archive) as z:
            source = Path(folder).resolve()
            for name in CHANGES:
                file = source / name
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_bytes(z.read("AutoCurix_AI/" + name))
            install(source)
except (KeyError, OSError, ValueError, zipfile.BadZipFile) as error:
    raise SystemExit(f"Stopped. {error}") from None

if sys.argv[1:]:
    import subprocess
    sys.stdout.flush()
    try:
        raise SystemExit(subprocess.run([sys.executable, '-m', 'autocurix']).returncode)
    except KeyboardInterrupt:
        pass
