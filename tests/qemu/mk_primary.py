#!/usr/bin/env python3
"""Creates the 'primary drive' for the safety test: a GPT disk with an EFI partition and a Linux partition holding known data, no root needed."""
import os, struct, sys, uuid, zlib, hashlib
p = sys.argv[1]; size = 8 * 1024**3
with open(p, "wb") as f: f.truncate(size)
