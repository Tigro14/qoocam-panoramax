#!/usr/bin/env bash
# Assistant pour une sortie : mene les etapes dans l'ordre (QC -> masques -> stitch ->
# tri -> check -> upload) avec l'avancement en tete d'ecran. Les commandes brutes
# correspondantes restent documentees dans le README.
# - chaque etape reste accessible directement par son numero (rejouable) ;
# - a chaque menu, Entree (choix par defaut) lance la premiere etape pas encore faite :
#   une etape reussie -> Entree pour passer a la suivante ;
# - les etapes deja faites sont marquees [ok] (fait au moins une fois : rejouable).
# Usage: ./run.sh brut/SEQUENCE [seq/SORTIE]   (defaut : seq/<nom de la serie>)
set -uo pipefail
cd "$(dirname "$0")"
IN="${1:?usage: ./run.sh brut/SEQUENCE [seq/SORTIE]}"
OUT="${2:-seq/$(basename "$IN")}"
shopt -s nullglob
srcs=("$IN"/Interval_*.JPG)
[ ${#srcs[@]} -gt 0 ] || { echo "AUCUN Interval_*.JPG dans $IN" >&2; exit 1; }
mkdir -p "$OUT"

ask() { local r; read -rp "$1 [${2:-}] : " r; printf '%s' "${r:-$2}"; }
pause() { read -rp $'\n> entree pour continuer ' _; }
done_f() { [ -f "$OUT/.done_$1" ]; }
mark() { touch "$OUT/.done_$1"; }

while :; do
  shopt -s nullglob
  opms=("$IN"/*.opm.png); panos=("$OUT"/*_eq.jpg); rejets=("$IN"/*.rej.JPG)
  # etape suivante = premiere sans marqueur ; les marqueurs traduisent "a reussir au
  # moins une fois", pas "est a jour" (une vue rejetee apres tri => relancer 3 puis 5).
  next=q
  for s in 1 2 3 4 5 6; do done_f "$s" || { next=$s; break; }; done
  marque=()
  for s in 1 2 3 4 5 6; do marque+=("$(done_f $s && echo '[ok]' || echo '  [ ]')"); done
  envoye=("$OUT"/.uploaded_*)
  echo "===================================================================="
  echo " sortie : $IN  ->  $OUT"
  echo " ${#srcs[@]} vues sources | masques nadir ${#opms[@]}/${#srcs[@]} | panoramas ${#panos[@]} | rejetees ${#rejets[@]}$([ ${#envoye[@]} -gt 0 ] && echo " | DEJA UPLOADES sur ${envoye[0]##*.uploaded_}")"
  echo "--------------------------------------------------------------------"
  echo "  ${marque[0]} 1) controle rapide des coutures  (10 vues demi-resolution, ~5 min)"
  echo "  ${marque[1]} 2) preparer les masques nadir    (votre silhouette, AVANT le stitch)"
  echo "  ${marque[2]} 3) traiter toute la sequence     (stitch + GPS, ~1,5 min par vue)"
  echo "  ${marque[3]} 4) trier les vues            (flou + doublons GPS < 3 m, exclusion sur validation)"
  echo "  ${marque[4]} 5) verifier avant upload         (local, rien n'est envoye)"
  echo "  ${marque[5]} 6) uploader sur Panoramax        (choix de l'instance ; login navigateur 1re fois)"
  echo "  q) quitter   ->   entree = etape $next"
  case "$(ask 'choix' "$next")" in
    1) if ./qc10.sh "$IN"; then mark 1; else echo "controle en echec"; fi; pause ;;
    2) if [ ${#srcs[@]} -lt 7 ]; then echo "pas assez de vues (<7) pour les masques"
       elif python3 make_dyn_mask.py "$IN/Interval_*.JPG"; then mark 2
       else echo "masques en echec"; fi; pause ;;
    3) if ./pipeline.sh "$IN" "$OUT"; then mark 3; else echo "stitch en echec"; fi; pause ;;
    4) python3 sharp.py "$IN/Interval_*.JPG"
       if ask "exclure les vues A ECARTER ? (fichiers renommes .rej.JPG, annulable)" o | grep -q o; then
         python3 sharp.py "$IN/Interval_*.JPG" | awk '/A ECARTER/{print $NF}' | while read -r f; do
           mv "$f" "${f%.JPG}.rej.JPG"; echo "rejetee : $(basename "$f")"
         done
       fi
       if ask "dedoublonner les arrets ? (vues a moins de 3 m de la precedente, .rej.JPG)" o | grep -q o; then
         python3 dedup.py --apply "$IN/Interval_*.JPG"
       fi
       # une vue rejetee dont le panorama existe deja (stitch fait avant le tri) : a supprimer, sinon l'upload l'envoie
       for f in "$IN"/Interval_*.rej.JPG; do rm -f "$OUT/$(basename "${f%.rej.JPG}")_eq.jpg"; done
       mark 4; pause ;;
    5) if [ ${#panos[@]} -gt 0 ]; then
         if panoramax_cli check-sequences "$OUT"; then mark 5; else echo "check en echec"; fi; pause
       else echo "aucun panorama - etape 3 d'abord"; fi ;;
    6) if [ ${#panos[@]} -eq 0 ]; then echo "aucun panorama - etape 3 d'abord"
       else inst=$(ask "instance : 1=panoramax.ign.fr  2=panoramax.openstreetmap.fr  ou URL" 1)
            [ "$inst" = 2 ] && inst=panoramax.openstreetmap.fr
            [ "$inst" = 1 ] && inst=panoramax.ign.fr
            if panoramax_cli upload --api-url "https://${inst#https://}" --wait \
                 --title "$(basename "$OUT")" "$OUT";
              then mark 6; touch "$OUT/.uploaded_${inst#https://}"
              else echo "upload en echec. Login : panoramax_cli login --api-url https://$inst."
                   echo "Si l'erreur dit 'Upload Set ... not found' : le lot repris est mort cote"
                   echo "serveur, supprimer $OUT/_panoramax.txt puis relancer (le CLI reprend ce lot)."
            fi; pause
       fi ;;
    *) break ;;
  esac
done
echo "les panoramas sont dans $OUT ; apres upload, verifier le rendu publie sur le site"
echo "(floutage vise/plaque fait cote serveur, un outil de correction existe en ligne)."
