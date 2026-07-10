#!/usr/bin/env python3
"""
市区町村ピースの STL ファイルを生成するスクリプト。
public/data/{pref}/boundary/{code}.json の境界データと国土地理院 DEM を使用し、
public/data/{pref}/stl/{code}.stl に出力する。

Usage:
  python3 scripts/gen_stl.py 13              # 東京都 全市区町村
  python3 scripts/gen_stl.py 13 13101        # 千代田区のみ
  python3 scripts/gen_stl.py 19 19201 19202  # 山梨県 甲府市・富士吉田市

投影中心・スケール・DEM ズームレベルはすべて境界データと config から自動計算。
"""
import math, os, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np

import puzzle_common as pc

TILE_SIZE = 256
DEM_TILE_URL = 'https://cyberjapandata.gsi.go.jp/xyz/dem/{z}/{x}/{y}.txt'
MIN_ZOOM, MAX_ZOOM = 9, 14
MAX_TILES = 300          # 1 市区町村あたりの DEM タイル数上限
BBOX_PAD = 0.01          # bbox パディング（度）

# ── 彫刻設定 ──────────────────────────────────────────────────────────────
ENGRAVE_DEPTH   = 1.5   # 彫り深さ (mm)
ENGRAVE_TEXT_MM = 6.0   # テキスト行高さ (mm)

# ── タイル座標変換 ─────────────────────────────────────────────────────────
def lon_to_tile_x(lon, z): return int((lon + 180) / 360 * (2**z))
def lat_to_tile_y(lat, z):
    lr = lat * math.pi / 180
    return int((1 - math.log(math.tan(lr) + 1 / math.cos(lr)) / math.pi) / 2 * (2**z))
def tile_to_nw(x, y, z):
    n = 2**z
    lon = x / n * 360 - 180
    lat = math.atan(math.sinh(math.pi * (1 - 2 * y / n))) * 180 / math.pi
    return lon, lat

# ── ズーム・間引きの自動選択 ───────────────────────────────────────────────
def pick_zoom_dec(bbox, layout, detail_mm):
    """目標解像度 detail_mm（出力上の mm）を満たす DEM ズームと間引き幅を選ぶ。"""
    ground_m = detail_mm / layout['xy_scale']  # 出力 1 セルに対応する地上距離 (m)
    z = MAX_ZOOM
    for cand in range(MIN_ZOOM, MAX_ZOOM + 1):
        mpp = 156543.03 * layout['cos_center'] / (2**cand)
        if mpp <= ground_m:
            z = cand
            break
    # タイル数が多すぎる場合はズームを下げる
    while z > MIN_ZOOM:
        nx = lon_to_tile_x(bbox['maxLon'], z) - lon_to_tile_x(bbox['minLon'], z) + 1
        ny = lat_to_tile_y(bbox['minLat'], z) - lat_to_tile_y(bbox['maxLat'], z) + 1
        if nx * ny <= MAX_TILES:
            break
        z -= 1
    mpp = 156543.03 * layout['cos_center'] / (2**z)
    # ceil: セルサイズが必ず目標解像度以上になるようにする（round だと
    # 目標より細かい側に丸まった県だけ STL が 4 倍になる）
    dec = max(1, math.ceil(ground_m / mpp - 1e-9))
    return z, dec, mpp

# ── タイル読み込み ─────────────────────────────────────────────────────────
def parse_dem_txt(text):
    data = np.full(TILE_SIZE * TILE_SIZE, np.nan, dtype=np.float32)
    for r, row in enumerate(text.strip().split('\n')[:TILE_SIZE]):
        for c, v in enumerate(row.split(',')[:TILE_SIZE]):
            v = v.strip()
            if v and v != 'e':
                try: data[r * TILE_SIZE + c] = float(v)
                except ValueError: pass
    return data

def load_tile(z, x, y, dem_dir):
    bin_path = os.path.join(dem_dir, str(z), str(x), f'{y}.bin')
    if os.path.exists(bin_path):
        raw = np.frombuffer(open(bin_path, 'rb').read(), dtype='<f4')
        return raw.copy()
    url = DEM_TILE_URL.format(z=z, x=x, y=y)
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = parse_dem_txt(r.read().decode())
        os.makedirs(os.path.dirname(bin_path), exist_ok=True)
        data.astype('<f4').tofile(bin_path)
        return data
    except (urllib.error.HTTPError, Exception):
        return np.full(TILE_SIZE * TILE_SIZE, np.nan, dtype=np.float32)

