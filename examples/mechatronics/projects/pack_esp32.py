"""Cut the empty end off a 4 MB flash image: pack_esp32.py <merged.bin> <out.bin>."""
import sys

data = open(sys.argv[1], "rb").read().rstrip(b"\xff")
open(sys.argv[2], "wb").write(data + b"\xff" * (-len(data) % 4096))
