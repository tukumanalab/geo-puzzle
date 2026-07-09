#!/usr/bin/env python3
"""
パズル枠（フレーム）STL 生成スクリプト。

断面構造:
  z=4mm ──────┐      ┌──── 枠上面
              │      │
  z=2.5mm     │  ┌───┘──── 境界リッジ上面
  z=2mm ──────┘  ╔══╝──── ピース受け面
                 ║
  z=0mm ─────────╚──────── 底面

パズル全体の幅と config の maxSectionWidthMm から必要なセクション数を自動計算し、
セクション間はタブ（雄）/スロット（雌）で嵌め合わせる。

Usage:
  python3 scripts/gen_frame.py 13            # 全セクション
  python3 scripts/gen_frame.py 13 frame_2    # セクション 2 のみ
"""

import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw

import puzzle_common as pc

# ── フレーム仕様 ────────────────────────────────────────────────────────────
FRAME_THICK  = 4.0   # 枠全体の高さ (mm)
BASE_HEIGHT  = 2.0   # ピース受け底面の高さ (mm); ポケット深さ = FRAME_THICK - BASE_HEIGHT
RIDGE_HEIGHT = 0.5   # 市区町村境界線の盛り上がり高さ (mm)
MARGIN       = 3.0   # 外周マージン (mm)
PX_SIZE      = 0.5   # ラスタ解像度 (mm/px)

# ── タブ接続仕様 ────────────────────────────────────────────────────────────
TAB_D_MM   = 5.0     # タブの奥行き (mm, x 方向)
TAB_H_MM   = 15.0    # タブの高さ (mm, y 方向)
GAP_H_MM   = 10.0    # タブ間の隙間 (mm)
TAB_CLR_MM = 0.3     # スロットのクリアランス (mm, 上下各辺)


# ── フレームマスク計算 ─────────────────────────────────────────────────────
def compute_municipality_mask(polys_by_code, layout, clearance_mm,
                               g_x_min, g_y_min, g_h, col_start, col_end):
    """
    市区町村ポリゴンのラスタマスクを返す。
    セクション外の市区町村も含めて全てラスタライズするため、
    セクション境界をまたぐ輪郭も正しくくり抜かれる。

    Returns:
        pocket_mask : True = ピースポケット (クリアランス拡張済み)
        ridge_mask  : True = 市区町村境界線 (pocket_mask のサブセット)
    """
    section_w = col_end - col_start
    h = g_h
    label_map = np.zeros((h, section_w), dtype=np.int32)
    hole_mask = np.zeros((h, section_w), dtype=bool)

    for idx, (code, polys) in enumerate(polys_by_code.items(), 1):
        img = Image.new('L', (section_w, h), 0)
        draw = ImageDraw.Draw(img)
        for rings in polys:
            outer = rings[0]
            pts = []
            for lon, lat in outer:
                xm, ym = pc.lonlat_to_mm(lon, lat, layout)
                px_c = (xm - g_x_min) / PX_SIZE - col_start
                px_r = h - 1 - (ym - g_y_min) / PX_SIZE
                pts.append((px_c, px_r))
            if len(pts) >= 3:
                draw.polygon(pts, fill=255)
        msk = np.array(img) > 128
        label_map[msk] = idx
        hole_mask |= msk

    # 境界検出: 異なる自治体に隣接するピクセル
    ridge_mask = np.zeros((h, section_w), dtype=bool)
    for dr, dc in [(-1, 0), (+1, 0), (0, -1), (0, +1)]:
        shifted = np.roll(np.roll(label_map, -dr, axis=0), -dc, axis=1)
        ridge_mask |= (label_map > 0) & (shifted > 0) & (label_map != shifted)

    # クリアランス拡張（ポケットのみ）
    clr_px = max(1, round(clearance_mm / PX_SIZE))
    pocket_mask = pc.dilate_square(hole_mask, clr_px)

    # リッジは未拡張の自治体領域内のみ
    ridge_mask = ridge_mask & hole_mask

    return pocket_mask, ridge_mask


# ── タブパターン生成 ────────────────────────────────────────────────────────
def make_tab_pattern(h_px, valid_rows):
    tab_h = round(TAB_H_MM / PX_SIZE)
    gap_h = round(GAP_H_MM  / PX_SIZE)
    pattern = np.zeros(h_px, dtype=bool)
    r = 0
    while r < h_px:
        pattern[r:r + tab_h] = True
        r += tab_h + gap_h
    return pattern & valid_rows


