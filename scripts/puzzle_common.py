#!/usr/bin/env python3
"""
geo-puzzle 共通モジュール。

都道府県ごとの設定読み込み・投影パラメータの自動計算・ポリゴン処理・STL 書き出し
を gen_stl.py / gen_frame.py で共有する。

投影パラメータは境界データから決定的に計算されるため、
両スクリプトで必ず同一の座標系になる。
"""
import json, math, os, struct
from collections import defaultdict
import numpy as np

METERS_PER_DEGREE = 111320.0

# config/{pref}.json で上書き可能なデフォルト値
DEFAULTS = dict(
    targetSizeMm=400.0,        # パズル全体の長辺サイズ (mm)
    maxSectionWidthMm=185.0,   # フレーム 1 セクションの最大幅 (mm)
    detailMm=0.15,             # ピース表面の目標解像度 (mm) → DEM ズームを自動選択
    zScale=1.0,                # 高さ方向の倍率
    baseThickMm=3.0,           # ピースのベース厚さ (mm)
    pieceClearanceMm=0.3,      # ピース外周の収縮量 (mm)
    frameClearanceMm=0.3,      # フレームポケットの拡張量 (mm)
    keepAllPartsCodes=[],      # 飛び地・離島をすべて残す市区町村コード
)


def base_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir(pref):
    return os.path.join(base_dir(), 'public', 'data', pref)


def dem_cache_dir():
    return os.path.join(base_dir(), '.cache', 'dem')


def normalize_pref(arg):
    if not arg.isdigit() or not (1 <= int(arg) <= 47):
        raise SystemExit(f'不正な都道府県コード: {arg}（01〜47 を指定してください）')
    return arg.zfill(2)


def load_config(pref):
    cfg = dict(DEFAULTS)
    path = os.path.join(base_dir(), 'config', f'{pref}.json')
    if os.path.exists(path):
        with open(path) as f:
            cfg.update(json.load(f))
    return cfg


def load_manifest(pref):
    path = os.path.join(data_dir(pref), 'manifest.json')
    if not os.path.exists(path):
        raise SystemExit(
            f'manifest が見つかりません: {path}\n'
            f'先に `npm run data:fetch -- {pref}` を実行してください。')
    with open(path) as f:
        return json.load(f)


def load_boundary(pref, code):
    path = os.path.join(data_dir(pref), 'boundary', f'{code}.json')
    with open(path) as f:
        return json.load(f)


# ── ポリゴン処理 ────────────────────────────────────────────────────────────
def ring_area(ring):
    n = len(ring)
    a = 0.0
    for i in range(n):
        j = (i + 1) % n
        a += ring[i][0] * ring[j][1] - ring[j][0] * ring[i][1]
    return abs(a) / 2.0


def find_main_component(candidates, coord_decimals=5):
    """共有頂点でつながるポリゴン群のうち面積最大の連結成分を返す。"""
    n = len(candidates)
    if n == 0:
        return set()
    coord_to_polys = defaultdict(list)
    for i, (_, rings) in enumerate(candidates):
        for pt in rings[0]:
            key = (round(pt[0], coord_decimals), round(pt[1], coord_decimals))
            coord_to_polys[key].append(i)
    parent = list(range(n))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        px, py = find(x), find(y)
        if px != py: parent[px] = py
    for polys in coord_to_polys.values():
        if len(polys) > 1:
            for o in polys[1:]: union(polys[0], o)
    comp_area = defaultdict(float)
    for i, (area, _) in enumerate(candidates): comp_area[find(i)] += area
    main_root = max(comp_area, key=comp_area.__getitem__)
    return {i for i in range(n) if find(i) == main_root}


def feature_to_polygons(feature, keep_all=False):
    """GeoJSON Feature からポリゴン（リング列のリスト）を抽出する。

    keep_all=False の場合、面積最大の連結成分のみを残す（飛び地・離島の除外）。
    """
    geom = feature['geometry']
    candidates = []
    def add_poly(coords):
        rings = [[(p[0], p[1]) for p in ring] for ring in coords]
        candidates.append((ring_area(rings[0]), rings))
    if geom['type'] == 'Polygon':
        add_poly(geom['coordinates'])
    elif geom['type'] == 'MultiPolygon':
        for poly in geom['coordinates']: add_poly(poly)
    if not candidates:
        return []
    if keep_all:
        return [rings for _, rings in candidates]
    main_idx = find_main_component(candidates)
    excluded = len(candidates) - len(main_idx)
    if excluded:
        print(f'  飛び地除外: {excluded} ポリゴン')
    return [rings for i, (_, rings) in enumerate(candidates) if i in main_idx]


