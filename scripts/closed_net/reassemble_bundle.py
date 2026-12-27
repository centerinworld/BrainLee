#!/usr/bin/env python3
import argparse, re
from pathlib import Path
def reassemble(parts_dir, output):
    ps=sorted(Path(parts_dir).glob("*-part*of*.tar"), key=lambda p:int(re.search(r"-part(\d+)of",p.name).group(1)))
    if not ps: raise ValueError("no bundle parts")
    total=int(re.search(r"of(\d+)\.tar$",ps[0].name).group(1))
    if len(ps)!=total: raise ValueError("missing bundle part")
    Path(output).write_bytes(b"".join(p.read_bytes() for p in ps)); return output
if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("parts_dir"); p.add_argument("output"); a=p.parse_args(); print(reassemble(a.parts_dir,a.output))