# ── DEM グリッド取得 ───────────────────────────────────────────────────────
def fetch_dem_grid(bbox, dem_dir, z):
    xm = lon_to_tile_x(bbox['minLon'], z)
    xM = lon_to_tile_x(bbox['maxLon'], z)
    ym = lat_to_tile_y(bbox['maxLat'], z)
    yM = lat_to_tile_y(bbox['minLat'], z)
    nX, nY = xM - xm + 1, yM - ym + 1
    cols, rows = nX * TILE_SIZE, nY * TILE_SIZE
    values = np.full((rows, cols), np.nan, dtype=np.float32)

    tasks = [(tx, ty) for ty in range(ym, yM+1) for tx in range(xm, xM+1)]
    total = len(tasks)
    done = [0]
    def _load(tx, ty):
        tile = load_tile(z, tx, ty, dem_dir).reshape(TILE_SIZE, TILE_SIZE)
        ox, oy = (tx - xm) * TILE_SIZE, (ty - ym) * TILE_SIZE
        return tile, ox, oy
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_load, tx, ty): (tx, ty) for tx, ty in tasks}
        for fut in as_completed(futs):
            tile, ox, oy = fut.result()
            values[oy:oy+TILE_SIZE, ox:ox+TILE_SIZE] = tile
            done[0] += 1
            print(f'\r  タイル {done[0]}/{total}', end='', flush=True)
    print()

    nw_lon, nw_lat = tile_to_nw(xm, ym, z)
    se_lon, se_lat = tile_to_nw(xM+1, yM+1, z)
    bbox_out = dict(minLon=nw_lon, maxLon=se_lon, minLat=se_lat, maxLat=nw_lat)
    return bbox_out, values

# ── 境界 BBox ──────────────────────────────────────────────────────────────
def compute_bbox(polygons):
    all_lons = [p[0] for rings in polygons for p in rings[0]]
    all_lats = [p[1] for rings in polygons for p in rings[0]]
    pad = BBOX_PAD
    return dict(
        minLon=min(all_lons) - pad, maxLon=max(all_lons) + pad,
        minLat=min(all_lats) - pad, maxLat=max(all_lats) + pad,
    )

# ── ポリゴン塗りつぶしクリッピング ────────────────────────────────────────
def clip_dem(bbox, values, polygons):
    from PIL import Image, ImageDraw
    rows, cols = values.shape
    lon_step = (bbox['maxLon'] - bbox['minLon']) / cols
    lat_step = (bbox['maxLat'] - bbox['minLat']) / rows
    mask_img = Image.new('L', (cols, rows), 0)
    draw = ImageDraw.Draw(mask_img)
    for poly in polygons:
        outer = poly[0]
        pixels = [
            ((p[0] - bbox['minLon']) / lon_step,
             (bbox['maxLat'] - p[1]) / lat_step)
            for p in outer
        ]
        if len(pixels) >= 3:
            draw.polygon(pixels, fill=255)
    mask = np.array(mask_img) > 0
    return np.where(mask, values, np.nan)

# ── 境界クリアランス ──────────────────────────────────────────────────────
def apply_clearance(clipped, px):
    if px <= 0:
        return clipped
    valid = (~np.isnan(clipped)).astype(np.uint8)
    eroded = valid.copy()
    for _ in range(px):
        eroded &= np.roll(eroded,  1, axis=0)
        eroded &= np.roll(eroded, -1, axis=0)
        eroded &= np.roll(eroded,  1, axis=1)
        eroded &= np.roll(eroded, -1, axis=1)
        eroded[0, :] = 0; eroded[-1, :] = 0
        eroded[:, 0] = 0; eroded[:, -1] = 0
    result = clipped.copy()
    result[eroded == 0] = np.nan
    return result