def load_all_polygons(pref, manifest, cfg):
    """全市区町村のポリゴンを {code: polygons} で返す。"""
    keep_all = set(cfg['keepAllPartsCodes'])
    result = {}
    for m in manifest['municipalities']:
        code = m['code']
        feat = load_boundary(pref, code)
        result[code] = feature_to_polygons(feat, keep_all=code in keep_all)
    return result


# ── 投影レイアウト ──────────────────────────────────────────────────────────
def compute_layout(polys_by_code, cfg):
    """全ポリゴンの bbox から投影中心とスケールを自動計算する。

    Returns dict:
      center_lat, center_lon : 投影中心（bbox 中心）
      cos_center             : cos(center_lat)
      xy_scale               : mm / m（長辺が targetSizeMm になるスケール）
      width_mm, height_mm    : パズル全体サイズ
    """
    min_lon = min_lat = math.inf
    max_lon = max_lat = -math.inf
    for polys in polys_by_code.values():
        for rings in polys:
            for lon, lat in rings[0]:
                min_lon = min(min_lon, lon); max_lon = max(max_lon, lon)
                min_lat = min(min_lat, lat); max_lat = max(max_lat, lat)
    center_lat = (min_lat + max_lat) / 2
    center_lon = (min_lon + max_lon) / 2
    cos_center = math.cos(center_lat * math.pi / 180)
    width_m  = (max_lon - min_lon) * cos_center * METERS_PER_DEGREE
    height_m = (max_lat - min_lat) * METERS_PER_DEGREE
    xy_scale = cfg['targetSizeMm'] / max(width_m, height_m)
    return dict(
        center_lat=center_lat, center_lon=center_lon, cos_center=cos_center,
        xy_scale=xy_scale,
        width_mm=width_m * xy_scale, height_mm=height_m * xy_scale,
    )


def lonlat_to_mm(lon, lat, layout):
    x = (lon - layout['center_lon']) * layout['cos_center'] * METERS_PER_DEGREE * layout['xy_scale']
    y = (lat - layout['center_lat']) * METERS_PER_DEGREE * layout['xy_scale']
    return x, y


# ── 二値膨張（scipy 非依存） ────────────────────────────────────────────────
def dilate_square(mask, k):
    """(2k+1)×(2k+1) の正方形構造要素による膨張。"""
    out = mask.copy()
    for _ in range(k):
        prev = out.copy()
        out[1:, :]  |= prev[:-1, :]
        out[:-1, :] |= prev[1:, :]
        out[:, 1:]  |= prev[:, :-1]
        out[:, :-1] |= prev[:, 1:]
        out[1:, 1:]   |= prev[:-1, :-1]
        out[1:, :-1]  |= prev[:-1, 1:]
        out[:-1, 1:]  |= prev[1:, :-1]
        out[:-1, :-1] |= prev[1:, 1:]
    return out


def dilate_rows(rows, k):
    """1 次元の行マスクを上下 k 行ずつ膨張。"""
    out = rows.copy()
    for _ in range(k):
        prev = out.copy()
        out[1:]  |= prev[:-1]
        out[:-1] |= prev[1:]
    return out


# ── STL ─────────────────────────────────────────────────────────────────────
STL_TRI = np.dtype([('n','<3f4'),('v0','<3f4'),('v1','<3f4'),('v2','<3f4'),('a','<u2')])


def make_tris(p0, p1, p2):
    e1 = p1 - p0; e2 = p2 - p0
    n = np.cross(e1, e2)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln = np.where(ln > 0, ln, 1.0)
    n = (n / ln).astype(np.float32)
    out = np.zeros(len(p0), dtype=STL_TRI)
    out['n'] = n
    out['v0'] = p0.astype(np.float32)
    out['v1'] = p1.astype(np.float32)
    out['v2'] = p2.astype(np.float32)
    return out


def write_stl(path, tri_arrays):
    all_tris = np.concatenate([t for t in tri_arrays if len(t) > 0])
    with open(path, 'wb') as f:
        f.write(b'\x00' * 80)
        f.write(struct.pack('<I', len(all_tris)))
        f.write(all_tris.tobytes())
    return len(all_tris)
