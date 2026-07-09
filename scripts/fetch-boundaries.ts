/**
 * 国土数値情報 N03（行政区域）から指定した都道府県の市区町村境界を取得する。
 *
 * Usage:
 *   npm run data:fetch -- 13        # 東京都
 *   npm run data:fetch -- 19        # 山梨県
 *
 * 出力:
 *   public/data/{pref}/boundary/{code}.json   市区町村ごとの GeoJSON Feature
 *   public/data/{pref}/manifest.json          市区町村一覧
 *   public/data/index.json                    生成済み都道府県一覧
 *
 * オプション設定: config/{pref}.json
 *   { "excludeCodes": ["13361", ...], "n03Year": 2024 }
 */
import * as fs from 'fs';
import * as path from 'path';
import * as https from 'https';
import * as http from 'http';
import JSZip from 'jszip';

interface PrefConfig {
  excludeCodes?: string[];
  n03Year?: number;
}

interface GeoJsonFeature {
  type: 'Feature';
  properties: {
    N03_001: string | null; // 都道府県名
    N03_002: string | null; // 支庁・振興局名
    N03_003: string | null; // 郡・政令市名
    N03_004: string | null; // 市区町村名
    N03_005: string | null;
    N03_007: string | null; // 行政区域コード
  };
  geometry: {
    type: 'Polygon' | 'MultiPolygon';
    coordinates: number[][][][] | number[][][];
  };
}

function download(url: string): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const proto = url.startsWith('https') ? https : http;
    proto.get(url, { timeout: 120000 }, (res) => {
      if (res.statusCode && res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        return resolve(download(res.headers.location));
      }
      if (res.statusCode !== 200) return reject(new Error(`HTTP ${res.statusCode} for ${url}`));
      const chunks: Buffer[] = [];
      res.on('data', (c: Buffer) => chunks.push(c));
      res.on('end', () => resolve(Buffer.concat(chunks)));
      res.on('error', reject);
    }).on('error', reject);
  });
}

function loadConfig(pref: string): PrefConfig {
  const p = path.join(process.cwd(), 'config', `${pref}.json`);
  if (!fs.existsSync(p)) return {};
  return JSON.parse(fs.readFileSync(p, 'utf-8')) as PrefConfig;
}

interface ManifestMunicipality { code: string; name: string; gun: string; }
interface Manifest { prefCode: string; prefName: string; municipalities: ManifestMunicipality[]; }

function updateIndex(prefCode: string, prefName: string) {
  const indexPath = path.join(process.cwd(), 'public', 'data', 'index.json');
  let index: { code: string; name: string }[] = [];
  if (fs.existsSync(indexPath)) {
    index = JSON.parse(fs.readFileSync(indexPath, 'utf-8'));
  }
  if (!index.some(e => e.code === prefCode)) {
    index.push({ code: prefCode, name: prefName });
    index.sort((a, b) => a.code.localeCompare(b.code));
  }
  fs.writeFileSync(indexPath, JSON.stringify(index, null, 2));
}

