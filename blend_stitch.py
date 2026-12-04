#!/usr/bin/env python3
"""Stitch QooCam dual-fisheye -> équirect sans coupure visible :
1. rendu équirect par lentille avec la calibration usine EXIF (fisheye équisistant + k1..k4)
2. alignement L/R avec le yaw des axes lu dans la calibration (179,9° série mai 2025)
3. pose résiduelle (roll/yaw) mesurée par tuiles CCMN sur la vue
4. chaque couture placée à l'endroit où les deux vues diffèrent le moins (scan du recouvrement)
5. assemblage multibande (pyramide) avec fondu court -> pas de fantôme, pas de marche
Usage: blend_stitch.py SRC DST [W H] [shift_deg dy_r]"""
import subprocess, sys, os, re, struct, time
import numpy as np, cv2
from calib_fp import sha_of

_T0 = time.monotonic()


def tick(msg):                                         # profil : où passent les ~12 min/vue
    print(f"  [{time.monotonic() - _T0:6.1f}s] {msg}", flush=True)

src, dst = sys.argv[1], sys.argv[2]
W, H = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (12672, 6336)

# --- calibration usine embarquée dans le JPG (champ EXIF LENS=, protobuf ObservationParameter/RigParameter) :
# enregistrement [u32 w, u32 h, f32 focal, cx, cy, k1..k4 (modèle fisheye équisistant θd=θ(1+k1θ²+..)),
# R 3x3 pose relative lentille 1/lentille 0, t]. Une seule lentille est stockée (modules identiques,
# la seconde est son miroir) -> c'est LA source de géométrie : le modèle fisheye réel diffège du modèle
# idéal de ffmpeg de ~9% au bord du cercle, exactement là où passent les coutures (désalignement de
# dizaines de px -> coutures ratées depuis le début). yaw inter-axes = acos(R[2,2]) (179,9° ici).
def rig_calib(src):
    uc = subprocess.run(['exiftool', '-UserComment', '-s3', src],
                        capture_output=True, text=True).stdout
    m = re.search(r'LENS=([0-9a-fA-F]+)', uc)
    if not m:                                       # JPG sans calibration (re-sauvegarde, editeur)
        return None
    b = bytes.fromhex(m.group(1))
    for o in range(len(b) - 92):                    # ancrage : largeur, puis hauteur de la source
        if (struct.unpack('<I', b[o:o + 4])[0] == 13888 and
                struct.unpack('<I', b[o + 4:o + 8])[0] == 6944):
            f32 = lambda p: struct.unpack('<f', b[p:p + 4])[0]
            Rm = np.array(struct.unpack('<9f', b[o + 52:o + 88])).reshape(3, 3)
            if np.abs(Rm @ Rm.T - np.eye(3)).max() > 5e-3:
                return None
            yaw = float(np.degrees(np.arccos(np.clip(Rm[2, 2], -1, 1))))
            return dict(f=f32(o + 8), cx=f32(o + 12), cy=f32(o + 16),
                        k=[f32(o + 20 + 4 * i) for i in range(4)], R=Rm, yaw=yaw)
    return None
fov, tmp = 197, f"/tmp/opencode/360-test/blend/{os.getpid()}"   # unique : sinon 2 runs
                                                    # parallèles écrivent les masques en cours de lecture
os.makedirs(tmp, exist_ok=True)

# --- RENDU équirect par lentille : recalibration directe depuis le JPG avec la calibration usine
# (modèle fisheye équisistant + k1..k4, pose relative R) au lieu du dfisheye idéal de ffmpeg :
# l'écart modèle réel/idéal atteint ~9% au bord du cercle (60+ px aux coutures) -> c'était la cause
# des coutures ratées (CCMN L/R 0.53) ; avec la calibration, les recouvrements corréler à 0.95+.
cal = rig_calib(src)
if cal is None:
    sys.exit("calibration usine EXIF LENS= absente/illisible : géométrie inconnue, stop")
src_im = cv2.imread(src)                            # uint8 : fits de cercle + échantillonnage
srcf = src_im.astype(np.float32)
SH_, SW_ = src_im.shape[:2]
half = SH_                                          # demi-cadre (cercle fisheye) de CETTE source
FP = sha_of(cal)                                    # empreinte AVANT tout scale (le nom des masques en depend)
S = SW_ / 13888                                     # le blob LENS= est toujours ancre pleine frame 13888x6944
if S != 1.0:                                        # mode demi-cadre (6944x3472, 3 déc. 2026) : lentilles
    for _k in ('f', 'cx', 'cy'):                    # et cercles a demi-taille -> calibration scalee
        cal[_k] *= S
    print(f"source {SW_}x{SH_} != ancrage calibration 13888x6944 : geo x{S:g}")
lam, th = np.meshgrid((np.arange(W) + 0.5) / W * 2 * np.pi,
                      (np.arange(H) + 0.5) / H * np.pi)   # directions sphériques, repère = axe lentille G
deq = np.stack([np.sin(th) * np.cos(lam), np.sin(th) * np.sin(lam), np.cos(th)])
dsL = np.stack([deq[1], -deq[2], deq[0]])                 # repère capteur gauche (validé par CCMN)
dsR = np.einsum('ij,jkl->ikl', cal['R'], dsL)             # capteur droit : pose d'usine
kk = cal['k']
def fisheye_uv(ds, cxx, cyy):
    t = np.arccos(np.clip(ds[2], -1, 1))                  # angle à l'axe
    td = t * (1 + kk[0] * t**2 + kk[1] * t**4 + kk[2] * t**6 + kk[3] * t**8)
    s = cal['f'] * td / np.maximum(np.sin(t), 1e-6)
    return ((cxx + s * ds[0]).astype(np.float32), (cyy + s * ds[1]).astype(np.float32))