# ── テキスト彫刻 ──────────────────────────────────────────────────────────
def find_jp_font():
    candidates = [
        '/System/Library/Fonts/AquaKana.ttc',
        '/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc',
        '/System/Library/Fonts/Hiragino Sans GB.ttc',
        '/System/Library/Fonts/Supplemental/AppleGothic.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None

def make_text_mask(values, text_lines, font_path, px_per_mm, font_size_mm=ENGRAVE_TEXT_MM):
    """底面中央にテキストマスクを生成する（裏面から読めるよう左右ミラー）。"""
    from PIL import Image, ImageDraw, ImageFont
    rows, cols = values.shape
    valid = ~np.isnan(values)
    if not valid.any() or font_path is None:
        return np.zeros((rows, cols), dtype=bool), 0
    font_size = max(8, int(font_size_mm * px_per_mm))
    try:
        font = ImageFont.truetype(font_path, font_size)
    except Exception:
        print('  警告: フォント読み込み失敗。テキスト彫刻スキップ。')
        return np.zeros((rows, cols), dtype=bool), 0
    dummy = ImageDraw.Draw(Image.new('L', (1, 1)))
    line_boxes = [dummy.textbbox((0, 0), l, font=font) for l in text_lines]
    pad = font_size // 4
    img_w = max(b[2] - b[0] for b in line_boxes) + pad * 2
    img_h = sum(b[3] - b[1] for b in line_boxes) + pad * (len(text_lines) + 1)
    img = Image.new('L', (img_w, img_h), 0)
    draw = ImageDraw.Draw(img)
    y = pad
    for line, box in zip(text_lines, line_boxes):
        draw.text((pad, y), line, font=font, fill=255)
        y += (box[3] - box[1]) + pad
    img = img.transpose(Image.FLIP_LEFT_RIGHT)  # 裏面から読めるようミラー
    img_arr = np.array(img) > 128
    img_h2, img_w2 = img_arr.shape
    r_coords, c_coords = np.where(valid)
    row_c = int(np.median(r_coords))
    col_c = int(np.median(c_coords))
    r0 = row_c - img_h2 // 2
    c0 = col_c - img_w2 // 2
    mask = np.zeros((rows, cols), dtype=bool)
    r_s = max(0, r0); r_e = min(rows, r0 + img_h2)
    c_s = max(0, c0); c_e = min(cols, c0 + img_w2)
    placed = img_arr[r_s - r0:r_e - r0, c_s - c0:c_e - c0]
    mask[r_s:r_e, c_s:c_e] = placed
    pre_clip_count = int(placed.sum())
    mask &= valid
    return mask, pre_clip_count

def fit_text_mask(values, text_lines, font_path, px_per_mm,
                  max_mm=ENGRAVE_TEXT_MM, min_mm=3.0, steps=8):
    """有効エリアに完全に収まる最大フォントサイズを二分探索して返す。"""
    lo, hi = min_mm, max_mm
    best_mask = None
    best_mm = min_mm
    for _ in range(steps):
        mid = (lo + hi) / 2
        mask, pre = make_text_mask(values, text_lines, font_path, px_per_mm, mid)
        if pre > 0 and int(mask.sum()) == pre:
            best_mask, best_mm = mask, mid
            lo = mid
        else:
            hi = mid
    if best_mask is None:
        best_mask, _ = make_text_mask(values, text_lines, font_path, px_per_mm, min_mm)
        best_mm = min_mm
    return best_mask, best_mm

def pool_mask(mask, dec):
    rows, cols = mask.shape
    hpad = (-rows) % dec
    wpad = (-cols) % dec
    if hpad or wpad:
        mask = np.pad(mask, ((0, hpad), (0, wpad)))
    h2, w2 = mask.shape
    return mask.reshape(h2 // dec, dec, w2 // dec, dec).any(axis=(1, 3))

# ── ワールド座標グリッド ───────────────────────────────────────────────────
def world_grid(bbox, values, layout, z_scale):
    rows, cols = values.shape
    lon_step = (bbox['maxLon'] - bbox['minLon']) / cols
    lat_step = (bbox['maxLat'] - bbox['minLat']) / rows
    c_idx = np.arange(cols, dtype=np.float32)
    r_idx = np.arange(rows, dtype=np.float32)
    lons = bbox['minLon'] + (c_idx + 0.5) * lon_step
    lats = bbox['maxLat'] - (r_idx + 0.5) * lat_step
    lons2d, lats2d = np.meshgrid(lons, lats)
    s = layout['xy_scale']
    wx = ((lons2d - layout['center_lon']) * layout['cos_center'] * pc.METERS_PER_DEGREE * s).astype(np.float32)
    wy = ((lats2d - layout['center_lat']) * pc.METERS_PER_DEGREE * s).astype(np.float32)
    wz = np.where(np.isnan(values), np.nan, (values * z_scale * s).astype(np.float32))
    return wx, wy, wz

# ── 地形メッシュ ──────────────────────────────────────────────────────────
def build_terrain(bbox, values, dec, layout, z_scale, base_thick):
    rows, cols = values.shape
    wx, wy, wz = world_grid(bbox, values, layout, z_scale)
    sea_z = np.float32(0.0)
    wz_f = np.where(np.isnan(wz), sea_z, wz).astype(np.float32)

    valid_z = wz_f[~np.isnan(wz)]
    min_valid_z = float(valid_z.min()) if len(valid_z) else 0.0
    base_z = min(min_valid_z, 0.0) - base_thick

    R, C = np.meshgrid(np.arange(0, rows-dec, dec), np.arange(0, cols-dec, dec), indexing='ij')
    R2 = np.minimum(R + dec, rows-1)
    C2 = np.minimum(C + dec, cols-1)

    v00 = values[R, C]; v10 = values[R2, C]; v01 = values[R, C2]; v11 = values[R2, C2]
    m = ~(np.isnan(v00) & np.isnan(v10) & np.isnan(v01) & np.isnan(v11))
    R=R[m]; C=C[m]; R2=R2[m]; C2=C2[m]

    def xyz(r, c): return np.stack([wx[r,c], wy[r,c], wz_f[r,c]], axis=1)
    A=xyz(R,C); B=xyz(R2,C); C_=xyz(R,C2); D=xyz(R2,C2)

    t1 = pc.make_tris(A, C_, B)
    t2 = pc.make_tris(B, C_, D)
    return np.concatenate([t1, t2]), base_z

# ── 壁メッシュ ────────────────────────────────────────────────────────────
def _wall_quads(x1, y1, z1, x2, y2, z2, bz):
    nx = -(y2 - y1); ny = x2 - x1
    ln = np.sqrt(nx**2 + ny**2); ln = np.where(ln > 0, ln, 1.0)
    nx /= ln; ny /= ln
    nz = np.zeros_like(nx)
    bz_arr = np.full(len(x1), bz, dtype=np.float32)
    p1t = np.stack([x1, y1, z1], axis=1).astype(np.float32)
    p2t = np.stack([x2, y2, z2], axis=1).astype(np.float32)
    p1b = np.stack([x1, y1, bz_arr], axis=1).astype(np.float32)
    p2b = np.stack([x2, y2, bz_arr], axis=1).astype(np.float32)
    nm  = np.stack([nx, ny, nz], axis=1).astype(np.float32)
    N = len(x1)
    out = np.zeros(N * 2, dtype=pc.STL_TRI)
    out['n'][:N] = nm; out['v0'][:N] = p1t; out['v1'][:N] = p2t; out['v2'][:N] = p1b
    out['n'][N:] = nm; out['v0'][N:] = p2t; out['v1'][N:] = p2b; out['v2'][N:] = p1b
    return out

def build_walls(bbox, values, base_z, dec, layout, z_scale):
    rows, cols = values.shape
    wx, wy, wz = world_grid(bbox, values, layout, z_scale)
    sea_z = np.float32(0.0)
    wz_f = np.where(np.isnan(wz), sea_z, wz).astype(np.float32)
    bz = np.float32(base_z)

    R, C = np.meshgrid(np.arange(0, rows, dec), np.arange(0, cols, dec), indexing='ij')
    R2 = np.minimum(R + dec, rows-1)
    C2 = np.minimum(C + dec, cols-1)
    valid = ~np.isnan(values[R, C])

    def nbr_invalid(dr, dc):
        nr = R + dr; nc = C + dc
        oob = (nr < 0) | (nr >= rows) | (nc < 0) | (nc >= cols)
        nr_s = np.clip(nr, 0, rows-1); nc_s = np.clip(nc, 0, cols-1)
        return valid & (oob | np.isnan(values[nr_s, nc_s]))

    parts = []
    m = nbr_invalid(-dec, 0)
    if m.any():
        r,c,c2 = R[m],C[m],C2[m]
        parts.append(_wall_quads(wx[r,c2],wy[r,c2],wz_f[r,c2], wx[r,c],wy[r,c],wz_f[r,c], bz))
    m = nbr_invalid(dec, 0)
    if m.any():
        r2,c,c2 = R2[m],C[m],C2[m]
        parts.append(_wall_quads(wx[r2,c],wy[r2,c],wz_f[r2,c], wx[r2,c2],wy[r2,c2],wz_f[r2,c2], bz))
    m = nbr_invalid(0, -dec)
    if m.any():
        r,r2,c = R[m],R2[m],C[m]
        parts.append(_wall_quads(wx[r,c],wy[r,c],wz_f[r,c], wx[r2,c],wy[r2,c],wz_f[r2,c], bz))
    m = nbr_invalid(0, dec)
    if m.any():
        r,r2,c2 = R[m],R2[m],C2[m]
        parts.append(_wall_quads(wx[r2,c2],wy[r2,c2],wz_f[r2,c2], wx[r,c2],wy[r,c2],wz_f[r,c2], bz))
    return np.concatenate(parts) if parts else np.zeros(0, dtype=pc.STL_TRI)

# ── 底面メッシュ ──────────────────────────────────────────────────────────
def build_bottom(bbox, values, base_z, dec, layout, z_scale, text_mask=None):
    """底面は平坦なので、行ごとに同じ高さが続く区間を 1 枚のクワッドに統合する。

    テキスト彫刻部分（bz_txt）と背景（bz_bg）は高さが異なるため別の区間になる。
    """
    rows, cols = values.shape
    wx, wy, _ = world_grid(bbox, values, layout, z_scale)
    bz_bg  = np.float32(base_z)
    bz_txt = np.float32(base_z + ENGRAVE_DEPTH)

    r_idx = np.arange(0, rows - dec, dec)
    c_idx = np.arange(0, cols - dec, dec)
    R, C = np.meshgrid(r_idx, c_idx, indexing='ij')
    R2 = np.minimum(R + dec, rows - 1)
    C2 = np.minimum(C + dec, cols - 1)

    v00 = values[R, C]; v10 = values[R2, C]; v01 = values[R, C2]; v11 = values[R2, C2]
    active = ~(np.isnan(v00) & np.isnan(v10) & np.isnan(v01) & np.isnan(v11))
    if text_mask is not None:
        is_txt = text_mask[R // dec, C // dec]
    else:
        is_txt = np.zeros_like(active)

    # 区間 ID: 非アクティブ=0 / 背景=1 / テキスト=2。行内の値変化で区間を切る。
    state = np.where(active, np.where(is_txt, 2, 1), 0).astype(np.int8)

    quads = []  # (x0, x1, y0, y1, z)
    for ri in range(state.shape[0]):
        row = state[ri]
        change = np.where(np.diff(row) != 0)[0] + 1
        bounds = np.concatenate([[0], change, [len(row)]])
        r = r_idx[ri]
        r2 = min(r + dec, rows - 1)
        y0 = wy[r2, 0]; y1 = wy[r, 0]  # wy は北が大きい（行番号が増えると減る）
        for b0, b1 in zip(bounds[:-1], bounds[1:]):
            s = row[b0]
            if s == 0:
                continue
            c = c_idx[b0]
            c2 = min(c_idx[b1 - 1] + dec, cols - 1)
            z = bz_txt if s == 2 else bz_bg
            quads.append((wx[0, c], wx[0, c2], y0, y1, z))

    if not quads:
        return np.zeros(0, dtype=pc.STL_TRI)
    q = np.array(quads, dtype=np.float32)
    x0, x1, y0, y1, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3], q[:, 4]
    A  = np.stack([x0, y1, z], axis=1)  # 北西
    B  = np.stack([x0, y0, z], axis=1)  # 南西
    C_ = np.stack([x1, y1, z], axis=1)  # 北東
    D  = np.stack([x1, y0, z], axis=1)  # 南東
    t1 = pc.make_tris(A, B, C_)
    t2 = pc.make_tris(B, D, C_)
    tris = np.concatenate([t1, t2])
    tris['n'] = (0.0, 0.0, -1.0)
    return tris

def build_text_walls(bbox, values, base_z, dec, layout, z_scale, text_mask):
    if text_mask is None or not text_mask.any():
        return np.zeros(0, dtype=pc.STL_TRI)
    rows, cols = values.shape
    wx, wy, _ = world_grid(bbox, values, layout, z_scale)
    bz_bg  = np.float32(base_z)
    bz_txt = np.float32(base_z + ENGRAVE_DEPTH)

    R, C = np.meshgrid(np.arange(0, rows, dec), np.arange(0, cols, dec), indexing='ij')
    R2 = np.minimum(R + dec, rows-1)
    C2 = np.minimum(C + dec, cols-1)
    valid = ~(np.isnan(values[R, C]) & np.isnan(values[R2, C]) &
              np.isnan(values[R, C2]) & np.isnan(values[R2, C2]))
    tm_rows, tm_cols = text_mask.shape
    is_text = text_mask[R // dec, C // dec]

    def nbr_non_text(dr, dc):
        nr = R + dr; nc = C + dc
        oob = (nr < 0) | (nr >= rows) | (nc < 0) | (nc >= cols)
        nr_s = np.clip(nr, 0, rows-1); nc_s = np.clip(nc, 0, cols-1)
        nr_s2 = np.minimum(nr_s + dec, rows-1); nc_s2 = np.minimum(nc_s + dec, cols-1)
        nr_p = np.clip(nr_s // dec, 0, tm_rows - 1)
        nc_p = np.clip(nc_s // dec, 0, tm_cols - 1)
        nbr_valid = ~(np.isnan(values[nr_s, nc_s]) & np.isnan(values[nr_s2, nc_s]) &
                      np.isnan(values[nr_s, nc_s2]) & np.isnan(values[nr_s2, nc_s2]))
        nbr_is_text = ~oob & text_mask[nr_p, nc_p] & nbr_valid
        return valid & is_text & ~nbr_is_text

    bz_fn = lambda n: np.full(n, bz_txt, dtype=np.float32)
    parts = []
    m = nbr_non_text(-dec, 0)
    if m.any():
        r,c,c2 = R[m],C[m],C2[m]; ba = bz_fn(m.sum())
        parts.append(_wall_quads(wx[r,c],wy[r,c],ba, wx[r,c2],wy[r,c2],ba, bz_bg))
    m = nbr_non_text(dec, 0)
    if m.any():
        r2,c,c2 = R2[m],C[m],C2[m]; ba = bz_fn(m.sum())
        parts.append(_wall_quads(wx[r2,c2],wy[r2,c2],ba, wx[r2,c],wy[r2,c],ba, bz_bg))
    m = nbr_non_text(0, -dec)
    if m.any():
        r,r2,c = R[m],R2[m],C[m]; ba = bz_fn(m.sum())
        parts.append(_wall_quads(wx[r2,c],wy[r2,c],ba, wx[r,c],wy[r,c],ba, bz_bg))
    m = nbr_non_text(0, dec)
    if m.any():
        r,r2,c2 = R[m],R2[m],C2[m]; ba = bz_fn(m.sum())
        parts.append(_wall_quads(wx[r,c2],wy[r,c2],ba, wx[r2,c2],wy[r2,c2],ba, bz_bg))
    return np.concatenate(parts) if parts else np.zeros(0, dtype=pc.STL_TRI)

# ── メイン ────────────────────────────────────────────────────────────────
def gen_one(pref, code, name, polygons, layout, cfg, dem_dir, out_dir):
    print(f'\n=== {code} {name} ===')
    if not polygons:
        print('  ポリゴンなし。スキップ。')
        return

    bbox = compute_bbox(polygons)
    zoom, dec, mpp = pick_zoom_dec(bbox, layout, cfg['detailMm'])
    cell_mm = mpp * layout['xy_scale']
    clearance_px = int(np.clip(round(cfg['pieceClearanceMm'] / cell_mm), 1, 10))
    print(f'  zoom={zoom} dec={dec} (セル {cell_mm*dec:.3f} mm) clearance={clearance_px}px')

    print('  DEM 読み込み中...')
    grid_bbox, values = fetch_dem_grid(bbox, dem_dir, zoom)
    print(f'  グリッド: {values.shape[0]}×{values.shape[1]}')

    print('  クリッピング中...')
    clipped  = clip_dem(grid_bbox, values, polygons)
    clipped  = apply_clearance(clipped, clearance_px)
    valid_n  = int(np.sum(~np.isnan(clipped)))
    print(f'  有効セル: {valid_n:,}')
    if valid_n == 0:
        print('  警告: 有効セルなし。スキップ。')
        return

    print('  テキストマスク生成...')
    grid_pixel_lon = (grid_bbox['maxLon'] - grid_bbox['minLon']) / clipped.shape[1]
    grid_pixel_mm  = grid_pixel_lon * layout['cos_center'] * pc.METERS_PER_DEGREE * layout['xy_scale']
    px_per_mm = 1.0 / grid_pixel_mm
    jp_font   = find_jp_font()

    # 裏面に市区町村名を彫刻。1行・2行どちらが大きく収まるか試す。
    mask_1line, mm_1line = fit_text_mask(clipped, [name], jp_font, px_per_mm)
    if len(name) >= 4:
        mid = len(name) // 2
        mask_2line, mm_2line = fit_text_mask(clipped, [name[:mid], name[mid:]], jp_font, px_per_mm)
    else:
        mask_2line, mm_2line = mask_1line, mm_1line

    if mm_1line >= mm_2line:
        text_mask, used_mm, layout_kind = mask_1line, mm_1line, '1行'
    else:
        text_mask, used_mm, layout_kind = mask_2line, mm_2line, '2行'
    print(f'  テキスト: {layout_kind} {used_mm:.1f} mm  ピクセル: {text_mask.sum():,}')
    text_mask_pooled = pool_mask(text_mask, dec)

    z_scale = cfg['zScale']
    base_thick = cfg['baseThickMm']

    print('  地形メッシュ生成...')
    terrain_tris, base_z = build_terrain(grid_bbox, clipped, dec, layout, z_scale, base_thick)
    print(f'  地形 tri: {len(terrain_tris):,}')

    print('  壁メッシュ生成...')
    wall_tris = build_walls(grid_bbox, clipped, base_z, dec, layout, z_scale)
    print(f'  壁 tri: {len(wall_tris):,}')

    print('  底面メッシュ生成...')
    bot_tris = build_bottom(grid_bbox, clipped, base_z, dec, layout, z_scale, text_mask_pooled)
    print(f'  底面 tri: {len(bot_tris):,}')

    print('  テキスト壁生成...')
    txt_wall_tris = build_text_walls(grid_bbox, clipped, base_z, dec, layout, z_scale, text_mask_pooled)
    print(f'  テキスト壁 tri: {len(txt_wall_tris):,}')

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f'{code}.stl')
    total = pc.write_stl(out_path, [terrain_tris, wall_tris, bot_tris, txt_wall_tris])
    mb = os.path.getsize(out_path) / (1024**2)
    print(f'  完了: {out_path}  ({total:,} tri, {mb:.1f} MB)')

def main():
    args = sys.argv[1:]
    if not args:
        print('Usage: python3 scripts/gen_stl.py <都道府県コード> [市区町村コード...]')
        sys.exit(1)
    pref = pc.normalize_pref(args[0])
    only_codes = args[1:]

    cfg = pc.load_config(pref)
    manifest = pc.load_manifest(pref)
    names = {m['code']: m['name'] for m in manifest['municipalities']}

    print('レイアウト計算中...')
    polys_by_code = pc.load_all_polygons(pref, manifest, cfg)
    layout = pc.compute_layout(polys_by_code, cfg)
    print(f'{manifest["prefName"]}: {layout["width_mm"]:.0f} × {layout["height_mm"]:.0f} mm  '
          f'縮尺 1/{1000/layout["xy_scale"]:,.0f}')

    codes = only_codes if only_codes else list(names.keys())
    dem_dir = pc.dem_cache_dir()
    out_dir = os.path.join(pc.data_dir(pref), 'stl')
    for code in codes:
        if code not in names:
            print(f'警告: {code} は manifest にありません。スキップ。')
            continue
        gen_one(pref, code, names[code], polys_by_code[code], layout, cfg, dem_dir, out_dir)
    print('\n全完了。')

if __name__ == '__main__':
    main()
