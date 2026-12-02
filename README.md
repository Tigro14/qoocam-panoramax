# Contribuer à OSM + IGN avec la QooCam 3 Ultra

## Cible : Panoramax (avant tout)

[Panoramax](https://panoramax.fr) est la plateforme libre de photos de rue portée par **l'IGN et OpenStreetMap France**. Une photo envoyée là sert aux deux :

- **panoramax.ign.fr** — l'instance IGN (priorité si tu veux faire avancer IGN)
- **panoramax.fr** — l'instance OSM France

Les deux se recouvrent ; choisis-en une comme destination principale. Licence libre (CC-BY / CC-BY-SA), floutage automatique visages/plaques proposé par la plateforme (obligation RGPD côté rue).

**Mapillary** (https://mapillary.com) reste actif et est affiché nativement dans les éditeurs iD et JOSM. Optionnel : y re-uploader les mêmes panoramas si tu veux que ta couverture soit visible partout dans l'écosystème OSM. KartaView existe aussi, inutile de multiplier les plateformes au début.

Côté IGN, l'autre contribution directe et gratuite : tout ce que tu corriges dans OSM (noms de rues, sens uniques, passages piétons) alimente la BANO (Base Adresse Nationale, hébergée par IGN).

## 1. Trouver les rues non couvertes

- Comparer la carte de couverture de Panoramax / Mapillary avec la voirie locale visible dans l'éditeur iD (openstreetmap.org → Modifier).
- Pour les motivés : Overpass Turbo (`overpass-turbo.eu`) avec `way[highway](around:500,lat,lon); out;` pour lister la voirie du quartier, puis cocher mentalement ce qui n'a pas de photos.

## 2. Capturer

Mode **photo interval** (réglages issus du wiki OSM pour QooCam) :

- 96 MP, intervalle réglé à 0 s (≈ 2 s réel entre deux vues)
- Balance des blancs auto (AWB), retardateur off
- **Anti-flicker 50 Hz** (Europe)
- Compensation d'exposition : +0.0 à +0.3 par ciel bleu, +0.3 à +0.7 par ciel lumineux nuageux (brûler le ciel, garder la rue lisible)
- GPS intégré : vérifier qu'il a bien accroché avant de partir (quelques minutes à l'arrêt)

Sur le terrain :

- Marcher à allure régulière, caméra tendue (bras/petit pied à ~1,5–2 m), débuter et finir **sur le trottoir**, pas au milieu de la chaussée
- Une vue supplémentaire aux intersections et passages piétons
- Meilleure lumière : ciel couvert uniforme ou heure oblique ; éviter le contre-jour

Le wiki OSM recommande ~5–10 m entre deux vues en mode piéton : à 5 km/h avec une vue toutes les 2 s, tu es à ~3 m — **au montage, enlever 1 photo sur 2** si la séquence est trop dense.

## 3. Stitcher : `pipeline.sh` (100 % linux, validé sur nos fichiers)

QooCam Studio n'existe pas sous Linux — oublié. Le JPG 96 MP de la caméra est **déjà dual-fisheye coté-à-côte avec GPS dans les EXIF** (vérifié : 13888×6944, deux cercles de rayon 3472 px, FOV lentille ≈ 197°). Le `.kvar` est l'IMU pour la stabilisation Studio, inutile ici. Les DNG ne servent que pour le pipeline Kandao Raw+ (Studio) — les ignorer ; ils sont gardés hors synchronisation Nextcloud (comme l'installeur Windows FocusStudio) dans `~/Data/360/`.

```
./pipeline.sh brut/test/20261129_165755_Interval seq/20261129_test   # blend_stitch.py (équirect 12672×6336, couture recherchée) + réinjection GPS/EXIF
python3 sharp.py seq/20261129_test                                  # score de netteté, trier les frames floues
```

Mesures sur nos bruts : ≈ 17 s par panorama pleine résolution, GPS ressorti intact.

**Pourquoi pas de stitch ffmpeg seul** : la couture tombait en verticale fixe sur les façades (kiosque à 2 m → coupure de 1° visible). `blend_stitch.py` rend donc un équirect **par lentille**, aligne les deux avec le **yaw des axes des lentilles, lu dans la calibration usine EXIF** (`LENS=`, `acos R[2,2]` : mesuré 179,90° sur la série 2025 et 179,97° sur celle de 2026 — forçable en dernier argument du script). L'estimation par image a été abandonnée : dans les recouvrements (±90° de l'axe) la base des lentilles est perpendiculaire à la vue, la parallaxe des objets proches écrase le signal, et elle papillonnait de 145° à 210° selon l'image de test. L'ancienne constante mécanique 177,3° (vérifiée à l'œil pixel à pixel avant d'exploiter les EXIF) n'est plus la source : le yaw vient de la calibration d'usine de CHAQUE série, qui suit donc la réparation du boîtier. Puis **pose la couture** dans le recouvrement : **une verticale par azimut**, à la colonne où les deux vues diffèrent le moins en moyenne sur toute la hauteur (comme les tables `fovs_[360]` de QooCam Studio déduites du déassemblage, `QOOCAM_ALGO.md`), bornée à la zone où **les deux lentilles ont de vraies données** (le recouvrement réel = intersection des emprises `fov/2`, asymétrique parce que le yaw n'est pas exactement 180° et les centres des cercles pas aux moitiés exactes : 9205–9708 px d'un côté, 2774–3467 de l'autre ; hors emprise ffmpeg étale le bord du cercle, ce qui donnait un faux coût bas et une bande grise/étalée de plusieurs centaines de px). Un chemin **DP** ligne par ligne (`SEAM_VERTICAL = False`) est gardé sous le coude pour le jour : la nuit, sur le bruit, il papillonnait et balayait toute la fenêtre de 17°, ce qui peignait **deux bandes en S par jointure avec le contenu échangé de part et d'autre** — exactement ce que voyait l'œil sur les vues de 16h34. Le chemin, quelle que soit sa source, est ensuite **lissé** (médian 401 px + polynôme ordre 4) pour ne jamais peindre de ligne anguleuse dans les murs (angle du kiosque, arrachement du mur « LOLA »). **De jour le DP (`SEAM_VERTICAL = False`) tient la route** (désaccord 14-16, il glisse hors des objets) — le papillonnage nocturne restait cantonné à ±60 px une fois lissé. Le **coût de couture est devenu relatif** (`|L−R|/(L+R+30)`) : en absolu, une pub noir à 50 cm gagnait systématiquement (noir+noir = coût 0) et la couture traversait les panneaux sombres en peignant un coin noir (vue 000006 de 2025). Le boîtier a été **réparé entre la série de mai 2025 et celle de nov. 2026** : les constantes (roll 6241, pitch ; le yaw venant des EXIF de chaque série) recollent aux deux séries telles quelles (coutures de jour propres sans retouche), mais **revalider ces constantes sur chaque nouvelle série** avant de conclure quoi que ce soit. Le fondu n'est plus une rampe 3 px mais un **assemblage multibande** (pyramide de Laplacian, 6 niveaux) avec la rampe power de l'app (`returnBlendingW`, feather 0,10 → bande ≈ 1,8°, power 4,7) à chaque niveau, la bande valant `12·2^niveau` px : les **détails** sont coupés serrés (≈ 12 px) et les **basses fréquences** (couleur, lumière) fondent sur la rampe large de l'app. Une rampe unique de 1,8° peignait en effet **deux images côte à côte** (bande doublon ~300 px) quand un objet très proche (abri de bus à ~1 m) traversait la couture : le multibande garde le contour net sans ressaut coloré, sans réglage. Attention au piège vu au passage : sur ce pipeline, un `cv2.remap` dont la carte y vaut `dy` au lieu de `y + dy` remplace toute l'image par les 50 premières lignes — une bande plate « couleur ciel » sur toute la zone exclusive d'une lentille. Le **désalignement vertical résiduel** (le « raccord pas OK ») est un **pitch du rig** : la lentille R est inclinée d'≈ 1,6° par rapport à L, ce qui donne un décalage vertical `dy = −8 + 56·sin(lat)` px (0 à l'horizon, +38 à +55° d'élévation, −60 à −70°), mesuré concordant sur 3 vues de nuit (~600 tuiles corrélées CCMN sous-pixel) et confirmé visuellement (grille de faux plafond continue à la couture avec, ressaut de ~40 px sans). `blend_stitch.py` applique donc un **remap vertical de R par fit automatique par vue** (tuiles CCMN, `PITCH = True` / `PITCH_FIT = True`, validé de jour). La nuit, les guirlandes quasi périodiques créent de faux pics de corrélation (fenêtre ±140 px) et le fit sort n'importe quoi : passer `PITCH_FIT = False` et revenir aux constantes boîtier `dy = −8 + 56·sin(lat)` px. La corrélation de tuiles 2 axes a aussi définitivement innocenté le yaw (dx ≈ ±30 px près de l'horizon aux deux coutures, roll boîte 6241 optimal face aux candidats 6041/5901 sur crop agrandi) : les bandes doublons venaient du pitch, pas du yaw. Le désaccord mesuré le long des coutures chute de 60 à 23 niveaux sur 000021. La marche de luminance visible le long de la couture (« bande » sur un immeuble à >20 m, mesurée 14–21 niveaux sur le ciel) est **photométrique**, pas géométrique : les deux lentilles/capteurs n'ont pas la même couleur. `blend_stitch.py` cale donc R sur L **globalement** (gain par canal clampé [0,95–1,10] + offset, médianes sur les pixels plats = ciel des deux recouvrements, seulement si ≥ 150 px plats aux deux endroits — sinon pas d'avis) : plus de bande de couleur aux coutures. La version **locale** autour du chemin (offset par blocs de 32 px, rampe cosinus sur la moitié du recouvrement) avait été abandonnée puis **réactivée** : le global seul laissait jusqu'à **60 niveaux** de marche locale le long des coutures sur 000019 (vignettage — le ressaut varie avec la position), visible en verticale large après fondu multibande. La version réactivée ne peint plus les façades car elle exige du « plat » des DEUX côtés du chemin (porte d'entrée : ±30 px autour du chemin plats à gauche ET à droite, sinon pas d'avis) et ne corrige que le côté R avec fondu vers 0 au bord du recouvrement. Le résidu vient du vignettage (dégradé en x le long du recouvrement, un calage global ne peut pas tout aplater) — à revérifier de jour. Le contrôle sur 10 JPG éloignés de la séquence donne des coutures correctes sur 10/10 (une `OverflowError` NumPy 2 sur le DP — backpointeurs int8 — corrigée au passage). Ce qui reste : un doublement là où un objet est à moins de ~2 m des lentilles (parallaxe des 8 cm entre objectifs ≈ 2° aux recouvrements) — inévitable géométriquement, QooCam Studio pareil ; la parade est de ne pas coller aux façades. `fisheye-unwrapper` et OpenCV `Stitcher` testés puis écartés (couture franche / échoue au-delà de 180°).

## 4. Uploader

- **Panoramax** : installé (`uv tool install panoramax_cli`, v1.4.1). Vérifier localement avant d'envoyer : `panoramax_cli check-sequences seq/DOSSIER` (simule le découpage de séquences du serveur, rien n'est envoyé). Upload : `panoramax_cli upload seq/DOSSIER -u https://panoramax.ign.fr` (ou bouton « Upload » du site). La plateforme géolocalise via EXIF, recalcule les trajectoires, et floute visages/plaques. Vérifier le rendu publié une fois le traitement fini.
- Avertissements acceptés de `check-sequences` : pas de cap (la QooCam n'a pas de boussole, à déduire plus tard du cap GPS si besoin) ni de précision GPS (absente des EXIF caméra). Make/Model, heure et GPS sont bien réinjectés par `pipeline.sh`.
- **Mapillary (optionnel)** : Desktop Uploader (actuellement 5.2.x), mêmes fichiers.

## 5. Floutage : rien à faire

Panoramax floute automatiquement visages, plaques et panneaux (moteur [sgblur](https://github.com/cquest/sgblur), YOLOv11) avant publication ; Mapillary idem côté serveur. Pas de modèle local dans le flux.

Garder seulement : vérifier le rendu publié une fois (visages de profil, plaques de biais ratés) → outil de correction intégré aux deux plateformes. Ne flouter localement (sgblur auto-hébergé en étape du pipeline) que si besoin de fichiers expurgés hors plateforme.

Tri qualité optionnel avant upload : test de netteté 5 lignes (variance de Laplacien OpenCV) pour écarter les frames floues du mode intervalle. Étapes v2 possibles si le besoin grandit : [panomoche](https://github.com/cquest/panomoche) (tri complet avec raisons, stack PyTorch lourde) — cquest n'a en revanche aucun stitcher dual-fisheye, ce maillon reste au pipeline local.

## 6. Cartographier avec ses photos

C'est là que la contribution OSM prend tout son sens — les photos mal couvertes servent d'abord à corriger la carte :

- **iD** (dans le navigateur) : couches image Mapillary/KartaView intégrées
- **JOSM** : plugin « Panoramax » (Marketplace) pour afficher ses propres photos et celles d'IGN dans l'éditeur

À relev er rue par rue : noms de rues, sens uniques, trottoirs/`sidewalk`, passages piétons, feux, limitation de vitesse, numérotation des bâtiments, accès PMR.

## Arborescence suggérée

```
360/
  brut/        # exports carte + .kvar, jamais touchés
  seq/         # JPG équirectangulaires par sortie (date + quartier)
  gpx/         # traces téléphone si besoin
```

Nextcloud fait déjà la sauvegarde ; pas besoin de backup supplémentaire tant que `brut/` est conservé (les séquences se régénèrent depuis les bruts).