mapL = fisheye_uv(dsL, SW_ - cal['cx'], SH_ - cal['cy'])  # lentille gauche = miroir de la seule stockée
mapR = fisheye_uv(dsR, cal['cx'], cal['cy'])
L = cv2.remap(srcf, mapL[0], mapL[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
R = cv2.remap(srcf, mapR[0], mapR[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
L[~((mapL[0] >= 0) & (mapL[0] < SW_) & (mapL[1] >= 0) & (mapL[1] < SH_))] = 0
R[~((mapR[0] >= 0) & (mapR[0] < SW_) & (mapR[1] >= 0) & (mapR[1] < SH_))] = 0
del srcf, deq, dsL, dsR, lam, th       # ~5 GB de f64 inutiles après le remap (pic 21 GB = OOM 137)
tick('chargement + remap equirect des 2 lentilles')
# décalage L->R = yaw des axes lu dans R (plus de constante boîtier devinée) : sert aux positions de
# couture ; les images sont déjà dans le même repère (pas de roll appliqué).
shift_deg = float(sys.argv[5]) if len(sys.argv) > 5 else cal['yaw']
shift = int(round(shift_deg * W / 360))
print(f"décalage L->R: {shift_deg:.2f}° (calibration usine EXIF) = {shift} px")
# décalage vertical constant L/R (défaut de montage des lentilles, constant du boîtier, en px à
# W=12672 ; 0 = pas de correction). Test A/B visuel : -48 rend les toitures/antennes simples.
dy_r = int(round((float(sys.argv[6]) if len(sys.argv) > 6 else 0.0) * W / 12672))
if dy_r:
    R = np.roll(R, dy_r, axis=0)
    print(f"décalage vertical R: {dy_r} px")

# centres géométriques des deux recouvrements (px) : à mi-chemin des deux axes, de part et d'autre de L
seams_px = [W / 2 + shift / 2, W / 2 - shift / 2]
ov = int((fov - 180) * W / 360)                    # largeur du recouvrement (~17°)
cov = int(round(fov / 2 * W / 360))                # demi-emprise d'une lentille en colonnes
# Le yaw n'est pas exactement 180° -> les deux recouvrements ne sont pas symétriques. bornes réelles
# là où les DEUX lentilles ont de vraies données (hors emprise ffmpeg étale le bord du cercle).
def cov_lim(c0):
    seg = (W - cov, W) if c0 > W / 2 else (0, cov)  # segment couvert par L contenant c0
    return (max(int(c0 - ov / 2), shift - cov, seg[0]),
            min(int(c0 + ov / 2), shift + cov, seg[1]))

# --- masque de validité par lentille : le cercle utile de l'optique n'est pas centré ni de rayon
# constant (boîtier mai 2025 : centre décalé de ~(100,60) px, r ≈ 3300-3437 selon l'azimut, alors
# que fov=197 échantillonne jusqu'à r=3472) -> ffmpeg échantillonne du noir en pleine zone de
# couture (bandes noires / coin blanc). Fit du bord noir par rayons depuis le centre supposé, puis
# disques validity repassés dans le repère équirect par le même remap que eq_L/eq_R).
val = {}
for tag, xoff in (("L", 0), ("R", half)):
    g = cv2.cvtColor(src_im[:, xoff:xoff + half], cv2.COLOR_BGR2GRAY)
    cx = cy = half / 2
    th = np.linspace(0, 2 * np.pi, 2880, endpoint=False)
    rr = np.arange(half / 2 - 4, half / 2 - 472 * S, -2)   # du bord du cadre vers le centre
    pts = []
    for t in th:
        xs = (cx + rr * np.cos(t)).astype(int); ys = (cy + rr * np.sin(t)).astype(int)
        v = g[ys, xs]
        if v[0] > 15:                                     # lumineux collé au cadre -> hors cercle
            continue
        br = np.nonzero(v > 15)[0]                        # noir de masque -> premier contenu
        if len(br) == 0 or br[0] == 0:
            continue
        r_edge = rr[br[0] - 1]
        if 3150 * S < r_edge < half / 2 - 6 * S:
            pts.append((t, r_edge))
    P = np.array(pts)
    if len(pts) < 10:                                     # module 2026 : cercle = demi-cadre entier,
        P = np.zeros((0, 2))                              # presque pas de liseré noir -> fit sauté
    px = cx + P[:, 1] * np.cos(P[:, 0]); py = cy + P[:, 1] * np.sin(P[:, 0])
    for _ in range(4 if len(P) >= 10 else 0):              # moindres carrés + purge des outliers
        A = np.c_[2 * px, 2 * py, np.ones(len(px))]
        b = px * px + py * py
        a, b2, c = np.linalg.lstsq(A, b, rcond=None)[0]
        r0 = float(np.sqrt(c + a * a + b2 * b2))
        d = np.abs(np.hypot(px - a, py - b2) - r0)
        k = d < max(2.5 * np.median(d), 5)
        px, py = px[k], py[k]
    if len(px) < 100:                                     # fit pas fiable -> cercle nominal entier
        a, b2, r0 = half / 2, half / 2, half / 2
    m = np.zeros((half, half), np.uint8)
    cv2.circle(m, (int(round(a)), int(round(b2))), int(r0 - 8 * S), 255, -1)   # -8 px ancre : marge bord noir
    print(f"cercle {tag}: centre ({a:.0f},{b2:.0f}) px vs supposé ({half/2:.0f},{half/2:.0f}) | "
          f"r={r0:.0f} px ({len(px)} pts)")
    png = f"{tmp}/mask_{tag}.png"                            # debug
    cv2.imwrite(png, m)
    full = np.zeros((SH_, SW_), np.float32)
    full[:, xoff:xoff + half] = m                           # masque cercle -> repère source pleine
    mx_, my_ = mapL if tag == "L" else mapR
    v = cv2.remap(full, mx_, my_, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
    val[tag] = (v > 96).astype(np.float32)
    val[tag + "p"] = np.concatenate([val[tag], val[tag][:, :300]], axis=1)   # extension périodique
# --- masque nadir : corps + perche du porteur. Il PORTE l'appareil -> silhouette fixe dans le repère
# des lentilles quelle que soit la rue. Obtenu hors-ligne par écart-type quasi nul à travers les vues
# d'une série (op_mask_<serie>.png, pleine frame source ; défaut = pas de masque). Warpé ici : mapL/mapR
# sont libérés juste en dessous. Le masque de base est choisi par EMPREINTE de la calibration usine
# (hash du blob LENS=, voir calib_fp.py) : reparation = autre empreinte = autre masque, sans y toucher.
# Les gabarits sont ancores pleine frame 13888x6944 : si la source est un mode demi-cadre, on redimensionne
# le PNG et on scale les geometries codees (disques HEAD) par le meme facteur.
NADIR_MASK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'op_mask_%s.png' % FP)
if not os.path.exists(NADIR_MASK):                      # series d'avant le renommage par empreinte
    NADIR_MASK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'op_mask_mai2025.png')
nadir_m = None
nadir_hd = None
_dyn = os.path.splitext(src)[0] + '.opm.png'          # masque dynamique par vue (make_dyn_mask.py)
_f = _dyn if os.path.exists(_dyn) else (NADIR_MASK if os.path.exists(NADIR_MASK) else None)
print(f"masque nadir: {_f or 'AUCUN (silhouette du porteur conservee)'}")
if _f:
    om = cv2.imread(_f, cv2.IMREAD_GRAYSCALE).astype(np.float32)
    if om.shape[:2] != (SH_, SW_):                 # gabarit ancre -> ramene a la taille de la source
        om = cv2.resize(om, (SW_, SH_), interpolation=cv2.INTER_NEAREST)
    nadir_m = [cv2.remap(om, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
               for mx, my in (mapL, mapR)]
    # capot de crane (disques HEAD de make_op_mask.py) : la tete est fixe par rapport aux lentilles,
    # mais le masque dynamique la manque quand une lentille la voit de cote eclairee (p90 45..65) ->
    # tete visible au nadir (vue 000006 mai 2025). Dans ce capot, une seule lentille qui voit sombre
    # suffit a ouvrir le trou. NOTE: ces disques (3900/10844, 5150, r850) decrient la MEME tete que
    # l'ellipse E de make_dyn_mask.py (3990/10934, 5500, 780x760) : changer l'un sans l'autre = tete a moitie masquee.
    yy2, xx2 = np.mgrid[0:om.shape[0], 0:om.shape[1]]
    hd = (((xx2 - 3900 * S)**2 + (yy2 - 5150 * S)**2 < (850 * S)**2) |
          ((xx2 - 10844 * S)**2 + (yy2 - 5150 * S)**2 < (850 * S)**2)).astype(np.float32) * 255
    nadir_hd = [cv2.remap(hd, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
                for mx, my in (mapL, mapR)]
    if os.environ.get('NDUMP') == '2':                 # debug : maps (2,5 GB, risque OOM)
        np.savez('/tmp/opencode/360-test/maps.npz', Lu=mapL[0], Lv=mapL[1],
                 Ru=mapR[0], Rv=mapR[1])
    del om, hd
del mapL, mapR, src_im                 # plus rien ne lit la source après les masques de validité

# --- pose résiduelle mesurée par tuiles CCMN sur la vue courante. La calibration d'usine retire le
# modèle fisheye et le yaw nominal; il reste le montage mécanique: ici dy ≈ +60 px à la couture 3168
# et −80 px à la couture 9504 (signes opposés => roll résiduel ~0,9°, nul sur les axes des lentilles),
# et dx ≈ +30 px partout (yaw résiduel). Modèle dy(az) = A + B·sin(2π(u−shift)/W). Depuis le rendu
# calibré les tuiles corrèlent à 0.9-0.99, le fit est fiable DE JOUR. Nuit : passer PITCH_FIT=False
# (guirlandes quasi périodiques = faux pics de corrélation fenêtre ±140 px, le fit sort n'importe
# quoi) — les constantes boîtier dy = −8 + 56·sin(lat) px restent le repli manuel.
PITCH = True
PITCH_FIT = True
if PITCH and PITCH_FIT:
    xs_m, dy_m, dx_m, sc_m = [], [], [], []
    th, tw = 144, 240
    # TM_CCOEFF_NORMED = exactement la corrélation croisée normalisée ci-dessus (moyenne retranchée,
    # sommes sur les 3 canaux), mais en C multi-threads : la recherche Python 2400×/tuile durait 70 s.
    # Fenêtre de recherche (fenêtre +140/+180 autour de la tuile) jamais en bord d'image -> pas de wrap.
    def _tile(y0, xc):
        t = L[y0:y0 + th, xc - tw // 2:xc + tw // 2].astype(np.float32)
        if t.std() < 12:
            return None
        w = R[y0 - 140:y0 + th + 140, xc - tw // 2 - 180:xc + tw // 2 + 180].astype(np.float32)
        # CCMN GLOBAL sur les 3 canaux (la métrique validée jour07) : TM_CCOEFF_NORMED normalise par
        # canal et dÃ©cale le yaw de 4-7 px. Reconstruction exacte : num = Σtw - mt·Σw (car Σt = N·mt),
        # den_w = racine(Σw² - (Σw)²/N) par sommes glissantes (TM_CCORR contre un patron de 1).
        n = t.size; mt = float(t.mean())
        ones = np.ones_like(t)
        s1 = cv2.matchTemplate(w, ones, cv2.TM_CCORR)
        s2 = cv2.matchTemplate(w * w, ones, cv2.TM_CCORR)
        den = np.sqrt(np.maximum(s2 - s1 * s1 / n, 0.0)) * float(np.sqrt(((t - mt) ** 2).sum()))
        cc = (cv2.matchTemplate(w, t, cv2.TM_CCORR) - mt * s1) / (den + 1e-6)
        # reproduction de l'ancienne recherche (grille pas 12 puis raffinement local) : l'argmax global
        # exact décale le yaw de quelques px sur le contenu périodique (façades) -> jour07 validé avec la grille.
        gy, gx = np.unravel_index(np.argmax(cc[::12, ::12]), cc[::12, ::12].shape)
        gr, gc = 12 * gy, 12 * gx
        r0, c0 = max(gr - 12, 0), max(gc - 12, 0)
        sub = cc[r0:gr + 13, c0:gc + 13]
        iy, ix = np.unravel_index(np.argmax(sub), sub.shape)
        mx = float(cc[r0 + iy, c0 + ix])
        if mx <= 0.7:
            return None
        return float(xc), float(r0 + iy - 140), float(c0 + ix - 180), mx
    for y0 in range(700, H - 800, 240):
        for c0 in seams_px:
            for xc in (int(c0) - 140, int(c0), int(c0) + 140):
                r = _tile(y0, xc)
                if r:
                    xs_m.append(r[0]); dy_m.append(r[1]); dx_m.append(r[2]); sc_m.append(r[3])
    xs_m, dy_m, dx_m, sc_m = map(np.array, (xs_m, dy_m, dx_m, sc_m))
    sinl = np.sin(2 * np.pi * (xs_m - shift) / W)
    keep = sc_m > 0.8
    for _ in range(3):
        if keep.sum() < 8:
            break
        A, B = np.linalg.lstsq(np.c_[np.ones(keep.sum()), sinl[keep]], dy_m[keep], rcond=None)[0]
        res = dy_m - (A + B * sinl)
        nk = keep & (np.abs(res) < max(2.5 * np.median(np.abs(res[keep])), 20))
        if nk.sum() < 8 or (nk == keep).all():
            break
        keep = nk
    if keep.sum() >= 8:
        u = np.arange(W, dtype=np.float64)
        dyc = np.clip(A + B * np.sin(2 * np.pi * (u - shift) / W), -160, 160)
        dxc = float(np.clip(np.median(dx_m[keep & (sc_m > 0.85)]), -80, 80))
        print(f"roll/yaw fit: {int(keep.sum())} tuiles | dy {A:+.0f} {B:+.0f}·sin(az) "
              f"(@{int(seams_px[0])}:{dyc[int(seams_px[0])]:+.0f} @{int(seams_px[1])}:{dyc[int(seams_px[1])]:+.0f} px) "
              f"| yaw {dxc:+.0f} px")
    else:
        dyc, dxc = np.zeros(W), 0.0
        print(f"roll/yaw fit: trop peu de tuiles ({int(keep.sum())}) -> pas de correction")
else:
    dyc, dxc = np.zeros(W), 0.0
if PITCH:
    mapx, mapy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    mapx += np.float32(dxc)
    mapy += dyc[None, :].astype(np.float32)            # src (x+dx, y+dy) -> dst (x, y)
    R = cv2.remap(R, mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
tick('pose residuelle (tuiles CCMN) + remap pitch')

# --- accord photométrique GLOBAL des deux lentilles (capteurs/lentilles pas de la même couleur) :
# gain+offset par canal, calés sur les pixels plats (ciel, murs loin) au centre des recouvrements —
# là où passent les coutures. Le matching d'histogramme YUV complet (CDF, comme QooCam) a été testé
# et retiré : ici les fenêtres de recouvrement voient des contenus différents (mur à 2 m d'un côté,
# rue sombre de l'autre) → les CDF divergent de 90 niveaux et la LUT assombrit tout le panorama.
GLOB = True
if GLOB:
    # le portique « plat » est jugé en luminance (les 3 canaux d'un ciel ont du bruit coloré ->
    # ch1/ch2 échouaient et la couture gardait une marche de teinte, vue 000006 mai 2025).
    # Fenêtres par canal (pas (H,ov,3) en entier) : le pic mémoire tuait le process (swap plein).
    wins = [(int(c - ov / 2), int(c + ov / 2) - 1) for c in seams_px]
    lwg = np.concatenate([L[:, a:b, :].mean(axis=2) for a, b in wins], axis=1)
    rwg = np.concatenate([R[:, a:b, :].mean(axis=2) for a, b in wins], axis=1)
    flat = ((np.abs(np.diff(lwg, axis=1)).max(axis=1) < 6) &
            (np.abs(np.diff(rwg, axis=1)).max(axis=1) < 6) &
            (np.median(lwg, axis=1) > 120) & (np.median(rwg, axis=1) > 120))   # ciel seul : les toits
    del lwg, rwg
    if flat.sum() >= 150:                        # sombres mais plats faussaient le gain (bande
        for ch in range(3):                          # claire à la couture, vue 000006 mai 2025)
            lw = np.concatenate([L[:, a:b, ch] for a, b in wins], axis=1)
            rw = np.concatenate([R[:, a:b, ch] for a, b in wins], axis=1)
            lm, rm = np.median(lw[flat]), np.median(rw[flat])
            a = float(np.clip(lw[flat].std() / max(rw[flat].std(), 1e-3), 0.95, 1.10))
            R[..., ch] = a * R[..., ch] + (lm - a * rm)
            del lw, rw
            print(f"accord photo ch{ch}: gain {a:.3f} offset {lm - a * rm:+.1f} (n={int(flat.sum())})")
    del flat

# --- accord par BANDE DE LUMINANCE par canal (= colorCorrectionHistogramMatching de QooCam, en plus
# simple) : l'accord global ci-dessus est calé sur le ciel, les ombres ne sont jamais corrigées —
# vue 000006 mai 2025, médianes L/R 25/30 à l'horizon et 23/30 au nadir des recouvrements, 6-8 % des
# pixels sous le niveau 8 : c'est là que le raccord postérisait. On mesure l'écart médian L-R par bande
# de luminance (lignes plates des DEUX côtés + paires d'écart < 60 pour exclure le contenu en parallaxe),
# puis on le répartit par ± moitié entre les deux lentilles, fondu cosinus sur le recouvrement.
# Testé vue 000006 (mai 2025) : améliore les mesures de marche mais aucun gain visible pour l'œil -> désactivé.
TONE = False
if TONE:
    NB, PLAF = 12, 20
    for c0 in seams_px:
        lo, hi = cov_lim(c0)
        lo, hi = lo + 8, hi - 8
        xs = slice(lo, hi)
        lg = L[:, xs].mean(axis=2)
        rg = R[:, xs].mean(axis=2)
        vm = (val["L"][:, xs] > 0.5) & (val["R"][:, xs] > 0.5)
        flat = (np.abs(np.diff(lg, axis=1)).max(axis=1) < 6) & (np.abs(np.diff(rg, axis=1)).max(axis=1) < 6)
        ok = flat[:, None] & vm
        ctr = (np.arange(NB) + 0.5) * 256.0 / NB
        dlt = np.full((NB, 3), np.nan, np.float32)
        nbin = np.zeros(NB, int)
        for ch in range(3):
            d = L[:, xs, ch] - R[:, xs, ch]
            b = np.minimum((lg * NB / 256.0).astype(np.int32), NB - 1)
            for k in range(NB):
                m = ok & (np.abs(d) < 60) & (b == k)
                if m.sum() > 400:
                    dlt[k, ch] = np.median(d[m])
                    nbin[k] = max(nbin[k], int(m.sum()))
            del d, b
        for ch in range(3):                     # bins manquants / bruités -> interpolé et borné
            f = np.isfinite(dlt[:, ch])
            if f.sum() < 3:
                dlt[:, ch] = 0
                continue
            dlt[:, ch] = np.clip(np.interp(ctr, ctr[f], dlt[f, ch]), -PLAF, PLAF)
        wgt = (0.5 * (1 + np.cos(np.pi * (np.arange(lo, hi) - c0) / ((hi - lo) / 2)))).astype(np.float32)[None, :]
        for ch in range(3):
            cl = np.interp(lg, ctr, dlt[:, ch]) * vm * wgt      # la teinte de CHAQUE côté est ramenée
            cr = np.interp(rg, ctr, dlt[:, ch]) * vm * wgt      # à la bande consensuelle, par moitié
            L[:, xs, ch] -= 0.5 * cl
            R[:, xs, ch] += 0.5 * cr
        print(f"accord luminance {c0:.0f}px: écarts par bande {np.round(dlt[:, 0], 1)} (n={nbin.tolist()})")

# --- accord photométrique « rb_gain » par lentille (QooCam color_adjust / LensColorProto) : chaque
# lentille dérive en couleur selon le rayon (optique+capteur, dépendant du canal). On mesure le
# log-ratio L/R dans TOUT le recouvrement, flouté très large (ne restent que les basses fréquences
# -> les détails sont laissés au multibande), réparti par ± moitié sur L et R, fondu à 0 aux bords
# du recouvrement, borné ±30% (un désaccord de contenu en parallaxe ne doit pas peindre un gradient).
# Remplace l'ancien « offset local le long de la couture » (désactivé plus bas) : celui-ci égalise
# aussi la teinte, pas seulement la luminance, et sur tout le recouvrement, pas à ±150 px.
# Le profil brut (A_cal/B_cal, vue 000006) : sur ciel plat le log-ratio varie de +-0.05 en x sur
# tout le recouvrement (teinte réelle par lentille), mais hors contenu plat il atteint +-1.2
# (décalage de contenu en parallaxe) -> tout lissage 2D non gardé peint des bandes. D'où le gate.
# (rb_gain polynomial testé vue 000006 : le ciel ressort PIRE en couture 1/2, jour06q/r/s -> désactivé.)
PHOTO_MATCH = False
if PHOTO_MATCH:
    for c0 in seams_px:
        lo, hi = cov_lim(c0)
        lo, hi = lo + 8, hi - 8
        xs = slice(lo, hi)
        lw = L[:, xs].mean(axis=2)
        rw = R[:, xs].mean(axis=2)
        # portes par LIGNE (platitude en luminance + pas trop sombre, cf GLOB) x masque de validité
        flat = ((np.abs(np.diff(lw, axis=1)).max(axis=1) < 6) &
                (np.abs(np.diff(rw, axis=1)).max(axis=1) < 6) &
                (np.median(lw, axis=1) > 120) & (np.median(rw, axis=1) > 120))
        m = (flat[:, None] & (val["L"][:, xs] > 0.5) & (val["R"][:, xs] > 0.5))
        u = (np.arange(lo, hi) - c0) / (W / 2)   # x recentré sur la couture : fit propre dans la fenêtre
        v = (np.arange(H) - H / 2) / (H / 2)
        terms = [(p, q) for p in range(3) for q in range(3) if p + q <= 2]
        A = np.stack([u[None, :] ** p * v[:, None] ** q for p, q in terms], axis=-1)
        ds_all = []
        for ch in range(3):
            d = np.log1p(np.maximum(L[:, xs, ch], 0)) - np.log1p(np.maximum(R[:, xs, ch], 0))
            ds_all.append(d)
        ok = m.copy()
        for it in range(2):                        # 2 passe robuste : en LIGNE ENTIRE (un pixel seul
            res = np.zeros(H, np.float32)           # est bruité) — les lignes parasol/route désaccords
            for ch in range(3):                     # sautent, le ciel et les toits gardent le fit
                cf = np.linalg.lstsq(A[ok], ds_all[ch][ok], rcond=None)[0]
                res += np.abs(ds_all[ch] - A @ cf).max(axis=1)
            rows = m.any(axis=1)
            med = np.median(res[rows])
            keep = res < med + 2.5 * (np.median(np.abs(res[rows] - med)) + 1e-3)
            ok = m & keep[:, None]
        for ch in range(3):
            cf = np.linalg.lstsq(A[ok], ds_all[ch][ok], rcond=None)[0]
            # ds recentré à 0 sur la couture : seul le VARIANT x compte ici (le moyen est géré par
            # l'accord global). Continu et nul à c0 -> les deux côtés restent égaux à la couture, et
            # le gradient de teinte de chaque lentille est compensé vers les bords du recouvrement.
            ds = np.clip(A @ cf - cf[0], -0.15, 0.15)   # termes non constants uniquement (cf[0] = cste)
            L[:, xs, ch] *= np.exp(0.5 * ds)
            R[:, xs, ch] *= np.exp(-0.5 * ds)
            print(f"rb_gain {c0:.0f}px ch{ch}: n={int(ok.sum())} |ds| méd {np.median(np.abs(ds)):.4f} "
                  f"max {np.abs(ds).max():.3f}")

pad = 300
Lp = np.concatenate([L, L[:, :pad]], axis=1)       # extension périodique pour les fenêtres qui tournent
tick('accord photo global + preparation coutures')
Rp = np.concatenate([R, R[:, :pad]], axis=1)
# Nuit : le DP papillonne sur le bruit (chemin qui balaie toute la fenêtre de 17°, corrélations de
# phase montrent dx=dy=0 global) → la « couture » devient une bande en S avec contenu échangé de part
# et d'autre. QooCam (fovs_[360]) pose UNE coupure par azimut : verticale fixe choisie sur le coût
# moyen. Le DP (SEAM_VERTICAL=False) ne sert que de jour, là où le coût est structuré.
SEAM_VERTICAL = False
seam_map = []
for c0 in seams_px:
    lo, hi = cov_lim(c0)                           # couture bornée aux données réelles des deux lentilles
    m = max(16, int(150 * W / 12672))              # fenêtre de coût ±150 px à 12672, réduite au prorata
    lo, hi = lo + m, hi - m                        # (QC 6336 : 150 fixes > recouvrement -> cols vide, crash)
    if hi <= lo:
        lo = hi = int(round(c0))                   # sortie très petite : couture forcée au centre du recouvrement
    step, sub = 4, 8                                     # colonnes tous les 4 px, DP 1 ligne sur 8
    cols = np.arange(lo, hi + 1, step)
    rows = np.arange(0, H, sub)
    cost = np.stack([(100 * np.abs(Lp[rows[:, None], c - m + pad:c + m + pad] -
                                   Rp[rows[:, None], c - m + pad:c + m + pad]) /
                     (Lp[rows[:, None], c - m + pad:c + m + pad] +
                      Rp[rows[:, None], c - m + pad:c + m + pad] + 30.0)   # relatif : sinon la
                     ).mean(axis=(1, 2, 3))                                     # couture traverse
                     for c in cols], axis=1)                                    # les zones noires
    # interdire la couture dans les fenêtres où une lentille est hors cercle utile (le fondu peindrait
    # du noir : coin blanc/bande noire de la série 2025)
    vbad = 1.0 - val["Lp"][:, cols] * val["Rp"][:, cols]     # 1 = au moins une lentille hors cercle
    bad = vbad[rows[:, None] + np.arange(sub), :].mean(axis=1)   # (lignes DP, colonnes)
    cost = cost + 60.0 * (bad > 0.01)
                                                                                # (pub, ombres)
    if SEAM_VERTICAL:
        cbest = int(cols[int(np.argmin(cost.mean(axis=0)))])
        dis = float(cost.mean(axis=0).min())
        path = np.full(H, cbest, dtype=np.int32)
        print(f"couture verticale {c0:.0f}px -> {cbest} px | désaccord {dis:.1f} "
              f"(centre {cost.mean(axis=0)[int(np.argmin(np.abs(cols - c0)))]:.1f})")
        seam_map.append((path, c0, lo, hi, dis))
        continue
    # chemin minimal continu (DP, déplacement <= 1 colonne tous les 8 lignes) : la couture contourne
    # les silhouettes proches (kiosque, vélo) au lieu de les traverser
    # pénalité de décentrage : sans elle le DP dérive de ~300 px vers le ciel (coût plat en haut)
    # et le fondu multi-bandes empile deux toits décalés -> coin lumineux (vue 000006 mai 2025)
    cost = cost + 0.001 * (cols - c0) ** 2
    acc = cost[0].astype(np.float64)
    back = np.zeros((rows.size, cols.size), dtype=np.int16)   # int8 : débordait (cumul > 127)
    for r in range(1, rows.size):
        cand = np.stack([acc[:-2], acc[1:-1], acc[2:]]) + 3000.0
        pick = np.argmax(-cand, axis=0) - 1
        best = np.take_along_axis(cand, np.expand_dims(pick + 1, 0), 0).reshape(-1)
        new = np.empty(cols.size)
        new[1:-1] = best + cost[r, 1:-1]
        new[0] = acc[0] + cost[r, 0] + 3000
        new[-1] = acc[-1] + cost[r, -1] + 3000
        acc = new
        back[r, 1:-1] = pick
    j = int(np.argmin(acc))
    js = np.empty(rows.size, dtype=np.int32)
    for r in range(rows.size - 1, -1, -1):
        js[r] = j
        j = int(np.clip(j + back[r][j], 0, cols.size - 1))
    path = np.empty(H, dtype=np.int32)
    path[:] = np.interp(np.arange(H), rows, cols[js])
    # indicateur chiffré : désaccord moyen L/R le long de la couture choisie vs verticale fixe au centre
    dis = float(cost[np.arange(rows.size), np.clip(np.searchsorted(cols, path[rows]), 0, cols.size - 1)].mean())
    print(f"couture {c0:.0f}px -> {int(path.min())}..{int(path.max())} px | "
          f"désaccord {dis:.1f} "
          f"(centre {cost[:, int(np.argmin(np.abs(cols - c0)))].mean():.1f})")
    seam_map.append((path, c0, lo, hi, dis))
tick('scan coutures + DP (coutures choisies)')
del Lp, Rp, val["Lp"], val["Rp"]       # +2 GB libérés avant la pyramide multibande (OOM vu 137)

# --- accord photométrique local le long des coutures (offset seul, le gain créait des bandes) :
# la marche L/R mesurée sur les pixels plats (ciel) est calee sur R cote R UNIQUEMENT, avec un
# fondu cosinus progressif du chemin (1) au bord du recouvrement (0) : aucune marche nulle part,
# la correction disparait douement la ou R est seul (les versions a rampe courte laissaient un
# rebord visible = la « bande large »). SUPERSEDE par PHOTO_MATCH (lisse, teinte incluse, tout
# le recouvrement) : laisser FALSE sauf si une marche resserrée ressurgissait sur une autre vue.
LOCAL = False
for path, c0, lo, hi, dis in (seam_map if LOCAL else []):   # cumulé APRÈS le global : le global cale la moyenne
                                         # générale, le local enlève le ressaut restant le long
                                         # de chaque couture (mesuré jusqu'à 60 niveaux sinon)
    blk = 32
    B = np.zeros((H, 3), np.float32)
    for y0 in range(0, H, blk):
        xc = int(path[y0])
        lw, rw = L[y0:y0 + blk, xc - 150:xc + 150], R[y0:y0 + blk, xc - 150:xc + 150]
        llg, rrg = lw.mean(axis=2), rw.mean(axis=2)      # platitude jugée en luminance : en BGR
        flat = ((np.abs(np.diff(llg, axis=1)).max(axis=1) < 6) &
                (np.abs(np.diff(rrg, axis=1)).max(axis=1) < 6) &   # bruit coloré du ciel/vitrage
                (np.median(llg[:, :-1], axis=1) > 25) & (np.median(rrg[:, :-1], axis=1) > 25))   # plat
                                                             # tout régime : les vitres sombres du G
                                                             # (vue 000006) marquaient une marche de 9
        # porte d'entrée : de part et d'autre du chemin (colonnes 120..180 de la fenêtre = ±30 px
        # autour du chemin) il faut du plat des DEUX côtés, sinon L montre le ciel et R une façade
        # -> le décalage peindrait la façade (teinte visible).
        gate = ((np.abs(np.diff(llg[:, 120:181], axis=1)).max(axis=1) < 6).mean() > 0.5 and
                (np.abs(np.diff(rrg[:, 120:181], axis=1)).max(axis=1) < 6).mean() > 0.5)
        if flat.sum() < 300 or not gate:
            continue
        for ch in range(3):
            lm = np.median(lw[..., ch][:, :-1][flat])
            rm = np.median(rw[..., ch][:, :-1][flat])
            B[y0:y0 + blk, ch] = np.clip(lm - rm, -60, 60)
    B = cv2.GaussianBlur(B, (1, 101), 50)   # lissage en y borné : sinon le ciel coule sur les façades
    sgn = -1.0 if c0 > W / 2 else 1.0        # cote R : a droite du chemin (D), a gauche (G)
    dx = ((np.arange(W)[None, :] - path[:, None] + W / 2) % W) - W / 2
    side = np.clip(sgn * dx, 0.0, ov / 2)   # 0 cote L, distance chemin->bord cote R
    w = 0.5 * (1.0 + np.cos(np.pi * np.minimum(side / (ov / 2), 1.0)))
    R = R + B[:, None, :] * w[..., None]

# --- couture LISSÉE comme QooCam (fovs_0/1[360] : une coupure douce par azimut) : le DP longe les
# silhouettes (kiosque, angle du mur) mais ça peint une ligne anguleuse visible dans les murs. On
# garde la position moyenne trouvée par le DP mais on la force douce : filtre médian large + fit
# polynomial d'ordre 4 → plus aucun zigzag, la transition devient un simple flou là où un objet
# proche est sous la couture (exactement le rendu de l'app).
SEAM_SMOOTH = True
if SEAM_SMOOTH:
    for i, (path, c0, lo, hi, dis) in enumerate(seam_map):
        p = cv2.medianBlur(path.astype(np.float32)[None, :, None], 1, 401).reshape(-1)
        y = np.arange(H, dtype=np.float64)
        cf = np.polyfit(y, p, 4)
        seam_map[i] = (np.clip(np.polyval(cf, y), lo, hi).astype(np.int32), c0, lo, hi, dis)
        print(f"couture lissée {c0:.0f}px -> {seam_map[i][0].min()}..{seam_map[i][0].max()} px")

# --- étape 4 de QooCam (flot optique dans le recouvrement) : aucun yaw/pitch/roll
# constant n'aligne une scène avec parallaxe (kiosque à 1-3 m = 10-20 px aux coutures, mesuré : la
# corrélation de tuiles L/R y est du bruit) -> toute horizontale (mer, toits) est cassée. Le flot
# dense mesure le décalage LOCAL réel et on le soustrait par pixel : L glisse de +f/2, R de -f/2
# (chacun vers le milieu), f recalé par contrôle aller-retour (occlusions -> f=0, la coupure s'y
# chargera du fantôme).
FLOW = False     # 3 variants testés (brut, clamp min/max) : le DIS déplace le kiosque (vitres
                 # speculaires, 1-2 m) et smeare le texte PROVOOS. day06n (sans flot) est plus net
                 # partout. À réessayer seulement avec un seed de flux = décalage local mesuré.
if FLOW:
    disp = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    disp.setUseSpatialPropagation(True)
    for path, c0, lo, hi, dis in seam_map:
        x0 = max(int(path.min()) - ov // 2, 0)
        x1 = min(int(path.max()) + ov // 2 + 1, W)
        gL = cv2.cvtColor(np.clip(L[:, x0:x1], 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY)[::2, ::2]
        gR = cv2.cvtColor(np.clip(R[:, x0:x1], 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY)[::2, ::2]
        f = disp.calc(gL, gR, None)                       # L -> R à mi-résolution
        b = disp.calc(gR, gL, None)                       # R -> L
        gh, gw = gL.shape
        X, Y = np.meshgrid(np.arange(gw, dtype=np.float32), np.arange(gh, dtype=np.float32))
        mxf, myf = X + f[..., 0], Y + f[..., 1]
        rep = cv2.remap(b[..., 0], mxf, myf, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        rep2 = cv2.remap(b[..., 1], mxf, myf, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        fbad = np.hypot(f[..., 0] + rep, f[..., 1] + rep2) > 1.2      # aller-retour incohérent
        fbad |= (np.abs(f[..., 0]) > 30) | (np.abs(f[..., 1]) > 30)   # divergence
        fbad |= ~(val["L"][::2, x0:x1:2] > 0.5) | ~(val["R"][::2, x0:x1:2] > 0.5)
        f[fbad] = 0.0
        f = cv2.GaussianBlur(f, (0, 0), 4.0)              # anti-bruit : le warp ne doit pas gaufrer
        F = cv2.resize(f, (x1 - x0, H)) * 2.0             # px pleine résolution
        sg = -1.0 if c0 > W / 2 else 1.0
        xg = np.arange(x0, x1, dtype=np.float32)[None, :]
        d = np.abs(sg * (((xg - path[:, None] + W / 2) % W) - W / 2))
        wgt = (0.5 * (1.0 + np.cos(np.pi * np.minimum(d / (ov / 2), 1.0)))).astype(np.float32)
        Xf = np.repeat(xg, H, axis=0)
        Yf = np.repeat(np.arange(H, dtype=np.float32)[:, None], x1 - x0, axis=1)
        pad2 = 16
        sl = slice(max(0, x0 - pad2), min(W, x1 + pad2))
        mx = Xf + F[..., 0] * 0.5 * wgt - x0 + sl.start
        my = Yf + F[..., 1] * 0.5 * wgt
        # garde-fou : un flux erroné (DIS sur vitres speculares) est allé chercher du contenu très
        # hors plage locale -> taches noires/clarités (day06m, kiosque 9502 : 314k px <8). On borne
        # le warpé au min/max local (±5 px) des non-warped : le flot peut glisser, pas inventer.
        def wclamp(src, mxx, myy, pad):
            w = cv2.remap(src, mxx, myy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            k = np.ones((11, 11), np.uint8)
            return np.clip(w, cv2.erode(src, k)[:, pad:pad + w.shape[1]],
                           cv2.dilate(src, k)[:, pad:pad + w.shape[1]])
        L[:, x0:x1] = wclamp(L[:, sl], mx, my, x0 - sl.start)
        R[:, x0:x1] = wclamp(R[:, sl], Xf - F[..., 0] * 0.5 * wgt - x0 + sl.start,
                             Yf - F[..., 1] * 0.5 * wgt, x0 - sl.start)
        print(f"flot {c0:.0f}px: {int((~fbad).sum())}/{fbad.size} px | "
              f"|f| médian {np.median(np.linalg.norm(f, axis=2)[~fbad]):.1f}/2r px")

if os.environ.get('DBG'):
    cv2.imwrite(f"{tmp}/L_pre.jpg", np.clip(L, 0, 255).astype(np.uint8))
    cv2.imwrite(f"{tmp}/R_pre.jpg", np.clip(R, 0, 255).astype(np.uint8))

# --- assemblage MULTIBANDE (pyramide de Laplacian) + masque power par niveau, dans l'esprit du
tick('reprises locales le long des coutures')
# blend QooCam (returnBlendingW) : largeur de rampe B0*2^niveau -> les DETAILS sont coupés serrés
# (~12 px : plus de « bande doublon » de 300 px quand un objet proche, abri à 1 m, parallaxe 2-4°,
# traverse la couture) et les basses fréquences (couleur, lumière) fondent sur la rampe large de
# l'app (plus de marche photométrique). Rampe unique large = détails fantômes ; coupure franche
# seule = marche visible ; le multibande donne les deux sans réglage.
FEATHER = 0.10                                       # like the app's feather slider (0..1)
band = FEATHER ** 2 * 180.0 * W / 360                # largeur basse fréquence, px
power = 2.0 + (1.0 - FEATHER) * 3.0
G, B0 = 6, 12.0                                      # niveaux | bande au niveau le plus fin, px
masks = []
for i in range(G + 1):
    hh, ww = H >> i, W >> i
    vL = cv2.resize(val["L"], (ww, hh), cv2.INTER_AREA) > 0.5
    vR = cv2.resize(val["R"], (ww, hh), cv2.INTER_AREA) > 0.5
    aL = np.ones((hh, ww), np.float32)
    xi = np.arange(ww, dtype=np.float32) * (1 << i) + (1 << i) / 2
    b_i = min(B0 * (1 << i), band)
    e = max(ov / 2 - b_i / 2, 0.0)
    for path, c0, lo, hi, dis in seam_map:
        p = path[np.linspace(0, H - 1, hh).astype(np.int32)].astype(np.float32)
        sgn = -1.0 if c0 > W / 2 else 1.0
        d = sgn * (((xi[None, :] - p[:, None] + W / 2) % W) - W / 2)  # + = côté R
        black = np.clip(d + ov / 2 - e, 0, ov)       # distance depuis le bord "tout L"
        white = np.clip(ov / 2 - d - e, 0, ov)       # distance depuis le bord "tout R"
        w = 0.5 * (1.0 + (white ** power - black ** power) /
                   (white ** power + black ** power + 1e-6))
        aL = np.minimum(aL, w)
    # hors cercle utile : côté invalide exclu du fondu, même hors fenêtre (bandes noires 2025)
    aL = np.where(vL & ~vR, 1.0, aL)
    aL = np.where(vR & ~vL, 0.0, aL)
    masks.append(cv2.GaussianBlur(aL, (0, 0), 1.0)[..., None])   # sigma en px DU NIVEAU (pas 2^i :
                                                                 # sinon le masque baverait sur tout l'azimut)

def laplacians(img, n):
    g = [img]
    for i in range(n):
        g.append(align_pyr(cv2.pyrDown(g[-1]), img, i + 1))
    lap = [g[n]]                                     # résidu le plus grossier d'abord
    for i in range(n, 0, -1):
        lap.append(g[i - 1] - cv2.pyrUp(g[i], dstsize=(g[i - 1].shape[1], g[i - 1].shape[0])))
    return lap

def align_pyr(d, img, i):                            # les niveaux de masque valent H>>i (truncated) : pyrDown
    tgt = (img.shape[1] >> i, img.shape[0] >> i)     # arrondit au-dessus si un niveau intermédiaire est
    if (d.shape[1], d.shape[0]) != tgt:              # impair (QC 6336x3168 : 50 vs 49 -> broadcast crash)
        return cv2.resize(d, tgt, interpolation=cv2.INTER_AREA)
    return d

lapL, lapR = laplacians(L.astype(np.float32), G), laplacians(R.astype(np.float32), G)
tick('pyramide de Laplacian L+R')
valL, valR = val.pop("L") > 0.5, val.pop("R") > 0.5   # le faux-sol doit savoir quelle lentille est utile ici
del L, R, val                                # ~3 Go : plus rien ne les lit, le faux-sol les reclame
res = lapL[0] * masks[G] + lapR[0] * (1 - masks[G])
for j in range(1, G + 1):                            # remonte en ajoutant les détails de chaque niveau
    res = cv2.pyrUp(res, dstsize=(lapL[j].shape[1], lapL[j].shape[0])) + \
        lapL[j] * masks[G - j] + lapR[j] * (1 - masks[G - j])
del lapL, lapR, masks
tick('assemblage multibande (Laplacian + remontee)')
# 4:4:4 : en 4:2:0 (défaut libjpeg) la chroma est sous-échantillonnée 2x2, ce qui efface une
# grande partie de l'accord de teinte au raccord (constaté vue 000006 mai 2025).
# Dither triangulaire avant quantification 8 bits : sans lui les dégradés du ciel postérisent et
# les faibles gains de l'accord se quantifient par paliers de 1 niveau.
rng = np.random.default_rng(0)
for ch in range(3):                                 # par canal, float32 : float64 = 6 x 650 Mo de temporaires pres du plafond OOM
    res[..., ch] += (rng.random(res.shape[:2], dtype=np.float32) - 0.5) + \
                    (rng.random(res.shape[:2], dtype=np.float32) - 0.5)
out = np.clip(res, 0, 255).astype(np.uint8)
del res                                         # 2 Go de float64 : le faux-sol multi-echelles en a besoin

# --- roll : la canne etait tenue de travers (serie a velo 2026-12-03 : horizon incline 2-6 deg selon
# la vue, sauts de 1-2,5 deg entre vues consecutives -> ressaut d'horizontalite visible). L'horizon
# du rendu est ajuste en grand cercle (cretes d'aretes a gradient vertical pres de l'equateur :
# toits, berges), la normale de ce plan est la verticale -> rotation de la sphere. 2 passes : le 1er
# fit est contamine (toits proches, fausses horizontales), la 2e converge sur le residu
# (4,2 deg -> 0,8 deg, vue 133843-000016). Le trou nadir (repere lentilles) est remape pareil.
ROLL = True

def fit_horizon(g):
    H2, W2 = g.shape
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag = np.hypot(gx, gy); ang = np.arctan2(gy, gx)
    band = slice(int(H2 * 0.40), int(H2 * 0.60))
    xs, ys = [], []
    for x0 in range(0, W2, W2 // 48):
        sm = mag[band, x0:x0 + W2 // 48]
        iy, ix = np.nonzero(sm > np.percentile(sm, 99.0))
        if len(iy) < 40:
            continue
        da = np.abs(np.angle(np.exp(1j * (ang[band, x0:x0 + W2 // 48][iy, ix] - np.pi / 2))))
        sel = da < 0.35
        if sel.sum() > 20:
            xs.append(x0 + ix[sel].mean()); ys.append(band.start + iy[sel].mean())
    if len(xs) < 12:
        return None
    t = 2 * np.pi * np.array(xs) / W2
    A = np.c_[np.ones(len(xs)), np.sin(t), np.cos(t)]
    ys = np.array(ys)
    keep = np.ones(len(xs), bool)
    for _ in range(3):                           # fit robuste : les cretes qui ne sont pas l'horizon
        c0, s1, c1 = np.linalg.lstsq(A[keep], ys[keep], rcond=None)[0]   # (toits proches, fils) sautent
        res = np.abs(ys - A @ np.array([c0, s1, c1]))
        med = np.median(res[keep])
        nk = keep & (res < med + 2.5 * (np.median(np.abs(res[keep] - med)) + 1e-3))
        if nk.sum() < 10 or (nk == keep).all():
            break
        keep = nk
    pts = []
    for f in (0.0, 0.25, 0.5):                   # 3 points du grand cercle -> normale = verticale
        t2 = 2 * np.pi * f
        lat = -(c0 + s1 * np.sin(t2) + c1 * np.cos(t2)) * np.pi / H2
        pts.append(np.array([np.cos(lat) * np.sin(t2), np.cos(lat) * np.cos(t2), np.sin(lat)]))
    u = np.cross(pts[1] - pts[0], pts[2] - pts[0])
    u /= np.linalg.norm(u)
    return u if u[2] > 0 else -u

roll_map = None
if ROLL:
    tilt_tot = 0.0
    for _ in range(2):
        u = fit_horizon(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY))
        if u is None:
            break
        tilt = float(np.degrees(np.arccos(np.clip(u[2], -1, 1))))
        if tilt < 0.3 or tilt > 12.0:            # deja droit, ou fit aberrant (nuit, scene lisse)
            break
        ax = np.cross(u, [0.0, 0.0, 1.0]); s = float(np.linalg.norm(ax))
        ax = ax / s
        a = np.arctan2(s, float(u[2]))
        K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
        Rm = np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * (K @ K)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        lat = (0.5 - yy / H) * np.pi; lng = xx / W * 2 * np.pi
        d = np.stack([np.cos(lat) * np.sin(lng), np.cos(lat) * np.cos(lng), np.sin(lat)])
        src = np.einsum('ij,jhw->ihw', Rm.T, d)  # sortie d <- source R^T d
        rmx = (((np.arctan2(src[0], src[1]) / (2 * np.pi)) % 1.0) * W).astype(np.float32)
        rmy = np.clip((0.5 - np.arcsin(np.clip(src[2], -1, 1)) / np.pi) * H, 0, H - 1).astype(np.float32)
        out = cv2.remap(out, rmx, rmy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        if roll_map is None:
            roll_map = (rmx, rmy)
        else:                                    # rotation cumulee pour les masques nadir
            pmx, pmy = roll_map
            roll_map = (cv2.remap(pmx, rmx, rmy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP),
                        cv2.remap(pmy, rmx, rmy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
        tilt_tot += tilt
    if tilt_tot:
        print(f"roll : horizon redresse {tilt_tot:.2f} deg")
tick('roll horizon')

# --- nadir : suppression du porteur. masque = silhouette (ellipse reglee sur la source, voir
# make_op_mask.py) fixe dans le repere des lentilles, warpée plus haut. Le trou est rebouche par un
# faux-sol synthetique (niveau/contraste du sol reel de chaque ligne + relief bruite).
if nadir_m is not None:
    mL, mR = [m > 96 for m in nadir_m]
    del nadir_m
    if dy_r:
        mR = np.roll(mR, dy_r, axis=0)
    if PITCH:
        mR = cv2.remap(mR.astype(np.uint8), mapx, mapy, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT) > 0
    # trou reel = pixel ou AUCUNE lentille ne fournit de contenu valide et non masque. L'union mL|mR
    # transformait le masque d'une lentille en trou la ou l'autre lentille a du vrai sol (zones
    # recouvrement) -> protuberances de faux-sol sur du bitume exploitable (constate vue 000006).
    need = (mL | ~valL) & (mR | ~valR)
    # capot crane (nadir_hd, disques fixes en repere lentille) : pres de la couture, une lentille
    # voit le crane pendant que l'autre voit du vrai sol -> la regle "les deux masques" echoue et
    # des cheveux restent visibles (fuite 000053/000034 out x~300..700). Ici une seule lentille
    # masque+dans-le-capot suffit a ouvrir le trou.
    if nadir_hd is not None:
        hdL, hdR = nadir_hd
        del nadir_hd
        if dy_r:
            hdR = np.roll(hdR, dy_r, axis=0)
        if PITCH:
            hdR = cv2.remap(hdR.astype(np.uint8), mapx, mapy, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT) > 0
        need |= (hdL > 96) & mL | (hdR > 96) & mR
        del hdL, hdR
    if roll_map is not None:                     # la sphere a tourne (roll) : le trou doit suivre
        rmx, rmy = roll_map
        need = cv2.remap(need.astype(np.uint8), rmx, rmy,
                         cv2.INTER_NEAREST, borderMode=cv2.BORDER_WRAP) > 0
    # clamp 2026-12-02 : l'ombre portee (fixe en repere lentille -> noyau p90) soudait une voiture
    # voisine au corps -> mamelon de faux-sol geant a l'oppose de la couture (reproche 000053).
    # Le trou est borne a la colonne du porteur (pres de la couture, x< W/3 ou x>= 2W/3) + calotte
    # pres des pieds (rows >= 0.85H) ; l'ombre lointaine et le decor restent en contenu reel.
    yy_c = np.arange(H)[:, None] >= int(H * 0.85)
    xx_c = (np.arange(W)[None, :] < W // 3) | (np.arange(W)[None, :] >= W - W // 3)
    need &= yy_c | xx_c
    if os.environ.get('NDUMP') == '2':                # debug : maps brutes (gourmand, risque OOM)
        np.savez('/tmp/opencode/360-test/nadir_m.npz', mL=mL, mR=mR, valL=valL, valR=valR,
                 dxc=dxc, dyc=dyc)
    del mL, mR, valL, valR
    nm = cv2.dilate(need.astype(np.uint8), np.ones((15, 15), np.uint8))
    del need
    if os.environ.get('NDUMP'):                       # debug : emprise reelle du trou dans l'equirect
        cv2.imwrite('/tmp/opencode/360-test/nm.png', nm * 255)
    ys = np.flatnonzero(nm.any(axis=1))
    y0, y1 = max(ys[0] - 30, 0), min(ys[-1] + 31, H)
    nm_b = nm[y0:y1].astype(bool)
    # Faux-sol : moyenne des VRAIS pixels de sol propagee par convolution normalisee multi-echelles
    # (sigma 40..1200 ; la plus petite echelle ayant assez de support est choisie par pixel, melangee
    # doucement a la suivante). Aucun contenu recopie : que de la couleur moyenne + grain calibre sur
    # le contraste reel du sol. Le nadir touche le bord bas -> bords reflechis obligatoires, sinon la
    # convolution perd tout support et le fond devient noir.
    band_img = out[y0:y1].astype(np.float32)
    valid = ~nm_b

    def gblur2(a, s):                                 # gaussien separable (le GaussienBlur d'OpenCV
        r = int(3.5 * s) | 1                          # sature autour de sigma ~1100)
        k = cv2.getGaussianKernel(2 * r + 1, s).ravel().astype(np.float32)
        a = cv2.filter2D(a, -1, k[:, None], borderType=cv2.BORDER_REFLECT_101)
        return cv2.filter2D(a, -1, k[None, :], borderType=cv2.BORDER_REFLECT_101)

    cnt = valid.sum(axis=1)
    sd = np.full((cnt.size, 3), np.nan)
    for r in range(cnt.size):
        if cnt[r] >= 300:
            sd[r] = band_img[r][valid[r]].std(axis=0)
    ok_r = ~np.isnan(sd[:, 0])
    xr = np.flatnonzero(ok_r)
    for c in range(3):                                # lignes sans sol visible : interpolation droite
        sd[:, c] = np.interp(np.arange(cnt.size), xr, sd[ok_r, c])
    sup = valid.astype(np.float32)
    tp = band_img * sup[..., None]                    # ne propager QUE les px de sol reel
    del band_img
    SIG = (40, 100, 250, 600, 1200)
    TH = np.array([200, 200, 200, 200, 1], np.float32)
    den, num = [], []
    for s in SIG:
        den.append(gblur2(sup, s))
        num.append(np.stack([gblur2(tp[..., c], s) for c in range(3)], -1))
    del tp
    ok_s = np.stack([dv > TH[i] for i, dv in enumerate(den)])
    i0 = np.argmax(ok_s, axis=0)
    i0[~ok_s.any(axis=0)] = len(SIG) - 1
    del ok_s
    fill = np.zeros(sup.shape + (3,), np.float32)
    for i in range(len(SIG)):
        j = min(i + 1, len(SIG) - 1)
        al = np.clip((den[i] - TH[i]) / TH[i], 0, 1)   # fondu doux vers l'echelle au-dessus
        v = (num[i] * al[..., None] + num[j] * (1 - al[..., None])) / \
            np.maximum(den[i] * al + den[j] * (1 - al), 1e-3)[..., None]
        num[i] = None                                 # libere 1,3 Go par echelle au fil de l'eau
        m = i0 == i
        fill[m] = v[m]
    rng = np.random.default_rng(1)
    grain = cv2.GaussianBlur(rng.standard_normal((cnt.size, W)), (0, 0), 18)
    grain /= grain.std()
    fill = np.clip(fill + grain[..., None] * sd[:, None, :] * 0.3, 0, 255)
    w = cv2.GaussianBlur(nm_b.astype(np.float32), (0, 0),
                         float(os.environ.get('ND_FEATHER', 30)))[..., None]
    out[y0:y1] = (out[y0:y1] * (1.0 - w) + fill * w).astype(np.uint8)
    print(f"nadir : faux-sol {int(nm.sum())} px, lignes {y0}..{y1}")
tick('masque nadir + faux-sol multi-echelles')
cv2.imwrite(dst, out, [cv2.IMWRITE_JPEG_QUALITY, 95, cv2.IMWRITE_JPEG_SAMPLING_FACTOR,
                       cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
tick('ecriture JPG')
print("OK", dst)
