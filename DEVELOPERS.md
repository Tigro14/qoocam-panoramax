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

Trois choses connaissent la géométrie optique ; une seule ne suit pas une réparation :

1. **la calibration usine dans les EXIF** — blob `LENS=` (modèle fisheye équisistant
   f, cx, cy, k1..k4 + pose relative des capteurs R), lu **par image** par
   `rig_calib` de `blend_stitch.py` ; son ancrage d'octets (13888×6944) est la logique
   la plus fragile du dépôt — `test_calib.py` l'éprouve sur les vraies images. Le yaw
   inter-axes = `acos(R[2,2])` : mesuré **179,90° en mai 2025, 179,97° en 2026** — le
   boîtier a été réparé entre les deux. Rendu, coutures et pose suivent automatiquement ;
2. **la pose résiduelle par vue** (roulage/lacet de l'appareil dans la scène) — mesurée
   à l'exécution par tuiles CCMN, suit automatiquement ;
3. **les masques nadir** — le gabarit de base et les ellipses tête/capot codées dans
   `make_dyn_mask.py` et `blend_stitch.py` vivent dans le repère des lentilles : ils
   encodent l'**état courant** du boîtier. Ce sont les seuls à retuner après une réparation.

La méthode de revalidation est intégrée au pipeline par **empreinte de calibration** :
le hash des flottants du blob `LENS=` (16 hex, fonction `sha_of` de `calib_fp.py`)
identifie un état optique. Les gabarits nadir sont **nommés par empreinte**
(`op_mask_<sha>.png`) et tout le monde se sélectionne tout seul : `make_op_mask.py`
produit le fichier au bon nom, `make_dyn_mask.py` et `blend_stitch.py` retrouvent le
gabarit de la série, `calib_check.py` (appelé par `pipeline.sh` et `qc10.sh`) avertit
si une série n'a pas de masque pour son empreinte — c'est précisément le signal
« boîtier réparé » — ou si l'empreinte dérive en cours de série. Concrètement : module
2026 = `520b3e9c…`, module 2025 pré-réparation = `b9cff65a…`, sans masque conservé (le
retuner si on re-traite ces sorties). Après une réparation : `qc10.sh` → retuner le
gabarit (`make_op_mask.py`, nom dérivé automatiquement) → relancer, rien d'autre.

Le gabarit est réglé visuellement sur une vue ; ses ellipses (tête, capot) doivent
rester cohérentes avec les disques codés dans `blend_stitch.py` — changer l'un sans
l'autre = tête à moitié masquée. Il est réglé pour **l'empreinte optique, pas la pose** :
à vélo (3 déc. 2026), l'avant-bras et le sac vus en bas de la lentille droite dépassaient
la silhouette de marcheur → manche en fuite au nadir. D'où les ellipses `ARMS` de
`make_op_mask.py` (non miroir, réglées par lentille), gabarit régénéré en union marche+vélo.
Le défaut n'était pas la couleur des vêtements (casque blanc compris, tout ressort sombre
en brut) mais bien la géométrie du gabarit.

**Mode demi-cadre** (3 déc. 2026, sources 6944×3472 au lieu de 13888×6944) : le blob
`LENS=` est octet pour octet identique — la calibration usine reste ancrée pleine frame.
Tout le monde en déduit l'échelle `S = largeur source / 13888` : `blend_stitch.py` scale
f/cx/cy, la bande de scan du cercle et les marges ; `make_dyn_mask.py` scale ellipses et
noyaux de morphologie (arrondis impairs) ; `make_op_mask.py` scale le gabarit qu'il
produit ; `pipeline.sh` choisit la taille native (demi-cadre → 6336×3168). Les gabarits
`op_mask_<sha>.png` restent stockés pleine frame et sont redimensionnés à la volée.
Vérifié : `test_calib.py` stitch une vue demi-cadre (sans ça : IndexError hors bornes) et
le gabarit demi-cadre généré natif est identique au gabarit pleine frame mis d'échelle.

Autre effet mesuré de la réparation : le **cercle fisheye couvre désormais le demi-cadre
entier** (centre (3472,3472), r = 3472 exactement — le module est mieux centré qu'avant)
et le liseré noir qui protège le bord a disparu : il faisait 35–170 px selon l'azimut en
2025, presque rien en 2026. Le fit du masque de validité (scan du bord noir depuis le
centre) ne trouve donc plus de mesures — il doit alors retomber sur le cercle nominal
(garde `len(pts) < 10` dans `blend_stitch.py` : sans lui, la vue plonge dans un
IndexError, et c'est ce qui a cassé 6 vues du QC 2026). Les fits 2026 qui trouvent
quand même 100–900 points (scène sombre) retombent à ±3 px du cercle nominal : ils
rognent ~20 px dans les bandes déjà masquées des coutures/nadir, sans effet visible —
les compteurs des deux modules se recouvrent, aucun seuil plus strict ne les sépare.

## Outillage de développement

```bash
python3 blend_stitch.py SRC.JPG DST.jpg [12672 6336] [shift_deg] [dy_r]  # une vue, réglages fins
./qc10.sh brut/SEQUENCE            # 10 vues demi-résolution + planches de contrôle des coutures
python3 show_mask.py SRC.JPG SRC.opm.png OUT.jpg OUT.png   # overlay du masque nadir effectif
python3 test_calib.py               # auto-test du parseur de calibration EXIF
```

`qc10.sh` est le filet entre « calibration lue dans les EXIF » et « 250 vues stitchées
puis uploadées » : à lancer sur chaque nouvelle série avant le passage pleine résolution.
