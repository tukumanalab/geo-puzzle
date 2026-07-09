export interface MunicipalityInfo {
  code: string;   // 5桁の全国地方公共団体コード
  name: string;   // 市区町村名（N03_004）
  gun: string;    // 郡・政令市名（N03_003、無い場合は空文字）
}

export interface PrefManifest {
  prefCode: string;
  prefName: string;
  municipalities: MunicipalityInfo[];
}

export interface FrameInfo {
  file: string;     // 例: frame_1.stl
  label: string;    // 例: フレーム 1/3（西）
  widthMm: number;
  heightMm: number;
}

export interface BBox { minLon: number; maxLon: number; minLat: number; maxLat: number; }
