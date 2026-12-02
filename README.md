# QooCam 3 Ultra → Panoramax

Pipeline **100 % linux** pour la photo de rue libre : des JPG dual-fisheye 96 MP de la
QooCam 3 Ultra (GPS dans les EXIF) vers des panoramas équirectangulaires publiables sur
[Panoramax](https://panoramax.fr) (plateforme IGN / OpenStreetMap France). QooCam Studio
n'existe pas sous Linux — tout est fait maison ici :

- **stitcher maison** (`blend_stitch.py`) : rendu équirect par lentille avec la
  **calibration usine lue dans les EXIF** (champ `LENS=`, modèle fisheye équisistant +
  pose du rig), couture choisie par azimut puis chemin DP lissé, correction du pitch
  résiduel du rig par vue, accord photométrique, assemblage **multibande** (pyramide de
  Laplacian) ;
- **suppression de l'opérateur au nadir** : masque de silhouette fixe
  (`make_op_mask.py`) affiné par vue (`make_dyn_mask.py`, 25 vues → masque dynamique),
  trou rebouché par un faux-sol synthétique multi-échelles dans l'espace panoramique ;
- **réinjection GPS / horodatage / Make-Model** dans les panoramas (le stitch jette les
  EXIF, et Panoramax en a absolument besoin) ;
- floutage visages/plaques fait **côté serveur** Panoramax (moteur
  [sgblur](https://github.com/cquest/sgblur)) — rien de local.

## Dépendances

`python3` + `numpy` + `opencv-python` + `exiftool`, et pour l'upload :
`uv tool install panoramax_cli`.

## Utilisation

```bash
# stitch d'une séquence (IN = dossier de Interval_*.JPG, sortie 12672×6336) + injection EXIF
./pipeline.sh brut/20250508_155446_Interval seq/20250508

# une vue seule, avec réglages fins (W H shift_deg dy_r)
python3 blend_stitch.py SRC.JPG DST.jpg [12672 6336] [shift_deg] [dy_r]

# masques nadir : base (silhouette opérateur, une fois par type de boîtier/taille)
python3 make_op_mask.py                      # -> op_mask_mai2025.png (versionné, sert de base)
python3 make_dyn_mask.py 'brut/.../Interval_*.JPG'   # -> *.opm.png par vue (affinage dynamique)

# options de contrôle
python3 sharp.py seq/20250508                # score de netteté (variance de Laplacien)
./qc10.sh brut/SEQUENCE                      # stitch demi-résolution de 10 vues + planches QC
python3 test_calib.py                        # auto-test du parseur de calibration EXIF
```

Le stitch est paramétrique : les géométries de masque et de couture suivent les
constantes de calibration de la série (le yaw des axes des lentilles vient des EXIF de
chaque série, mesuré 179,90° en 2025 et 179,97° en 2026 — le boîtier a été réparé entre
les deux). **Revalider ces constantes sur chaque nouvelle série** avant de conclure.

## Upload Panoramax

Vérification locale (simule le découpage serveur, rien n'est envoyé) :

```bash
panoramax_cli check-sequences seq/20250508
```

Doit sortir « All pictures have valid EXIF metadata ». Deux avertissements sont normaux
avec cette caméra : pas de cap (le QooCam n'a pas de boussole — le serveur recalcule
depuis la trajectoire GPS) et pas de précision GPS (le serveur l'estime depuis le DOP).

Envoi, après `panoramax_cli login` :

```bash
panoramax_cli upload seq/20250508 --api-url https://panoramax.ign.fr
```

(ou l'instance [panoramax.fr](https://panoramax.fr), ou le bouton « Upload » du site).
Vérifier le rendu publié une fois le traitement fini : le floutage automatique rate
parfois un visage de profil ou une plaque de biais, un outil de correction est intégré.

## Capturer

Mode photo interval (96 MP, intervalle mini), anti-flicker 50 Hz, AWB, GPS accroché
avant de partir. Marcher à allure régulière, caméra tendue à ~1,5–2 m, commencer et
finir sur le trottoir. Le wiki OSM recommande 5–10 m entre deux vues : à 5 km/h et une
vue toutes les 2 s, trier 1 photo sur 2 au montage si la séquence est trop dense.

## Organisation des fichiers

```
brut/    # exports carte (JPG dual-fisheye + .kvar IMU), jamais touchés — hors git (gros)
seq/     # panoramas équirect par sortie — hors git (régénérables depuis brut/)
gpx/     # traces téléphone — hors git
*.opm.png  # masques nadir dynamiques par vue — hors git, régénérables
```

Sauvegarde : Nextcloud suffit tant que `brut/` est conservé, tout le reste se régénère.

## Documentation algorithmique

- [QOOCAM_ALGO.md](QOOCAM_ALGO.md) — reverse-engineering de QooCam Studio
  (`kandaostitching-v3`, shaders GLSL, protobufs) **et** journal de détail de
  `blend_stitch.py` : pourquoi le stitch ffmpeg seul échouait, d'où viennent le yaw/roll/
  pitch, le coût relatif de couture, le multibande, le nadir multi-échelles.

## Licence du code

MIT (voir LICENSE). Les panoramas publiés sur Panoramax sont sous licence libre
(CC-BY ou CC-BY-SA, au choix à l'upload).
