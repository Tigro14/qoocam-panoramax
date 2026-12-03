#!/usr/bin/env python3
"""Tri de netteté : écarte les frames floues (mouvement de marche). Score = variance de Laplacien.
Usage: python3 sharp.py seq/DOSSIER [seuil]  -> affiche la liste triée, suggestion de suppression sous le seuil."""
import sys, glob
import cv2

pat = sys.argv[1]
seuil = float(sys.argv[2]) if len(sys.argv) > 2 else 25.0
if not pat.endswith(('.jpg', '.JPG')):                      # dossier de panoramas (defaut) ou motif de vues sources
    pat = f"{pat}/*_eq.jpg"
scores = []
for f in sorted(glob.glob(pat)):
    img = cv2.imread(f, cv2.IMREAD_GRAYSCALE)
    img = cv2.resize(img, (1500, 750))
    scores.append((cv2.Laplacian(img, cv2.CV_64F).var(), f))
for s, f in sorted(scores):
    print(f"{s:8.1f}  {'A ECARTER' if s < seuil else '          '}  {f.split('/')[-1]}")