# ── STL メッシュ生成 ──────────────────────────────────────────────────────
def masks_to_stl(frame_mask, pocket_mask, ridge_mask, x_min, g_y_min, g_h, path):
    """
    frame_mask  : True = 枠素材 (z=0 〜 FRAME_THICK の柱)
    pocket_mask : True = ピースポケット底面 (z=0 〜 BASE_HEIGHT の台 + 上部開口)
    ridge_mask  : True = 境界リッジ (z=0 〜 BASE_HEIGHT+RIDGE_HEIGHT の台 + 上部開口)
                  ridge_mask は pocket_mask のサブセット
    それ以外    : 貫通穴 (タブスロット等)
    """
    rows, cols = frame_mask.shape
    h = g_h
    tris = []
    zT = np.float32(FRAME_THICK)
    zB = np.float32(BASE_HEIGHT)
    zR = np.float32(BASE_HEIGHT + RIDGE_HEIGHT)
    z0 = np.float32(0.0)

    normal_pocket = pocket_mask & ~ridge_mask  # floor at BASE_HEIGHT

    # ── bottom face (z=0) : frame + pocket ─────────────────────────────
    bot_mask = frame_mask | pocket_mask
    R, C = np.where(bot_mask)
    n = len(R)
    x0 = (x_min + C * PX_SIZE).astype(np.float32)
    x1 = x0 + np.float32(PX_SIZE)
    y0 = (g_y_min + (h - R - 1) * PX_SIZE).astype(np.float32)
    y1 = y0 + np.float32(PX_SIZE)
    z_b = np.full(n, z0, np.float32)
    A2 = np.stack([x0, y0, z_b], axis=1); B2 = np.stack([x1, y0, z_b], axis=1)
    C2 = np.stack([x0, y1, z_b], axis=1); D2 = np.stack([x1, y1, z_b], axis=1)
    t = pc.make_tris(A2, C2, B2); t['n'] = (0, 0, -1); tris.append(t)
    t = pc.make_tris(B2, C2, D2); t['n'] = (0, 0, -1); tris.append(t)

    # ── top face of frame (z=FRAME_THICK) ──────────────────────────────
    R, C = np.where(frame_mask)
    n = len(R)
    x0 = (x_min + C * PX_SIZE).astype(np.float32)
    x1 = x0 + np.float32(PX_SIZE)
    y0 = (g_y_min + (h - R - 1) * PX_SIZE).astype(np.float32)
    y1 = y0 + np.float32(PX_SIZE)
    z_t = np.full(n, zT, np.float32)
    A = np.stack([x0, y0, z_t], axis=1); B = np.stack([x1, y0, z_t], axis=1)
    C_ = np.stack([x0, y1, z_t], axis=1); D = np.stack([x1, y1, z_t], axis=1)
    t = pc.make_tris(A, B, C_); t['n'] = (0, 0, 1); tris.append(t)
    t = pc.make_tris(B, D, C_); t['n'] = (0, 0, 1); tris.append(t)

    # ── top face of normal pocket (z=BASE_HEIGHT) ──────────────────────
    R, C = np.where(normal_pocket)
    n = len(R)
    x0 = (x_min + C * PX_SIZE).astype(np.float32)
    x1 = x0 + np.float32(PX_SIZE)
    y0 = (g_y_min + (h - R - 1) * PX_SIZE).astype(np.float32)
    y1 = y0 + np.float32(PX_SIZE)
    z_p = np.full(n, zB, np.float32)
    A = np.stack([x0, y0, z_p], axis=1); B = np.stack([x1, y0, z_p], axis=1)
    C_ = np.stack([x0, y1, z_p], axis=1); D = np.stack([x1, y1, z_p], axis=1)
    t = pc.make_tris(A, B, C_); t['n'] = (0, 0, 1); tris.append(t)
    t = pc.make_tris(B, D, C_); t['n'] = (0, 0, 1); tris.append(t)

    # ── top face of ridge (z=BASE_HEIGHT + RIDGE_HEIGHT) ───────────────
    R, C = np.where(ridge_mask)
    n = len(R)
    if n > 0:
        x0 = (x_min + C * PX_SIZE).astype(np.float32)
        x1 = x0 + np.float32(PX_SIZE)
        y0 = (g_y_min + (h - R - 1) * PX_SIZE).astype(np.float32)
        y1 = y0 + np.float32(PX_SIZE)
        z_r = np.full(n, zR, np.float32)
        A = np.stack([x0, y0, z_r], axis=1); B = np.stack([x1, y0, z_r], axis=1)
        C_ = np.stack([x0, y1, z_r], axis=1); D = np.stack([x1, y1, z_r], axis=1)
        t = pc.make_tris(A, B, C_); t['n'] = (0, 0, 1); tris.append(t)
        t = pc.make_tris(B, D, C_); t['n'] = (0, 0, 1); tris.append(t)

    # ── walls ───────────────────────────────────────────────────────────
    def walls_for_frame(dr, dc):
        """
        frame ピクセルの各辺を走査し、隣接状態に応じて壁を生成。
          隣 = frame             → 壁なし
          隣 = normal_pocket     → z=BASE_HEIGHT 〜 FRAME_THICK
          隣 = ridge             → z=BASE_HEIGHT+RIDGE_HEIGHT 〜 FRAME_THICK
          隣 = slot/outside      → z=0 〜 FRAME_THICK
        """
        R_f, C_f = np.where(frame_mask)
        nr = R_f + dr; nc = C_f + dc
        oob = (nr < 0) | (nr >= rows) | (nc < 0) | (nc >= cols)
        nr_s = np.clip(nr, 0, rows-1); nc_s = np.clip(nc, 0, cols-1)
        nbr_frame         = ~oob & frame_mask[nr_s, nc_s]
        nbr_normal_pocket = ~oob & normal_pocket[nr_s, nc_s]
        nbr_ridge         = ~oob & ridge_mask[nr_s, nc_s]
        nbr_slot_or_out   = ~nbr_frame & ~nbr_normal_pocket & ~nbr_ridge

        part_tris = []
        for m, zt_v, zb_v in [
            (nbr_normal_pocket, zT, zB),
            (nbr_ridge,         zT, zR),
            (nbr_slot_or_out,   zT, z0),
        ]:
            if m.any():
                r = R_f[m]; c = C_f[m]; nw = m.sum()
                xi0 = (x_min + c * PX_SIZE).astype(np.float32)
                xi1 = xi0 + np.float32(PX_SIZE)
                yi0 = (g_y_min + (h-r-1) * PX_SIZE).astype(np.float32)
                yi1 = yi0 + np.float32(PX_SIZE)
                zt = np.full(nw, zt_v, np.float32); zb = np.full(nw, zb_v, np.float32)
                part_tris.append(_quad(dr, dc, xi0, xi1, yi0, yi1, zt, zb))
        return part_tris

    def walls_for_ridge(dr, dc):
        """ridge ピクセルの隣接 normal_pocket 側にステップ壁を生成。"""
        R_r, C_r = np.where(ridge_mask)
        if len(R_r) == 0:
            return []
        nr = R_r + dr; nc = C_r + dc
        oob = (nr < 0) | (nr >= rows) | (nc < 0) | (nc >= cols)
        nr_s = np.clip(nr, 0, rows-1); nc_s = np.clip(nc, 0, cols-1)
        m = ~oob & normal_pocket[nr_s, nc_s]
        if not m.any():
            return []
        r = R_r[m]; c = C_r[m]; nw = m.sum()
        xi0 = (x_min + c * PX_SIZE).astype(np.float32)
        xi1 = xi0 + np.float32(PX_SIZE)
        yi0 = (g_y_min + (h-r-1) * PX_SIZE).astype(np.float32)
        yi1 = yi0 + np.float32(PX_SIZE)
        zt = np.full(nw, zR, np.float32)
        zb = np.full(nw, zB, np.float32)
        return [_quad(dr, dc, xi0, xi1, yi0, yi1, zt, zb)]

    def walls_for_pocket_base(dr, dc):
        """
        pocket/ridge ピクセルが slot/outside に面する場合の側壁を生成。
        通常は frame に囲まれるため不要だが、tab slot 隣接時や section 境界で必要。
        """
        part_tris = []
        for mask, top_z in [(normal_pocket, zB), (ridge_mask, zR)]:
            R_p, C_p = np.where(mask)
            if len(R_p) == 0:
                continue
            nr = R_p + dr; nc = C_p + dc
            oob = (nr < 0) | (nr >= rows) | (nc < 0) | (nc >= cols)
            nr_s = np.clip(nr, 0, rows-1); nc_s = np.clip(nc, 0, cols-1)
            nbr_frame  = ~oob & frame_mask[nr_s, nc_s]
            nbr_pocket = ~oob & pocket_mask[nr_s, nc_s]
            m = ~nbr_frame & ~nbr_pocket
            if not m.any():
                continue
            r = R_p[m]; c = C_p[m]; nw = m.sum()
            xi0 = (x_min + c * PX_SIZE).astype(np.float32)
            xi1 = xi0 + np.float32(PX_SIZE)
            yi0 = (g_y_min + (h-r-1) * PX_SIZE).astype(np.float32)
            yi1 = yi0 + np.float32(PX_SIZE)
            zt_arr = np.full(nw, top_z, np.float32)
            zb_arr = np.full(nw, z0, np.float32)
            part_tris.append(_quad(dr, dc, xi0, xi1, yi0, yi1, zt_arr, zb_arr))
        return part_tris

    for dr, dc in [(-1, 0), (+1, 0), (0, -1), (0, +1)]:
        tris.extend(walls_for_frame(dr, dc))
        tris.extend(walls_for_ridge(dr, dc))
        tris.extend(walls_for_pocket_base(dr, dc))

    total = pc.write_stl(path, tris)
    mb = os.path.getsize(path) / (1024**2)
    return total, mb


