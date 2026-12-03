#!/usr/bin/env python3
"""Gabarit de base du masque nadir (silhouette du porteur) : ellipse dans chaque lentille.
Une fois par boiiier/taille ; make_dyn_mask.py l'affine ensuite vue par vue.
Le porteur PORTE l'appareil -> sa silhouette est a la meme place dans le repere des lentilles
quelle que soit la rue. L'ellipse est reglee visuellement sur une vue de la serie.
Usage: make_op_mask.py [SRC] [OUT — par defaut op_mask_<empreinte calibration de SRC>.png]"""
import sys, cv2, numpy as np
from calib_fp import rig_calib, sha_of

src = sys.argv[1] if len(sys.argv) > 1 else \
    'brut/test/20250508_155446_Interval/Interval_20250508_155446_000006.JPG'
out = sys.argv[2] if len(sys.argv) > 2 else 'op_mask_%s.png' % sha_of(rig_calib(src))
H, W = cv2.imread(src).shape[:2]
S = W / 13888   # constantes reglees pleine frame 13888x6944 : mode demi-cadre -> tout scale par S
# (cx, cy, ax, ay) dans le repere de la lentille gauche (centre 3472,3472) ; droit = miroir
ELL = (3910, 6130, 1000, 950)   # 1250x1180 -> 1000x950 (2026-12-02 : l'excès en haut/latéral
                                 # ressortait en pics de faux-sol géants au rendu, reproche "mamelon")
HEAD = (3900, 5150, 850)          # cercle sur le haut de la tete (trou plus petit qu'une grande
                                  # ellipse, mais qui couvre le crane)
# ellipses bras/sac de vélo (fuite 2026-12-03 : avant-bras et sac vus en bas à gauche de la
# lentille droite, hors silhouette de marcheur) — non miroir, réglés par lentille.
ARMS = ((4300, 6300, 1150, 800), (9900, 6550, 1150, 560), (5150, 5450, 560, 360))
ELL = tuple(v * S for v in ELL)
HEAD = tuple(v * S for v in HEAD)
m = np.zeros((H, W), np.uint8)
HW = W // 2                                  # les deux lentilles sont cote a cote, meme orientation
for e in (ELL, (ELL[0] + HW, *ELL[1:])):
    cv2.ellipse(m, (int(e[0]), int(e[1])), (int(e[2]), int(e[3])), 0, 0, 360, 255, -1)
for e in ARMS:
    e = tuple(v * S for v in e)
    cv2.ellipse(m, (int(e[0]), int(e[1])), (int(e[2]), int(e[3])), 0, 0, 360, 255, -1)
for h in (HEAD, (HEAD[0] + HW, *HEAD[1:])):
    cv2.circle(m, (int(h[0]), int(h[1])), int(h[2]), 255, -1)
cv2.imwrite(out, m)
im = np.clip((cv2.imread(src).astype(np.float32) / 2.4)**1.7, 0, 255).astype(np.uint8)
cn, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
cv2.drawContours(im, cn, -1, (0, 0, 255), 10)
cv2.imwrite('/tmp/opencode/360-test/op_mask_ov.jpg',
            np.hstack((im[:, :W // 2][int(4200 * S):, int(1800 * S):int(5100 * S)],
                       im[:, W // 2:][int(4200 * S):, int(1800 * S):int(5100 * S)])))
print(out, int((m > 0).sum()) // 2, 'px/lentille')
