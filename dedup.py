#!/usr/bin/env python3
"""Dedoublonnage geographique : une vue a moins de MIN_M de la derniere gardee est un
doublon (feu rouge, arret). Renomme en .rej.JPG comme le tri flou -> pipeline.sh l'ignore.
Usage: dedup.py [--apply] 'brut/SEQ/Interval_*.JPG'"""
import sys, glob, math, os
import subprocess

MIN_M = 3.0
args = [a for a in sys.argv[1:] if a != '--apply']
do = '--apply' in sys.argv
files = [f for f in sorted(glob.glob(args[0])) if not f.endswith('.rej.JPG')]
out = subprocess.run(['exiftool', '-f', '-n', '-p', '$GPSLatitude $GPSLongitude'] + files,
                     capture_output=True, text=True).stdout.splitlines()

def dist(a, b):
    r = math.radians
    h = (math.sin(r(b[0] - a[0]) / 2) ** 2 +
         math.cos(r(a[0])) * math.cos(r(b[0])) * math.sin(r(b[1] - a[1]) / 2) ** 2)
    return 2 * 6371e3 * math.asin(math.sqrt(h))

last, kept, dup = None, 0, 0
for f, l in zip(files, out):
    t = l.split()
    if len(t) != 2:                                   # pas de GPS : pas jugeable, on garde
        kept += 1
        continue
    p = float(t[0]), float(t[1])
    if last is not None and dist(last, p) < MIN_M:
        dup += 1
        print('doublon (%.1f m) : %s' % (dist(last, p), f))
        if do:
            os.rename(f, f[:-4] + '.rej.JPG')
    else:
        last = p
        kept += 1
print('%d gardées / %d doublon(s)%s' % (kept, dup, '' if do else ' — test sans --apply'))