def _quad(dr, dc, xi0, xi1, yi0, yi1, zt, zb):
    """指定方向の壁クワッドを生成（法線はくり抜き/外部方向）。"""
    if dr == -1:
        pa_t = np.stack([xi0, yi1, zt], axis=1); pb_t = np.stack([xi1, yi1, zt], axis=1)
        pa_b = np.stack([xi0, yi1, zb], axis=1); pb_b = np.stack([xi1, yi1, zb], axis=1)
    elif dr == +1:
        pa_t = np.stack([xi1, yi0, zt], axis=1); pb_t = np.stack([xi0, yi0, zt], axis=1)
        pa_b = np.stack([xi1, yi0, zb], axis=1); pb_b = np.stack([xi0, yi0, zb], axis=1)
    elif dc == -1:
        pa_t = np.stack([xi0, yi0, zt], axis=1); pb_t = np.stack([xi0, yi1, zt], axis=1)
        pa_b = np.stack([xi0, yi0, zb], axis=1); pb_b = np.stack([xi0, yi1, zb], axis=1)
    else:
        pa_t = np.stack([xi1, yi1, zt], axis=1); pb_t = np.stack([xi1, yi0, zt], axis=1)
        pa_b = np.stack([xi1, yi1, zb], axis=1); pb_b = np.stack([xi1, yi0, zb], axis=1)
    t1 = pc.make_tris(pa_t, pb_t, pa_b)
    t2 = pc.make_tris(pb_t, pb_b, pa_b)
    return np.concatenate([t1, t2])


