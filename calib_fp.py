#!/usr/bin/env python3
"""Empreinte de la calibration usine (blob EXIF LENS=), partagee par le pipeline.
Deux etats du boitier = deux empreintes (reparation 2025->2026 : yaw inter-axes 179,90 ->
179,97 deg). Les masques nadir de base sont nommes par empreinte (op_mask_<sha>.png) et
choisis automatiquement par serie : un boitier repare exige un masque retune, rien d'autre.
blend_stitch.py est un script top-level (tout s'execute a l'import) -> sa rig_calib est
extraite par AST (meme astuce que test_calib.py)."""
import ast, hashlib, os, re, struct, subprocess
import numpy as np

_DIR = os.path.dirname(os.path.abspath(__file__))


def rig_calib(src):
    tree = ast.parse(open(os.path.join(_DIR, 'blend_stitch.py')).read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rig_calib')
    ns = dict(re=re, struct=struct, subprocess=subprocess, np=np)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), 'blend_stitch.py', 'exec'), ns)
    return ns['rig_calib'](src)


def sha_of(cal):
    b = struct.pack('<16f', cal['f'], cal['cx'], cal['cy'], *cal['k'], *cal['R'].ravel())
    return hashlib.sha256(b).hexdigest()[:16]
