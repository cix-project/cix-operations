"""Identifier metadata only; no payload validation or decoding."""
from __future__ import annotations
import os, stat
from pathlib import Path
from typing import BinaryIO
MAX_METADATA_INPUT = 16 << 20
FORMATS = {magic: "native" for magic in (b"CIXG1",b"CIXG2",b"CIXM5",b"CIXM6",b"CIXF1",b"CIXB1",b"CIXZ1",b"CIXW1")}
FORMATS.update({b"CIXR1":"raw",b"CIXH1":"heterogeneous",b"CIXP\x01":"paq"})
def identify(frame: bytes) -> dict[str, object]:
    if len(frame)>MAX_METADATA_INPUT:
        raise ValueError("metadata input exceeds 16MiB limit")
    if len(frame)<5:
        raise ValueError("metadata input has a truncated identifier")
    prefix=frame[:5]
    if prefix not in FORMATS:
        raise ValueError("unsupported metadata archive identifier")
    return {"schema":"cix-identifier-metadata-v1","format":"CIXP1" if prefix==b"CIXP\x01" else prefix.decode("ascii"),"magic_hex":prefix.hex(),"family":FORMATS[prefix],"archive_bytes":len(frame),"integrity":"not_checked"}
def read_metadata(source: Path | None, stdin: BinaryIO) -> dict[str, object]:
    if source is None:
        return identify(stdin.read(MAX_METADATA_INPUT+1))
    fd=os.open(source,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("metadata input must be a regular file or standard input")
        if info.st_size>MAX_METADATA_INPUT:
            raise ValueError("metadata input exceeds 16MiB limit")
        with os.fdopen(fd,"rb",closefd=False) as stream:
            return identify(stream.read(MAX_METADATA_INPUT+1))
    finally:
        os.close(fd)
