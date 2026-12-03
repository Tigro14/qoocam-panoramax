#!/usr/bin/env python3
"""Masque nadir par vue : affine la silhouette de l'operateur sous l'appareil, a lancer
sur toute une sequence AVANT pipeline.sh ; ecrit un .opm.png cote de chaque JPG source,
que blend_stitch.py releve automatiquement. Il faut >= 7 vues (stat p90 sur la serie).
Usage: make_dyn_mask.py 'brut/SEQ/Interval_*.JPG' [masque de base — par defaut celui de
l'empreinte de la serie, op_mask_<sha>.png]
Details internes (v26, accepte 2026-12-02 sur 000053/000138) :
Noyau = p90 temporel < 30 (vetements/rig, jamais eclairer) OUVERT a 301 : l'ouverture
tue le pont qui soude l'ombre portee de l'operateur (fixe lui aussi dans le repere lentille)
au corps -> plus de protuberance sur la voiture noire (reproche 000053/000034).
= noyau dilate 121, U (composantes sombre<40 de CETTE vue soudees au corps, a <=401 px du noyau)
U ellipse crane (780x760 @ L 3990,5500, couvre les meches) -> borne par le masque geometrique.
shortcut: suppose porteur plus sombre que la moyenne des rues ; si vetements clairs, monter
le seuil du p90 (ou revenir a op_mask_<serie>.png). La manche/le sac trop excentres peuvent
rester hors masque (v26 serree, choix utilisateur) -> verifier au rendu.
NOTE: l'ellipse crane doit rester coherente avec les disques HEAD de blend_stitch.py
(~L159, 3900/10844, 5150 r850) : c'est la MEME tete, changer l'un sans l'autre = tete a moitie masquee.
Memoire : 1 decodage par vue ; les iles ne sont gardees qu'en taille bloc (n x ~6 Mo),
plus de liste refs pleine frame (n x 96 Mo -> OOM au-dela de ~300 vues).
Usage: make_dyn_mask.py GLOB [BASE_MASK]"""
import sys, glob, os
import cv2, numpy as np
from calib_fp import rig_calib, sha_of

files = [f for f in sorted(glob.glob(sys.argv[1])) if not f.endswith('.rej.JPG')]   # vues rejetees au tri (etape 4) hors stats et hors masque
n = len(files)
assert n >= 7, 'il faut assez de vues pour un p90 stable'
_c = rig_calib(files[0])
assert _c, "calibration LENS= absente sur %s" % files[0]
base_f = sys.argv[2] if len(sys.argv) > 2 else 'op_mask_%s.png' % sha_of(_c)
print('masque de base:', base_f)
base = cv2.imread(base_f, 0) > 96
# Le gabarit et toutes les geometries ci-dessous sont ancrs pleine frame 13888x6944 (blob LENS=).
# Sources en mode demi-cadre (6944x3472, 3 dec. 2026) : gabarit ramene a la taille source et tous
# les pixels scales par S (noyaux de morphologie inclus, arrondis impairs via _k).
SW_ = cv2.imread(files[0], cv2.IMREAD_GRAYSCALE).shape[1]
S = SW_ / 13888
if S != 1.0:
    base = cv2.resize((base * 255).astype(np.uint8), (SW_, int(round(base.shape[0] * S))),
                      interpolation=cv2.INTER_NEAREST) > 96
    print(f'sources {SW_} px : geometrie x{S:g}')
def _k(v):
    return max(3, int(v * S) | 1)                       # noyau carre impair proportionnel

_, _, objs, _ = cv2.connectedComponentsWithStats(base.astype(np.uint8), 8)
boxes = [(x, y, x + w, y + h) for x, y, w, h, _ in objs[1:] if w * h > 100000 * S * S]
print('ilots du masque de base:', boxes)

yy_, xx_ = np.mgrid[0:base.shape[0], 0:base.shape[1]]
E = np.zeros(base.shape, bool)                      # geometrie fixe en repere lentille (opérateur porte l'appareil)
for hx in (3990, 3990 + 6944):                      # crane + meches (fuite 000053 L(3630,4770)) ; réduit
    E |= ((xx_ - hx * S) / (600 * S))**2 + ((yy_ - 5500 * S) / (780 * S))**2 < 1.0   # 780x850 (2026-12-02, mamelon) :
                                                   # le capot nadir_hd de blend_stitch couvre deja le crane
