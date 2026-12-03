#!/usr/bin/env bash
# Assistant pour une sortie : mene les etapes dans l'ordre (QC -> masques -> stitch ->
# tri -> check -> upload) avec l'avancement en tete d'ecran. Les commandes brutes
# correspondantes restent documentees dans le README.
# Usage: ./run.sh brut/SEQUENCE [seq/SORTIE]   (defaut : seq/<nom de la serie>)
set -uo pipefail
cd "$(dirname "$0")"
IN="${1:?usage: ./run.sh brut/SEQUENCE [seq/SORTIE]}"
OUT="${2:-seq/$(basename "$IN")}"
shopt -s nullglob
srcs=("$IN"/Interval_*.JPG)
[ ${#srcs[@]} -gt 0 ] || { echo "AUCUN Interval_*.JPG dans $IN" >&2; exit 1; }

ask() { local r; read -rp "$1 [$2] : " r; printf '%s' "${r:-$2}"; }
pause() { read -rp $'\n> entree pour continuer ' _; }

while :; do
  shopt -s nullglob
  opms=("$IN"/*.opm.png); panos=("$OUT"/*_eq.jpg); rejets=("$IN"/*.rej.JPG)
  echo "===================================================================="
  echo " sortie : $IN  ->  $OUT"
  echo " ${#srcs[@]} vues sources | masques nadir ${#opms[@]}/${#srcs[@]} | panoramas ${#panos[@]} | rejetees ${#rejets[@]}"
  echo "--------------------------------------------------------------------"
  echo "  1) controle rapide des coutures    (10 vues demi-resolution, ~5 min)"
  echo "  2) preparer les masques nadir      (votre silhouette, AVANT le stitch)"
  echo "  3) traiter toute la sequence       (stitch + GPS, ~1,5 min par vue)"
  echo "  4) trier les vues floues           (score de nettete, exclusion sur validation)"
  echo "  5) verifier avant upload           (local, rien n'est envoye)"
  echo "  6) uploader sur Panoramax          (login via navigateur la 1re fois)"
  echo "  q) quitter"
  case "$(ask 'choix' q)" in
    1) ./qc10.sh "$IN"; pause ;;
    2) if [ ${#srcs[@]} -lt 7 ]; then echo "pas assez de vues (<7) pour les masques"
       else python3 make_dyn_mask.py "$IN/Interval_*.JPG"; pause; fi ;;
    3) ./pipeline.sh "$IN" "$OUT"; pause ;;
    4) python3 sharp.py "$IN/Interval_*.JPG"
       if ask "exclure les vues A ECARTER ? (fichiers renommes .rej.JPG, annulable)" o | grep -q o; then
         python3 sharp.py "$IN/Interval_*.JPG" | awk '/A ECARTER/{print $NF}' | while read -r f; do
           mv "$f" "${f%.JPG}.rej.JPG"; echo "rejetee : $(basename "$f")"
         done
       fi; pause ;;
    5) if [ ${#panos[@]} -gt 0 ]; then panoramax_cli check-sequences "$OUT"; pause
       else echo "aucun panorama - etape 3 d'abord"; fi ;;
    6) if [ ${#panos[@]} -eq 0 ]; then echo "aucun panorama - etape 3 d'abord"
       else inst=$(ask "instance panoramax" "panoramax.ign.fr")
            panoramax_cli upload --api-url "https://${inst#https://}" "$OUT"; pause; fi ;;
    *) break ;;
  esac
done
echo "les panoramas sont dans $OUT ; apres upload, verifier le rendu publie sur le site"
echo "(floutage vise/plaque fait cote serveur, un outil de correction existe en ligne)."
