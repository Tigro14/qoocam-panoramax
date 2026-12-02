#!/usr/bin/env python3
"""Overlay du masque nadir effectif (apres warp equirect) sur une sortie, pour validation.
Usage: show_mask.py SRC_JPG OPM_PNG SORTIE_JPG OUT_PNG"""
import sys, glob
import cv2, numpy as np

src_f, opm_f, out_f, dst = sys.argv[1:5]
m = np.load('/tmp/opencode/360-test/maps.npz')
Lu, Lv, Ru, Rv = (m[k].astype(np.float32) for k in ('Lu', 'Lv', 'Ru', 'Rv'))
op = cv2.imread(opm_f, 0) > 96
H = out_f and cv2.imread(out_f, 0).shape
mask = np.zeros((6944, 13888), np.uint8)
ys, xs = np.where(op)
mask[ys, xs] = 1
nm = cv2.remap(mask, Lu, Lv, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT) \
   + cv2.remap(mask, Ru, Rv, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
nm = (nm > 0).astype(np.uint8)
out = cv2.imread(out_f)
out[nm > 0] = (0.55 * out[nm > 0] + 0.45 * np.array([0, 0, 255])).astype(np.uint8)
cnt, lab2 = cv2.connectedComponents(nm)
for i in range(1, cnt):
    b = (lab2 == i).astype(np.uint8)
    b = cv2.dilate(b, np.ones((3, 3), np.uint8)) - b
    out[b > 0] = [0, 255, 255]
cv2.imwrite(dst, out)
print('trou %d px (base ~16.08M)' % nm.sum())
