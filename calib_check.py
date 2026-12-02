#!/usr/bin/env python3
"""Verrou de calibration, appelle automatiquement par pipeline.sh et qc10.sh :
une serie doit disposer du masque nadir regle pour SON empreinte de calibration usine
(hash des flottants du blob EXIF LENS=, nom des fichiers op_mask_<sha>.png). Empreinte
inconnue = boitier repare ou modules changes (reparation 2025->2026 : yaw inter-axes
179,90 -> 179,97 deg) -> retuner le masque avant de batcher, voir DEVELOPERS.md.
Usage: calib_check.py 'brut/SEQ/Interval_*.JPG'"""
import glob, os, sys
from calib_fp import rig_calib, sha_of

fs = sorted(glob.glob(sys.argv[1])) if len(sys.argv) > 1 else []
if not fs:
    sys.exit("usage: calib_check.py 'brut/SEQ/Interval_*.JPG'")
cal = rig_calib(fs[0])
if not cal:
    sys.exit(f"calibration usine LENS= absente/illisible sur {fs[0]}")
shas = {sha_of(rig_calib(f)) for f in (fs[0], fs[-1])}
if len(shas) > 1:
    print(f"DERIVE DE CALIBRATION DANS LA SERIE : {os.path.basename(fs[0])} != {os.path.basename(fs[-1])}")
    sys.exit(1)
sha = shas.pop()
mask = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'op_mask_{sha}.png')
if os.path.exists(mask):
    print(f"calibration {sha} (yaw inter-axes {cal['yaw']:.3f} deg) -> masque nadir {os.path.basename(mask)}")
else:
    print(f"AUCUN masque nadir regle pour la calibration {sha} (yaw inter-axes {cal['yaw']:.3f} deg)")
    print("  boitier repare / modules changes ? faire : qc10.sh, puis make_op_mask.py (le nom du")
    print("  fichier se derive tout seul), puis relancer — details dans DEVELOPERS.md")
    sys.exit(1)
