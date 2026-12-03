# QooCam 3 Ultra → Panoramax

Transformer des JPG dual-fisheye 96 MP de la QooCam 3 Ultra en panoramas
équirectangulaires publiés sur [Panoramax](https://panoramax.fr) (photo de rue libre,
IGN / OpenStreetMap France), **entièrement sous Linux** — QooCam Studio (privateur,
Windows/macOS seulement) n'est jamais nécessaire. Ce dépôt fait le stitch, le nadir et
l'injection GPS ; l'upload utilise [panoramax_cli](https://docs.panoramax.fr/cli/), le
client officiel du projet Panoramax.

Le chemin complet tient en trois étapes : **prendre les vues** → **les traiter** →
**les uploader**. Chaque étape est détaillée ci-dessous dans l'ordre.

## Ce qu'il faut

- une **QooCam 3 Ultra** (ou tout boîtier sortant des JPG dual-fisheye avec GPS dans les
  EXIF), une **powerbank USB-C** (autonomie caméra ~50 min) et une SD rapide (V60/V90) ;
- Linux avec **exiftool** + numpy/opencv par les paquets du système :
  `sudo apt install libimage-exiftool-perl python3-numpy python3-opencv` ;
- le client d'upload (PyPI — le pip système est bloqué sur les distros récentes) :
  `uv tool install panoramax_cli` (ou `pipx install panoramax_cli`) ;
- variante tout-en-venv si vous préférez : `uv venv && uv pip install -r requirements.txt` ;
- un **compte sur une instance Panoramax** ([panoramax.ign.fr](https://panoramax.ign.fr),
  [panoramax.openstreetmap.fr](https://panoramax.openstreetmap.fr)…) — **lisez les CGU
  sur le site une fois connecté**, sinon l'upload répond 403.

## 1. Prendre les vues

Réglages caméra (vérifiés : FAQ Kandao, wiki OSM, forums Mapillary/GéoCommuns) :

- mode **Interval**, **96 MP, JPG seul** — pas de DNG en intervalle (183 Mo × 0,5/s =
  91 Mo/s, sature l'écriture pour un gain minime) ;
- **exposition manuelle, shutter 1/200–1/500 le jour, ISO auto** : l'intervalle réglé
  est une latence *après* sauvegarde, le cadencement réel vaut
  `max(shutter + 2 s, taille ÷ vitesse SD × 120 %)` — en tout auto le shutter s'allonge
  et l'intervalle s'envole silencieusement ;
- **DR Boost OFF** : activé il bride la photo à 24 MP. À 96 MP compenser par l'**EV** :
  +0,0 ciel bleu, +0,3 rues ombragées, +0,3–0,7 ciel blanc — on crame le ciel, on
  protège la rue ;
- AWB, anti-flicker **50 Hz**, timer OFF, GPS accroché avant de partir.

**Espacement des vues** — distance = vitesse × intervalle : marche ~3 m ✓, vélo
20 km/h ~11 m ✓ (viser ≤ ~15 m), voiture 50 km/h ~28 m ✗ — au-delà Panoramax peut
scinder la séquence. Un trou > ~15 m dans la trace (feu rouge, pause) la scinde aussi.

**Montage** — le boîtier n'a **pas de boussole** : fixer l'objectif avant vers l'avant
du déplacement (Panoramax recalcule l'orientation depuis la trace GPS), caméra tendue à
~1,5–2 m, allure régulière, commencer et finir sur le trottoir.

## 2. Traiter une sortie

Débutant : une seule commande mène tout le processus (contrôle coutures → masques →
stitch → tri des floues → vérification → upload), avec l'avancement affiché. Chaque
étape reste accessible par son numéro (rejouable) ; le choix est prérempli sur la
première étape pas encore faite — **Entrée** enchaîne donc naturellement une étape
réussie vers la suivante. À l'upload, le choix de l'instance est demandé
(`panoramax.ign.fr` par défaut, `panoramax.openstreetmap.fr` ou une autre URL) :

```bash
./run.sh brut/SEQUENCE
```

Pour dérouler les étapes une par une (`IN` = dossier des `Interval_*.JPG` déchargés
de la caméra, `OUT` = dossier de sortie à créer) :

```bash
./qc10.sh brut/SEQUENCE                  # contrôle rapide : 10 vues stitchées demi-rés
                                         # + planches des coutures (avant de tout lancer)
python3 make_dyn_mask.py 'brut/SEQUENCE/Interval_*.JPG'
                                         # masque nadir par vue (votre silhouette sous
                                         # l'appareil) — régénéré à chaque sortie
./pipeline.sh brut/SEQUENCE seq/SORTIE   # stitch pleine résolution + réinjection GPS
                                          # (sortie native : 12672px pleine frame, 6336px
                                          # si la caméra est en mode demi-cadre)
                                         # (~83 s/vue : 250 vues ≈ 35 min)
python3 sharp.py seq/SORTIE              # liste les vues floues (mouvement de marche),
                                         # les supprimer avant d'uploader
python3 dedup.py --apply 'brut/SEQUENCE/Interval_*.JPG'
                                          # doublons GPS (arrets, feux) : une vue a moins
                                          # de 3 m de la precedente est renommee .rej.JPG
```

Le nadir : `make_dyn_mask.py` affine le gabarit de silhouette — le bon gabarit est
trouvé tout seul selon la calibration usine de la série, et `pipeline.sh` avertit si
une série sort d'un boîtier réparé (plus de détails dans [DEVELOPERS.md](DEVELOPERS.md)).
Sans masque, vous apparaissez debout au pied de chaque panorama.

## 3. Uploader sur Panoramax

```bash
panoramax_cli check-sequences seq/SORTIE   # local, rien n'est envoyé : simule le
                                           # découpage serveur, vérifie GPS/date dans les EXIF
panoramax_cli login --api-url https://panoramax.ign.fr   # ouvre le navigateur une fois
panoramax_cli upload --api-url https://panoramax.ign.fr --wait \
    --title NOM_DE_SEQUENCE seq/SORTIE       # --title : nom public de la séquence
                                             # (sinon c'est le chemin du dossier)
```

Doit sortir « All pictures have valid EXIF metadata ». Deux avertissements sont normaux
avec cette caméra : pas de cap (pas de boussole, le serveur recalcule depuis la trace
GPS) et pas de précision GPS (le serveur l'estime depuis le DOP). Choisissez la licence
à l'upload (CC-BY ou CC-BY-SA) ; le floutage visages/plaques est fait côté serveur —
vérifier le rendu publié et corriger les ratés avec l'outil intégré du site.

Le CLI se souvient du lot envoyé dans `seq/SORTIE/_panoramax.txt` pour reprendre un
upload interrompu. Si le serveur a purgé ce lot entre temps, l'upload échoue avec
« Upload Set … not found » : supprimer ce fichier et relancer.

## À quoi sert chaque fichier

| Fichier | Rôle | Quand le lancer |
|---|---|---|
| `run.sh` | **le menu guidé** : mène toutes les étapes d'une sortie, du contrôle à l'upload | la seule commande qu'un débutant doit connaître |
| `pipeline.sh` | stitch de toute la séquence + réinjection GPS/EXIF (l'étape 3 du menu) | à chaque sortie |
| `blend_stitch.py` | assemble les deux fisheyes en un panorama sans coupure (le cœur du projet) | appelé par `pipeline.sh` |
| `make_dyn_mask.py` | affine par vue le masque de votre silhouette au nadir | à chaque sortie, **avant** `pipeline.sh` |
| `make_op_mask.py` | fabrique le gabarit de silhouette (nommé d'après la calibration usine) | une fois par boîtier/taille |
| `calib_check.py` | détecte un boîtier réparé : aucune silhouette réglée pour la calibration de la série | appelé tout seul par `pipeline.sh`/`qc10.sh` |
| `sharp.py` | score de netteté, signale les vues floues | après le stitch |
| `dedup.py` | doublons GPS : vue à moins de 3 m de la précédente → `.rej.JPG` | après le stitch, avant upload |
| `qc10.sh` | pré-contrôle des coutures sur 10 vues demi-résolution | avant un run complet, par série |
| `show_mask.py` | affiche le trou nadir effectivement comblé (debug) | doute sur le rendu |
| `test_calib.py` | auto-test du parseur de calibration EXIF | en developing le stitch |
| `op_mask_520b3e9c8525d4ed.png` | gabarit de silhouette de la caméra actuelle — le nom **est** l'empreinte de sa calibration usine | (donnée, ne pas toucher) |

## Organisation des données

```
brut/        exports carte de la caméra (JPG dual-fisheye + .opm.png générés à côté) — hors git (gros)
seq/         panoramas équirect par sortie — hors git (régénérables depuis brut/)
gpx/         traces téléphone — hors git
secrets.env  tokens API Panoramax — hors git (voir secrets.env.example)
```

Tant que `brut/` est conservé, tout le reste se régénère.

## Pour aller plus loin

[DEVELOPERS.md](DEVELOPERS.md) — ce que fait le stitcher en détail, pourquoi pas QooCam
Studio, les constantes de calibration par série et l'outillage de développement.

## Crédits

- l'équipe [Panoramax](https://panoramax.fr) — la plateforme et son client d'upload
  [panoramax_cli](https://pypi.org/project/panoramax_cli/) (MIT, non réimplémenté ici) ;
- [sgblur](https://github.com/cquest/sgblur) — le floutage visages/plaques, fait côté
  serveur Panoramax ;
- le [wiki OSM (Kandao QooCam 3)](https://wiki.openstreetmap.org/wiki/Images_for_Panoramax/The_camera/Kandao_QooCam_3)
  et les forums Mapillary/GéoCommuns — les réglages caméra validés ci-dessus ;
- Kandao — la calibration optique usine embarquée dans les EXIF des JPG, que ce stitcher
  utilise comme source de géométrie.

## Licence du code

MIT (voir LICENSE). Les panoramas publiés sur Panoramax sont sous licence libre
(CC-BY ou CC-BY-SA, au choix à l'upload).
