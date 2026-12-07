#!/usr/bin/env bash
# Flux 100% linux QooCam 3 Ultra : JPG dual-fisheye (96MP, GPS EXIF) -> équirectangulaire géolocalisé sans coupure.
# Usage: ./pipeline.sh brut/20261129_163430_Interval seq/20261129_test [largeur hauteur]
# JOBS=n (defaut 2) : vues cousues en parallele. Une vue = ~40 s mais un seul coeur travaille
# (remplissage multi-echelles et Laplacian en numpy mono-thread), 16 coeurs dormaient a 12 %.
# Limite = RAM : ~3,3 Go par process au pic (mesure /usr/bin/time -v).
set -euo pipefail
IN="$1"; OUT="$2"; cd "$(dirname "$0")"
shopt -s nullglob                                  # dossier mal orthographie -> message clair, pas de crash regex
srcs=("$IN"/Interval_*.JPG)
[ ${#srcs[@]} -gt 0 ] || { echo "AUCUN Interval_*.JPG dans $IN" >&2; exit 1; }
# taille native = largeur source x (12672/13888) : 13888 -> 12672x6336, demi-cadre 6944 -> 6336x3168.
NW=$(python3 -c 'import cv2,sys;print(int(round(cv2.imread(sys.argv[1],0).shape[1]*12672/13888)))' "${srcs[0]}")
W="${3:-$NW}"; H="${4:-$((NW / 2))}"               # 12672x6336 = fidelite native (~35 px/degre)
mkdir -p "$OUT"
python3 calib_check.py "$IN/Interval_*.JPG" \
  || echo "AVERTISSEMENT: serie sans masque nadir regle pour sa calibration (boitier repare ?) — voir DEVELOPERS.md" >&2
stitch_one() {
  local src="$1" out="$OUT/$(basename "$1" .JPG)_eq.jpg"
  [ -f "$out" ] && return 0                        # reprise apres arret : deja cousu (pour tout refaire, supprimer les _eq.jpg)
  python3 blend_stitch.py "$src" "$out" "$W" "$H" || { echo "AVERTISSEMENT: stitch rate, saute $src" >&2; return 0; }
  # le stitch jette les EXIF : on réinjecte GPS + horodatage + Make/Model de l'original
  exiftool -quiet -quiet -overwrite_original -TagsFromFile "$src" \
    '-EXIF:DateTimeOriginal' '-EXIF:SubSecTimeOriginal' '-EXIF:Make' '-EXIF:Model' '-GPS:all' "$out" || echo "AVERTISSEMENT: pas de GPS/EXIF réinjecté dans $out" >&2
}
export -f stitch_one
export OUT W H
printf '%s\n' "${srcs[@]}" | grep -v '\.rej\.JPG' \
  | xargs -P "${JOBS:-2}" -I{} bash -c 'stitch_one "$1"' _ {} \
  || echo "AVERTISSEMENT: des vues ont echoue (voir ci-dessus)" >&2
echo "OK: $(ls "$OUT"/*_eq.jpg | wc -l) panoramas -> $OUT"