for hx in (3190, 3190 + 6944):                      # chaussure/jambe vues de l'autre lentille (fuite 000053 R(10135,6085))
    E |= ((xx_ - hx * S) / (200 * S))**2 + ((yy_ - 6085 * S) / (150 * S))**2 < 1.0
for hx, hy, rx, ry in ((4300, 6300, 1150, 800), (9900, 6550, 1150, 560), (5150, 5450, 560, 360)):
    # bras/mains sur le cintre, pose velo (fuite 2026-12-03) : manteau au soleil -> p90>30 et
    # L>40 par endroits, le dyn le rejette -> trou fixe. Coherent avec ARMS de make_op_mask.py.
    E |= ((xx_ - hx * S) / (rx * S))**2 + ((yy_ - hy * S) / (ry * S))**2 < 1.0
_lx = (xx_ % (6944 * S)) - 3472 * S                 # capot de l'appareil + reflets sur la berge du
E |= (np.abs(_lx) < 760 * S) & (yy_ > 6322 * S) & (yy_ < 6832 * S)   # cercle nadir : arc sombre au bas du rendu
                                                   # (fuites 000053 L(3483..4169) R(9762..10449),
                                                   # le p90 sigma0 du base les exclut, reflets mobiles)
E &= base

lums = [[] for _ in boxes]
for f in files:                                     # 1 decodage par vue (avant : 1 par ilot)
    im = cv2.imread(f)
    for bi, (c0, r0, c1, r1) in enumerate(boxes):
        # float16 exact ici : mediane de 3 uint8 = multiple de 0.5, p90 = statistic d'ordre -> comparaisons <30/<40 identiques
        lums[bi].append(np.median(im[r0:r1, c0:c1], -1).astype(np.float16))
    del im

parts = []                                          # par ilot : n masques en taille bloc
for bi, (c0, r0, c1, r1) in enumerate(boxes):
    L = np.stack(lums[bi]); lums[bi] = None        # pas del : enumerate se base sur l'index
    bb = base[r0:r1, c0:c1]
    Eb = E[r0:r1, c0:c1]
    p90 = cv2.GaussianBlur(np.percentile(L, 90, axis=0).astype(np.float32), (0, 0), 15 * S)  # cv2 refuse float16
    core = cv2.morphologyEx((p90 < 30).astype(np.uint8), cv2.MORPH_OPEN, np.ones((_k(301), _k(301)), np.uint8))
    coreb = cv2.dilate(core, np.ones((_k(121), _k(121)), np.uint8))
    # 401 -> 151 : 401 soudait une voiture sombre voisine au corps -> relief synthétique géant (000053)
    wide = cv2.dilate(core, np.ones((_k(151), _k(151)), np.uint8)) | \
        cv2.dilate((Eb & bb).astype(np.uint8), np.ones((_k(51), _k(51)), np.uint8))
    del p90, core
    per = []
    for i in range(n):
        dark = cv2.morphologyEx((L[i] < 40).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((_k(301), _k(301)), np.uint8))
        _, lab = cv2.connectedComponents(dark, 8)
        keep = np.isin(lab, np.unique(lab[((coreb > 0) | Eb) & (dark > 0)])) & (lab > 0)
        per.append((coreb > 0) | (keep & (wide > 0) & bb) | (Eb & bb))
    del L, wide
    parts.append(per)

for i, f in enumerate(files):
    ref = np.zeros(base.shape, np.uint8)
    for (c0, r0, c1, r1), per in zip(boxes, parts):
        ref[r0:r1, c0:c1] = per[i]
    up = cv2.morphologyEx(ref, cv2.MORPH_CLOSE, np.ones((_k(301), _k(301)), np.uint8))   # trou PLEIN
    inv = (1 - up).astype(np.uint8)
    cv2.floodFill(inv, None, (0, 0), 1)               # ce qui reste a 0 = trous clos dans le corps
    up |= (inv == 0)
    up = cv2.GaussianBlur(up, (0, 0), 40 * S) > 0.5       # contour lisse, pas en dents de scie
    up |= E
    up &= base
    cv2.imwrite(os.path.splitext(f)[0] + '.opm.png', up * 255)
    print(os.path.splitext(f)[0] + '.opm.png', 'base %d -> dyn %d px (%.0f%%)' %
          (base.sum(), up.sum(), 100 * up.sum() / base.sum()))