def main():
    args = sys.argv[1:]
    if not args:
        print('Usage: python3 scripts/gen_frame.py <都道府県コード> [frame_N...]')
        sys.exit(1)
    pref = pc.normalize_pref(args[0])
    only_keys = args[1:]

    cfg = pc.load_config(pref)
    manifest = pc.load_manifest(pref)

    print('レイアウト計算中...')
    polys_by_code = pc.load_all_polygons(pref, manifest, cfg)
    layout = pc.compute_layout(polys_by_code, cfg)

    out_dir = os.path.join(pc.data_dir(pref), 'stl')
    os.makedirs(out_dir, exist_ok=True)

    # ── グローバルグリッド ────────────────────────────────────────────
    all_xs, all_ys = [], []
    for polys in polys_by_code.values():
        for rings in polys:
            for lon, lat in rings[0]:
                x, y = pc.lonlat_to_mm(lon, lat, layout)
                all_xs.append(x); all_ys.append(y)

    g_x_min = min(all_xs) - MARGIN; g_x_max = max(all_xs) + MARGIN
    g_y_min = min(all_ys) - MARGIN; g_y_max = max(all_ys) + MARGIN
    g_w = int(math.ceil((g_x_max - g_x_min) / PX_SIZE))
    g_h = int(math.ceil((g_y_max - g_y_min) / PX_SIZE))
    total_w_mm = g_w * PX_SIZE
    total_h_mm = g_h * PX_SIZE
    print(f'グローバルグリッド: {g_w} × {g_h} px = {total_w_mm:.0f} × {total_h_mm:.0f} mm')

    # ── セクション自動分割 ────────────────────────────────────────────
    n_sections = max(1, math.ceil(total_w_mm / cfg['maxSectionWidthMm']))
    section_cols = {}
    keys = []
    for i in range(n_sections):
        key = f'frame_{i+1}'
        col_s = round(g_w * i / n_sections)
        col_e = round(g_w * (i + 1) / n_sections)
        section_cols[key] = (col_s, col_e)
        keys.append(key)
    print(f'セクション数: {n_sections}（最大幅 {cfg["maxSectionWidthMm"]:.0f} mm）')

    targets = only_keys if only_keys else keys
    for key in targets:
        if key not in section_cols:
            print(f'不明なセクション: {key}  (有効: {keys})')
            sys.exit(1)

    tab_d_px = round(TAB_D_MM  / PX_SIZE)
    clr_px   = max(1, round(TAB_CLR_MM / PX_SIZE))

    # タブ/スロットは隣接セクションのマスクにも影響するため常に全セクション計算
    print('\nフェーズ1: 市区町村マスク計算...')
    muni_masks  = {}
    ridge_masks = {}
    for key in keys:
        col_s, col_e = section_cols[key]
        print(f'  {key}: {(col_e-col_s)*PX_SIZE:.0f} mm 幅')
        pm, rm = compute_municipality_mask(
            polys_by_code, layout, cfg['frameClearanceMm'],
            g_x_min, g_y_min, g_h, col_s, col_e)
        muni_masks[key]  = pm
        ridge_masks[key] = rm

    print('\nフェーズ2: タブ/スロット追加...')
    frame_masks  = {k: ~v for k, v in muni_masks.items()}
    pocket_masks = {k: v.copy() for k, v in muni_masks.items()}

    def add_tab_slot(key_l, key_r):
        fm_l  = frame_masks[key_l]
        fm_r  = frame_masks[key_r]
        pm_r  = pocket_masks[key_r]
        rm_r  = ridge_masks[key_r]
        h = fm_l.shape[0]

        valid_l = fm_l[:, -1]
        valid_r = fm_r[:, 0]
        valid_both = valid_l & valid_r
        tab_rows = make_tab_pattern(h, valid_both)
        print(f'  {key_l}→{key_r}: タブ行数={tab_rows.sum()} ({tab_rows.sum()*PX_SIZE:.0f}mm)')

        # タブ: frame_l の右に tab_d_px 列追加
        tab_cols_fm = np.zeros((h, tab_d_px), dtype=bool)
        tab_cols_fm[tab_rows, :] = True
        frame_masks[key_l]  = np.hstack([fm_l, tab_cols_fm])
        pocket_masks[key_l] = np.hstack([pocket_masks[key_l],
                                          np.zeros((h, tab_d_px), dtype=bool)])
        ridge_masks[key_l]  = np.hstack([ridge_masks[key_l],
                                          np.zeros((h, tab_d_px), dtype=bool)])

        # スロット: frame_r の左端をくり抜く（貫通穴 = pocket も ridge も False）
        slot_rows_exp = pc.dilate_rows(tab_rows, clr_px)
        slot_depth = tab_d_px + clr_px
        for d in range(slot_depth):
            if d < fm_r.shape[1]:
                fm_r[slot_rows_exp, d]  = False
                pm_r[slot_rows_exp, d]  = False
                rm_r[slot_rows_exp, d]  = False
        frame_masks[key_r]  = fm_r
        pocket_masks[key_r] = pm_r
        ridge_masks[key_r]  = rm_r

    for i in range(n_sections - 1):
        add_tab_slot(keys[i], keys[i+1])

    print('\nフェーズ3: STL 生成...')
    frames_info = []
    for key in keys:
        col_s, _ = section_cols[key]
        fm = frame_masks[key]
        pm = pocket_masks[key]
        rm = ridge_masks[key]
        w_mm = fm.shape[1] * PX_SIZE
        if key in targets:
            x_min_sec = g_x_min + col_s * PX_SIZE
            out_path = os.path.join(out_dir, f'{key}.stl')
            total, mb = masks_to_stl(fm, pm, rm, x_min_sec, g_y_min, g_h, out_path)
            print(f'  {key}: {w_mm:.0f} × {total_h_mm:.0f} mm  →  {total:,} tri, {mb:.1f} MB')
        idx = keys.index(key) + 1
        frames_info.append(dict(
            file=f'{key}.stl',
            label=f'フレーム {idx}/{n_sections}' + ('' if n_sections == 1 else ('（西端）' if idx == 1 else '（東端）' if idx == n_sections else '')),
            widthMm=round(w_mm, 1),
            heightMm=round(total_h_mm, 1),
        ))

    frames_path = os.path.join(pc.data_dir(pref), 'frames.json')
    with open(frames_path, 'w') as f:
        json.dump(frames_info, f, ensure_ascii=False, indent=2)
    print(f'\nframes.json 更新: {frames_path}')
    print('全完了。')


if __name__ == '__main__':
    main()
