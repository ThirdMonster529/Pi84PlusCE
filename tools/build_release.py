#!/usr/bin/env python3
"""Build the two calculator slots, fixed launcher and runtime archive."""
import importlib.util
import base64
import re
import shutil
import subprocess
import tempfile
import tarfile
import zlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PI=ROOT/"pi"
CALC=ROOT/"calculator"
RELEASE=ROOT/"release"
spec=importlib.util.spec_from_file_location("format",PI/"pi84/release_format.py")
fmt=importlib.util.module_from_spec(spec);spec.loader.exec_module(fmt)


def main():
    version=re.search(r'__version__\s*=\s*"([^"]+)"',(PI/"pi84/__init__.py").read_text())[1]
    value=fmt.version_number(version)
    (PI/"VERSION").write_text(version+"\n")
    (CALC/"src/version.h").write_text(
        '#ifndef PI84_VERSION_H\n#define PI84_VERSION_H\n'
        f'#define PI84_VERSION 0x{value:06x}UL\n#define PI84_VERSION_STR "{version}"\n'
        '#ifndef PI84_SLOT\n#define PI84_SLOT 0\n#endif\n#endif\n')
    RELEASE.mkdir(exist_ok=True)
    (PI/"calculator").mkdir(exist_ok=True)
    for i,name in enumerate(("P84A","P84B")):
        subprocess.run(["make","clean"],cwd=CALC,check=True)
        subprocess.run(["make","-j2",f"NAME={name}",f"PI84_SLOT={i}"],cwd=CALC,check=True)
        file=CALC/"bin"/(name+".8xp")
        raw=fmt.ti_payload(file.read_bytes(),i)
        shutil.copyfile(file,RELEASE/file.name)
        shutil.copyfile(file,PI/"calculator"/file.name)
        if i==0:
            (CALC/"launcher/src/initial.h").write_text(
                f"#define INITIAL_VERSION 0x{value:06x}UL\n#define INITIAL_SIZE {len(raw)}\n#define INITIAL_CRC 0x{zlib.crc32(raw)&0xffffffff:08x}UL\n")
    subprocess.run(["make","clean"],cwd=CALC/"launcher",check=True)
    subprocess.run(["make","-j2"],cwd=CALC/"launcher",check=True)
    shutil.copyfile(CALC/"launcher/bin/PI84.8xp",RELEASE/"PI84.8xp")
    (PI/"pi84/native_assets.py").write_text(
        "# Generated from the matching release; included in signed runtime.\n"
        "LAUNCHER = "+repr(base64.b64encode((RELEASE/"PI84.8xp").read_bytes()).decode("ascii"))+"\n"
        "CLIBS = "+repr(base64.b64encode((RELEASE/"clibs.8xg").read_bytes()).decode("ascii"))+"\n")
    shutil.copyfile(PI/"pi84/release_format.py",PI/"bootstrap/release_format.py")
    with tarfile.open(RELEASE/fmt.ASSET,"w:gz") as tar:
        for f in [PI/"VERSION",*sorted((PI/"pi84").glob("*.py")),*sorted((PI/"calculator").glob("*.8xp"))]:
            tar.add(f,arcname=f.relative_to(PI).as_posix(),recursive=False)
    with tempfile.TemporaryDirectory() as destination:
        fmt.extract_runtime((RELEASE/fmt.ASSET).read_bytes(),destination,version)
    print("Built calculator slots, launcher and OTA runtime",version)

if __name__=="__main__":main()
