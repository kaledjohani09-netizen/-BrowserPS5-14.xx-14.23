#!/usr/bin/env python3
"""Extract the xz-compressed release tar embedded in the official rc17 ELF."""
import argparse
import io
import lzma
import shutil
import tarfile
from pathlib import Path, PurePosixPath

MAGIC = b"\xfd7zXZ\x00"

def find_payload(blob: bytes) -> bytes:
    offset = 0
    failures = []
    while True:
        offset = blob.find(MAGIC, offset)
        if offset < 0:
            break
        try:
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=1024 * 1024 * 1024)
            payload = decoder.decompress(blob[offset:])
            if decoder.eof:
                with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
                    if archive.getmembers():
                        return payload
        except (lzma.LZMAError, tarfile.TarError, EOFError) as exc:
            failures.append(str(exc))
        offset += len(MAGIC)
    raise RuntimeError("No complete xz-compressed release tar found in ELF" + (": " + "; ".join(failures[-3:]) if failures else ""))

def safe_extract(payload: bytes, destination: Path) -> int:
    destination.mkdir(parents=True, exist_ok=True)
    count = 0
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        for member in archive.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise RuntimeError(f"Unsafe archive path: {member.name}")
            if member.name in seen:
                raise RuntimeError(f"Duplicate archive path: {member.name}")
            seen.add(member.name)
            if not member.isfile():
                raise RuntimeError(f"Unexpected non-regular archive entry: {member.name}")
            if path.parts[0] == "data":
                if path.parts[:3] != ("data", "homebrew", "PPSA97024"):
                    raise RuntimeError(f"Unexpected title path: {member.name}")
            elif path.parts[0] == "user":
                if path.parts[:2] != ("user", "homebrew"):
                    raise RuntimeError(f"Unexpected shared-runtime path: {member.name}")
            else:
                raise RuntimeError(f"Unexpected archive root: {member.name}")
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise RuntimeError(f"Cannot read archive entry: {member.name}")
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            target.chmod(member.mode & 0o777)
            count += 1
    return count

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("elf", type=Path)
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    blob = args.elf.read_bytes()
    payload = find_payload(blob)
    count = safe_extract(payload, args.stage)
    print(f"Extracted {count} verified regular files from the embedded rc17 release pack into {args.stage}")

if __name__ == "__main__":
    main()
