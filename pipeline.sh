#!/usr/bin/env bash
# Flux 100% linux QooCam 3 Ultra : JPG dual-fisheye (96MP, GPS EXIF) -> équirectangulaire géolocalisé sans coupure.
# Usage: ./pipeline.sh brut/20261129_163430_Interval seq/20261129_test [largeur hauteur]
set -euo pipefail
IN="$1"; OUT="$2"; W="${3:-12672}"; H="${4:-6336}"   # 12672x6336 = fidélité native (~35 px/degré)
cd "$(dirname "$0")"
mkdir -p "$OUT"
for src in "$IN"/Interval_*.JPG; do
  out="$OUT/$(basename "$src" .JPG)_eq.jpg"
  python3 blend_stitch.py "$src" "$out" "$W" "$H"
  # le stitch jette les EXIF : on réinjecte GPS + horodatage + Make/Model de l'original
  exiftool -quiet -overwrite_original -TagsFromFile "$src" \
    '-EXIF:DateTimeOriginal' '-EXIF:SubSecTimeOriginal' '-EXIF:Make' '-EXIF:Model' '-GPS:all' "$out" || echo "AVERTISSEMENT: pas de GPS/EXIF réinjecté dans $out" >&2
done
echo "OK: $(ls "$OUT"/*_eq.jpg | wc -l) panoramas -> $OUT"
