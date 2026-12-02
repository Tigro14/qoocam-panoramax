# Notes développeur

Documentation de celui qui veut **comprendre ou modifier** le pipeline.
Pour simplement traiter et uploader des 360, voir le [README](README.md).

## Ce que fait le pipeline (techniquement)

- **stitcher maison** (`blend_stitch.py`) : rendu équirect par lentille avec la
  **calibration usine lue dans les EXIF** (champ `LENS=`, modèle fisheye équisistant +
  pose du rig), couture choisie par azimut puis chemin DP lissé, correction du pitch
  résiduel du rig par vue, accord photométrique, assemblage **multibande** (pyramide de
  Laplacian) ;
- **suppression de l'opérateur au nadir** : masque de silhouette fixe
  (`make_op_mask.py`) affiné par vue (`make_dyn_mask.py`, p90 temporel → masque
  dynamique), trou rebouché par un faux-sol synthétique multi-échelles dans l'espace
  panoramique ;
- **réinjection GPS / horodatage / Make-Model** dans les panoramas (le stitch jette les
  EXIF, et Panoramax en a absolument besoin) ;
- floutage visages/plaques fait **côté serveur** Panoramax (moteur
  [sgblur](https://github.com/cquest/sgblur)) — rien de local.

## Pourquoi pas QooCam Studio ?

Le post-processing officiel (décrit tel quel dans la
[wiki OSM](https://wiki.openstreetmap.org/wiki/Images_for_Panoramax/The_camera/Kandao_QooCam_3),
qui appelle des alternatives libres) est **manuel, par séquence, sur logiciel privateur
limité à Windows/macOS** : créer un projet, importer les JPG + .kvar, accepter « merge »,
régler l'horizon, la correction des franges, le mode de stitch et l'enhancement à tâtons,
corriger la couleur si besoin, poser un logo au nadir, réorienter chaque vue à la souris
avec une grille, puis relancer l'export à la main. **Dix étapes fastidieuses par sortie**,
répétables uniquement par le même humain le même jour. D'où ce pipeline : une commande,
résultat déterministe, et la wiki invite à y documenter les pipelines FOSS.

## Calibration et constantes

Le stitch est paramétrique : les géométries de masque et de couture suivent les
constantes de calibration de la série (le yaw des axes des lentilles vient des EXIF de
chaque série, mesuré 179,90° en 2025 et 179,97° en 2026 — le boîtier a été réparé entre
les deux). **Revalider ces constantes sur chaque nouvelle série** avant de conclure.

Le masque de base (`op_mask_mai2025.png`) est réglé visuellement sur une vue ; ses
ellipses (tête, capot) doivent rester cohérentes avec les disques codés dans
`blend_stitch.py` — changer l'un sans l'autre = tête à moitié masquée.

## Outillage de développement

```bash
python3 blend_stitch.py SRC.JPG DST.jpg [12672 6336] [shift_deg] [dy_r]  # une vue, réglages fins
./qc10.sh brut/SEQUENCE            # 10 vues demi-résolution + planches de contrôle des coutures
python3 show_mask.py SRC.JPG SRC.opm.png OUT.jpg OUT.png   # overlay du masque nadir effectif
python3 test_calib.py               # auto-test du parseur de calibration EXIF
```

`qc10.sh` est le filet entre « calibration lue dans les EXIF » et « 250 vues stitchées
puis uploadées » : à lancer sur chaque nouvelle série avant le passage pleine résolution.
