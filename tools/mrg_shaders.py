#!/usr/bin/env python3
"""Adds every pixel shader of the game's media/shader.mrg to the shader dumps the Switch build translates.

A trace run dumps only the shaders of the scenes it draws, and the deko3d backend drops each draw whose shader has no
DKSH (gh_log.txt: "no DKSH for PS ..."). The archive holds the pixel shaders byte for byte as the game loads them. Its
vertex shaders are left out: Direct3D patches their vertex fetches at run time, so only a run gives their final code.

    python3 tools/mrg_shaders.py [shader.mrg] [dump dir]      (WSL, as root, after tools/wsl-linux.sh: it links that
                                                               build's SDK objects; then run switch/build.sh)

Shaders that a run already dumped are the check: the archive's copy must give the same two files.
"""
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mrg import Mrg

ROOT = os.environ.get('GH_ROOT', '/root/gh')
BUILD = f'{ROOT}/src/out/build/linux-amd64-release'
OBJ = 'rexglue-sdk/src/graphics/CMakeFiles/rexgpu-xenos.dir'
LIB = f'{ROOT}/rexglue-sdk/out/linux-amd64'


def ucode_hash(data):
    """src/gpu/ucode_hash.h: FNV-1a over the guest's bytes."""
    h = 1469598103934665603
    for b in data:
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def pixel_shaders(path):
    """Shader container: BE u32 flags (bit 0 = vertex), header size, ..., [6] = offset of (code offset, code size)."""
    m = Mrg(path)
    for i in range(m.n):
        d = m.get(i)
        head = struct.unpack('>7I', d[:28])
        if head[0] >> 1 != 0x102A1100 >> 1:
            raise SystemExit(f'entry {i} is not a shader container: {head[0]:08X}')
        if head[0] & 1:
            continue
        start, size = struct.unpack('>2I', d[head[6]:head[6] + 8])
        code = d[head[1] + start:head[1] + start + size]
        yield f'shader_{ucode_hash(code):016X}.ucode', struct.pack(f'<{size // 4}I', *struct.unpack(f'>{size // 4}I', code))


def build_disassembler(out):
    """tools/ucode_disasm.cpp with the flags and the objects of the Linux build's GPU plugin."""
    cmd = subprocess.run(['ninja', '-t', 'commands', f'{OBJ}/pipeline/shader/shader.cpp.o'], cwd=BUILD, check=True,
                         capture_output=True, text=True).stdout.splitlines()[-1]
    subprocess.run(f'{re.sub(" -MD .*", "", cmd)} -c {HERE}/ucode_disasm.cpp -o {out}.o', shell=True, cwd=BUILD, check=True)
    objects = [f'{OBJ}/{o}.cpp.o' for o in ('pipeline/shader/shader', 'pipeline/shader/translator',
                                            'pipeline/shader/translator_disasm', 'format/ucode', 'registers', 'flags')]
    subprocess.run([cmd.split()[0], '-o', out, f'{out}.o', *objects, f'-L{LIB}', '-lrexruntime', f'-Wl,-rpath,{LIB}'],
                   cwd=BUILD, check=True)


def main():
    archive = sys.argv[1] if len(sys.argv) > 1 else f'{ROOT}/game/media/shader.mrg'
    dumps = sys.argv[2] if len(sys.argv) > 2 else f'{ROOT}/shaders_trace'
    shaders = dict(pixel_shaders(archive))
    with tempfile.TemporaryDirectory() as tmp:
        for name, code in shaders.items():
            open(f'{tmp}/{name}.bin.frag', 'wb').write(code)
        build_disassembler(f'{tmp}/ucode_disasm')
        subprocess.run([f'{tmp}/ucode_disasm', *(f'{tmp}/{n}.bin.frag' for n in shaders)], check=True)
        files = {f: open(f'{tmp}/{f}', 'rb').read() for n in shaders for f in (f'{n}.bin.frag', f'{n}.frag')}
    known = [f for f in files if os.path.exists(f'{dumps}/{f}')]
    wrong = [f for f in known if open(f'{dumps}/{f}', 'rb').read() != files[f]]
    if wrong or not known:
        raise SystemExit(f'nothing written: {len(known)} files to compare with, different: {wrong}')
    new = [f for f in files if f not in known]
    for f in new:
        open(f'{dumps}/{f}', 'wb').write(files[f])
    print(f'{len(shaders)} pixel shaders in the archive, {len(known) // 2} already dumped (identical), {len(new) // 2} added to {dumps}')


if __name__ == '__main__':
    main()