async function main() {
  const arg = process.argv[2];
  if (!arg || !/^\d{1,2}$/.test(arg)) {
    console.error('Usage: npm run data:fetch -- <都道府県コード 01〜47>');
    process.exit(1);
  }
  const pref = arg.padStart(2, '0');
  const prefNum = Number(pref);
  if (prefNum < 1 || prefNum > 47) {
    console.error(`不正な都道府県コード: ${pref}`);
    process.exit(1);
  }

  const config = loadConfig(pref);
  const excluded = new Set(config.excludeCodes ?? []);
  const year = config.n03Year ?? 2024;

  const dataDir = path.join(process.cwd(), 'public', 'data', pref);
  const outDir = path.join(dataDir, 'boundary');
  const manifestPath = path.join(dataDir, 'manifest.json');
  fs.mkdirSync(outDir, { recursive: true });

  // 既存 manifest の境界ファイルがすべて揃っていれば再ダウンロード不要
  // 下 3 桁が 000 のコードは都道府県全体・所属未定地などで市区町村ではない
  const isMunicipality = (code: string) => !code.endsWith('000');

  if (fs.existsSync(manifestPath)) {
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8')) as Manifest;
    const kept = manifest.municipalities.filter(m => !excluded.has(m.code) && isMunicipality(m.code));
    const allExist = kept.length > 0 &&
      kept.every(m => fs.existsSync(path.join(outDir, `${m.code}.json`)));
    if (allExist) {
      const next: Manifest = { ...manifest, municipalities: kept };
      fs.writeFileSync(manifestPath, JSON.stringify(next, null, 2));
      updateIndex(manifest.prefCode, manifest.prefName);
      console.log(`境界ファイルはすべて存在します（${kept.length} 市区町村）。manifest を更新してスキップ。`);
      return;
    }
  }

  const url = `https://nlftp.mlit.go.jp/ksj/gml/data/N03/N03-${year}/N03-${year}0101_${pref}_GML.zip`;
  console.log(`N03-${year} をダウンロード中: ${url}`);
  const buf = await download(url);
  const zip = await JSZip.loadAsync(buf);

  const geojsonFile = Object.keys(zip.files).find(f => f.endsWith('.geojson'));
  if (!geojsonFile) throw new Error('GeoJSON ファイルが ZIP 内に見つかりません');
  console.log(`  GeoJSON: ${geojsonFile}`);

  const geojsonStr = await zip.files[geojsonFile].async('string');
  const geojson = JSON.parse(geojsonStr) as { features: GeoJsonFeature[] };
  console.log(`  フィーチャ数: ${geojson.features.length}`);

  // N03_007（行政区域コード）でポリゴンをグループ化
  const grouped = new Map<string, { rings: number[][][]; name: string; gun: string }>();
  let prefName = '';

  for (const feat of geojson.features) {
    const code = feat.properties.N03_007;
    if (!code || excluded.has(code) || !isMunicipality(code)) continue;
    // 政令指定都市では N03_004 = 市名、N03_005 = 区名（N03-2024 以降）
    const wardName = feat.properties.N03_005;
    const name = wardName ?? feat.properties.N03_004;
    if (!name) continue; // コード付きでも名称のない領域は除外
    prefName = prefName || (feat.properties.N03_001 ?? '');
    // グループ表示用: 政令市の区は市名、郡部の町村は郡名
    const gun = wardName ? (feat.properties.N03_004 ?? '') : (feat.properties.N03_003 ?? '');

    if (!grouped.has(code)) grouped.set(code, { rings: [], name, gun });
    const geom = feat.geometry;
    if (geom.type === 'Polygon') {
      grouped.get(code)!.rings.push(geom.coordinates as number[][][]);
    } else if (geom.type === 'MultiPolygon') {
      for (const poly of geom.coordinates as number[][][][]) {
        grouped.get(code)!.rings.push(poly);
      }
    }
  }

  console.log(`  市区町村数: ${grouped.size}（除外 ${excluded.size} 件指定）`);

  const codes = [...grouped.keys()].sort();
  for (const code of codes) {
    const { rings, name } = grouped.get(code)!;
    const feature = {
      type: 'Feature',
      properties: { code, name },
      geometry: { type: 'MultiPolygon', coordinates: rings },
    };
    fs.writeFileSync(path.join(outDir, `${code}.json`), JSON.stringify(feature));
    console.log(`  ${code}.json 書き込み完了 (${name}, ${rings.length} ポリゴン)`);
  }

  const manifest: Manifest = {
    prefCode: pref,
    prefName,
    municipalities: codes.map(code => {
      const { name, gun } = grouped.get(code)!;
      return { code, name, gun };
    }),
  };
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));
  updateIndex(pref, prefName);
  console.log(`完了。manifest: ${manifestPath}`);
}

main().catch(e => { console.error(e); process.exit(1); });
