#!/usr/bin/env python3
"""Auto-test du parseur de calibration EXIF (logique la plus fragile de blend_stitch : ancrage
octets 13888/6944 dans le blob LENS=), sur les vraies images des series.
Usage: test_calib.py"""
import subprocess
import cv2
import numpy as np
from calib_fp import rig_calib

for f, y0, y1 in [('brut/test/20250508_155446_Interval/Interval_20250508_155446_000006.JPG', 179.5, 180.0),
                  ('brut/test/20261129_165755_Interval/Interval_20261129_165756_000001.JPG', 179.5, 180.0)]:
    c = rig_calib(f)
    assert c, f'parse echoue sur {f}'
    assert 10300 < c['cx'] < 10500, f'{f}: cx={c["cx"]}'
    assert 3400 < c['cy'] < 3550, f'{f}: cy={c["cy"]}'
    assert 2100 < c['f'] < 2200, f'{f}: f={c["f"]}'
    assert y0 < c['yaw'] < y1, f'{f}: yaw={c["yaw"]}'
    assert abs(c['R'] @ c['R'].T - np.eye(3)).max() < 5e-3
print('OK: calibration usine lisible et dans les bornes sur les 2 series')

# Regression 2026-12-03 : mode demi-cadre 6944x3472 -> blend_stitch doit scaler la calibration
# (le blob LENS= reste ancre 13888x6944) et finir sans IndexError. Sortie minuscule = test rapide.
out = '/tmp/opencode/360-test/blend/halfres_test.jpg'
subprocess.run(['python3', 'blend_stitch.py',
                'brut/test/20261203_133843_Interval/Interval_20261203_133843_000001.JPG',
                out, '640', '320'], check=True)
im = cv2.imread(out)
assert im is not None and im.shape[:2] == (320, 640) and im.std() > 5, 'stitch demi-cadre invalide'
print('OK: stitch demi-cadre 6944x3472')
