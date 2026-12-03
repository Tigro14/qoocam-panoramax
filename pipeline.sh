#!/usr/bin/env bash
# Flux 100% linux QooCam 3 Ultra : JPG dual-fisheye (96MP, GPS EXIF) -> équirectangulaire géolocalisé sans coupure.
# Usage: ./pipeline.sh brut/20261129_163430_Interval seq/20261129_test [largeur hauteur]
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
for src in "${srcs[@]}"; do
  case "$src" in *.rej.JPG) continue;; esac      # tri du run.sh etape 4 :Interval_*.JPG matche aussi .rej.JPG
  out="$OUT/$(basename "$src" .JPG)_eq.jpg"
  python3 blend_stitch.py "$src" "$out" "$W" "$H" || { echo "AVERTISSEMENT: stitch rate, saute $src" >&2; continue; }
  # le stitch jette les EXIF : on réinjecte GPS + horodatage + Make/Model de l'original
  exiftool -quiet -quiet -overwrite_original -TagsFromFile "$src" \
    '-EXIF:DateTimeOriginal' '-EXIF:SubSecTimeOriginal' '-EXIF:Make' '-EXIF:Model' '-GPS:all' "$out" || echo "AVERTISSEMENT: pas de GPS/EXIF réinjecté dans $out" >&2
done
echo "OK: $(ls "$OUT"/*_eq.jpg | wc -l) panoramas -> $OUT"
