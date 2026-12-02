#!/usr/bin/env python3
"""Auto-test du parseur de calibration EXIF (logique la plus fragile de blend_stitch : ancrage
octets 13888/6944 dans le blob LENS=), sur les vraies images des deux series.
blend_stitch.py est un script top-level (tout s'execute a l'import) -> on extrait rig_calib par AST.
Usage: test_calib.py"""
import ast, re, struct, subprocess
import numpy as np

tree = ast.parse(open('blend_stitch.py').read())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rig_calib')
ns = dict(re=re, struct=struct, subprocess=subprocess, np=np)
exec(compile(ast.Module(body=[fn], type_ignores=[]), 'blend_stitch.py', 'exec'), ns)
rig_calib = ns['rig_calib']

for f, y0, y1 in [('brut/test/20250508_155446_Interval/Interval_20250508_155446_000006.JPG', 179.5, 180.0),
                  ('brut/test/20261129_165755_Interval/Interval_20261129_165756_000001.JPG', 179.5, 180.0)]:
    c = rig_calib(f)
    assert c, f'parse echoue sur {f}'
    assert 10300 < c['cx'] < 10500, f'{f}: cx={c["cx"]}'
    assert 3400 < c['cy'] < 3550, f'{f}: cy={c["cy"]}'
    assert 2100 < c['f'] < 2200, f'{f}: f={c["f"]}'
    assert y0 < c['yaw'] < y1, f'{f}: yaw={c["yaw"]}'
    assert abs(c['R'] @ c['R'].T - np.eye(3)).max() < 5e-3
print('OK: calibration usine lisible et dans les bornes sur les 2 series')
