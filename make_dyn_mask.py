#!/usr/bin/env python3
"""Masque nadir DYNAMIQUE par vue (v26, accepte 2026-12-02 sur 000053/000138).
Noyau = p90 temporel < 30 (vetements/rig, jamais eclairer) OUVERT a 301 : l'ouverture
tue le pont qui soude l'ombre portee de l'operateur (fixe lui aussi dans le repere lentille)
au corps -> plus de protuberance sur la voiture noire (reproche 000053/000034).
= noyau dilate 121, U (composantes sombre<40 de CETTE vue soudees au corps, a <=401 px du noyau)
U ellipse crane (780x760 @ L 3990,5500, couvre les meches) -> borne par le masque geometrique.
shortcut: suppose porteur plus sombre que la moyenne des rues ; si vetements clairs, monter
le seuil du p90 (ou revenir a op_mask_<serie>.png). La manche/le sac trop excentres peuvent
rester hors masque (v26 serree, choix utilisateur) -> verifier au rendu.
Usage: make_dyn_mask.py GLOB [BASE_MASK]"""
import sys, glob, os
import cv2, numpy as np

files = sorted(glob.glob(sys.argv[1]))
base_f = sys.argv[2] if len(sys.argv) > 2 else 'op_mask_mai2025.png'
n = len(files)
assert n >= 7, 'il faut assez de vues pour un p90 stable'
base = cv2.imread(base_f, 0) > 96

_, _, objs, _ = cv2.connectedComponentsWithStats(base.astype(np.uint8), 8)
boxes = [(x, y, x + w, y + h) for x, y, w, h, _ in objs[1:] if w * h > 100000]
print('ilots du masque de base:', boxes)

yy_, xx_ = np.mgrid[0:base.shape[0], 0:base.shape[1]]
E = np.zeros(base.shape, bool)                      # crane + meches, fixe en repere lentille
for hx in (3990, 3990 + 6944):
    E |= ((xx_ - hx) / 780)**2 + ((yy_ - 5500) / 760)**2 < 1.0
E &= base

refs = [np.zeros(base.shape, np.uint8) for _ in files]
for (c0, r0, c1, r1) in boxes:
    lums = np.stack([np.median(cv2.imread(f)[r0:r1, c0:c1], -1) for f in files])  # 1 decodage/vue
    bb = base[r0:r1, c0:c1]
    Eb = E[r0:r1, c0:c1]
    p90 = cv2.GaussianBlur(np.percentile(lums, 90, axis=0), (0, 0), 15)
    core = cv2.morphologyEx((p90 < 30).astype(np.uint8), cv2.MORPH_OPEN, np.ones((301, 301), np.uint8))
    coreb = cv2.dilate(core, np.ones((121, 121), np.uint8))
    wide = cv2.dilate(core, np.ones((401, 401), np.uint8)) | \
        cv2.dilate((Eb & bb).astype(np.uint8), np.ones((51, 51), np.uint8))
    for i in range(n):
        dark = cv2.morphologyEx((lums[i] < 40).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((301, 301), np.uint8))
        nl, lab = cv2.connectedComponents(dark, 8)
        keep = np.isin(lab, np.unique(lab[((coreb > 0) | Eb) & (dark > 0)])) & (lab > 0)
        refs[i][r0:r1, c0:c1] = (coreb > 0) | (keep & (wide > 0) & bb) | (Eb & bb)
    del lums, p90, core, coreb, wide

for f, ref in zip(files, refs):
    up = cv2.morphologyEx(ref, cv2.MORPH_CLOSE, np.ones((301, 301), np.uint8))   # trou PLEIN
    inv = (1 - up).astype(np.uint8)
    cv2.floodFill(inv, None, (0, 0), 1)               # ce qui reste a 0 = trous clos dans le corps
    up |= (inv == 0)
    up = cv2.GaussianBlur(up, (0, 0), 40) > 0.5       # contour lisse, pas en dents de scie
    up |= E
    up &= base
    cv2.imwrite(os.path.splitext(f)[0] + '.opm.png', up * 255)
    print(os.path.splitext(f)[0] + '.opm.png', 'base %d -> dyn %d px (%.0f%%)' %
          (base.sum(), up.sum(), 100 * up.sum() / base.sum()))
