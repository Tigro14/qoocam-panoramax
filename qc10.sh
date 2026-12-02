#!/usr/bin/env bash
# QC : 10 JPG espacés dans la séquence de test -> stitch demi-résolution + planches de contrôle.
set -uo pipefail
cd "$(dirname "$0")"
D="${1:-brut/test/20261129_165755_Interval}"
Q=/tmp/opencode/360-test/qc10
mkdir -p "$Q"
rm -f "$Q"/f*.jpg
shopt -s nullglob
ALL=("$D"/Interval_*.JPG)
[ ${#ALL[@]} -gt 0 ] || { echo "AUCUN Interval_*.JPG dans $D" >&2; exit 1; }
python3 calib_check.py "$D/Interval_*.JPG"
step=$(( ${#ALL[@]} / 10 + 1 ))                     # ~10 vues espacees dans la serie
for ((i = 0; i < ${#ALL[@]}; i += step)); do
  echo "=== ${ALL[i]} ==="
  python3 blend_stitch.py "${ALL[i]}" "$Q/f$i.jpg" 6336 3168
done
python3 - "$Q" <<'EOF'
import sys, numpy as np, cv2, glob
Q = sys.argv[1]
files = sorted(glob.glob(f"{Q}/f*.jpg"))
thumbs, s1, s2 = [], [], []
for f in files:
    im = cv2.imread(f)
    h, w = im.shape[:2]
    thumbs.append(cv2.resize(im, (1300, 650)))
    c1, c2 = w // 2 + 1560, w // 2 - 1560            # centres des recouvrements (177,2° mesurés)
    for crop, name in ((c1, s1), (c2, s2)):
        crop = int(crop % w)
        x0 = (crop - 300) % w
        patch = np.concatenate([im[500:1500, x0:], im[500:1500, :x0]], axis=1) if x0 > crop else im[500:1500, x0:x0 + 600]
        name.append(cv2.resize(patch, (480, 800)))
def sheet(imgs, cols, path):
    wmax = cols * imgs[0].shape[1]
    rows = []
    for i in range(0, len(imgs), cols):
        r = np.concatenate(imgs[i:i + cols], axis=1)
        if r.shape[1] < wmax:
            r = np.concatenate([r, np.full((r.shape[0], wmax - r.shape[1], 3), 255, np.uint8)], 1)
        rows.append(np.concatenate([r, np.full((6, r.shape[1], 3), 255, np.uint8)], axis=0))
    cv2.imwrite(path, np.concatenate(rows, axis=0), [cv2.IMWRITE_JPEG_QUALITY, 92])
sheet(thumbs, 2, f"{Q}/sheet_pano.jpg")
sheet(s1, 5, f"{Q}/sheet_couture1.jpg")
sheet(s2, 5, f"{Q}/sheet_couture2.jpg")
print("planches:", f"{Q}/sheet_pano.jpg", f"{Q}/sheet_couture1.jpg", f"{Q}/sheet_couture2.jpg")
EOF
