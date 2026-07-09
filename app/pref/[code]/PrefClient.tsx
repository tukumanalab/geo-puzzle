'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import { BASE_PATH, colorForIndex } from '../../../lib/constants';
import { prefByCode } from '../../../lib/prefectures';
import type { FrameInfo, MunicipalityInfo, PrefManifest } from '../../../lib/types';

const StlViewer = dynamic(() => import('../../components/StlViewer'), { ssr: false });

const README_TXT =
  '地形データ: 国土地理院 基盤地図情報数値標高モデル（DEM）\n' +
  '行政界データ: 国土交通省 国土数値情報（行政区域データ）N03\n' +
  '本データは上記データを加工して作成したものです。\n';

interface Municipality extends MunicipalityInfo { color: string; }
interface Group { label: string; municipalities: Municipality[]; }

// 市区町村コードの 3 桁目で 区 / 市 / 町村 に自動グループ化する
function buildGroups(manifest: PrefManifest): Group[] {
  const groups = new Map<string, Municipality[]>();
  manifest.municipalities.forEach((m, i) => {
    const kind = m.code[2];
    let label: string;
    if (kind === '1') label = m.gun || '特別区';       // 政令市の区 or 東京特別区
    else if (kind === '2') label = '市';
    else label = '町村';
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push({ ...m, color: colorForIndex(i) });
  });
  return [...groups.entries()].map(([label, municipalities]) => ({ label, municipalities }));
}

export default function PrefClient({ code }: { code: string }) {
  const pref = prefByCode(code);
  const [manifest, setManifest] = useState<PrefManifest | null | 'error'>(null);
  const [frames, setFrames] = useState<FrameInfo[]>([]);
  const [zippingKey, setZippingKey] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ file: string; name: string; color: string } | null>(null);
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set());
  const [excluded, setExcluded] = useState<Set<string>>(new Set());

  useEffect(() => {
    fetch(`${BASE_PATH}/data/${code}/manifest.json`)
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((m: PrefManifest) => {
        setManifest(m);
        setOpenGroups(new Set(buildGroups(m).map(g => g.label)));
      })
      .catch(() => setManifest('error'));
    fetch(`${BASE_PATH}/data/${code}/frames.json`)
      .then(r => (r.ok ? r.json() : []))
      .then(setFrames)
      .catch(() => setFrames([]));
  }, [code]);

  function toggleExclude(c: string) {
    setExcluded(prev => {
      const next = new Set(prev);
      next.has(c) ? next.delete(c) : next.add(c);
      return next;
    });
  }

  function toggleGroup(label: string) {
    setOpenGroups(prev => {
      const next = new Set(prev);
      next.has(label) ? next.delete(label) : next.add(label);
      return next;
    });
  }

  async function buildAndDownloadZip(municipalities: Municipality[], zipName: string, key: string) {
    setZippingKey(key);
    try {
      const JSZip = (await import('jszip')).default;
      const zip = new JSZip();
      const targets = municipalities.filter(m => !excluded.has(m.code));
      await Promise.all(targets.map(async (m) => {
        const resp = await fetch(`${BASE_PATH}/data/${code}/stl/${m.code}.stl`);
        if (resp.ok) zip.file(`${m.code}_${m.name}.stl`, await resp.arrayBuffer());
      }));
      zip.file('README.txt', README_TXT);
      const blob = await zip.generateAsync({ type: 'blob' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = zipName; a.click();
      URL.revokeObjectURL(url);
    } finally {
      setZippingKey(null);
    }
  }

  if (manifest === null) {
    return <div className="max-w-xl mx-auto px-4 py-12 text-gray-500">読み込み中...</div>;
  }
  if (manifest === 'error') {
    return (
      <div className="max-w-xl mx-auto px-4 py-12 flex flex-col gap-4">
        <h1 className="text-2xl font-bold">{pref?.name ?? code} のデータは未生成です</h1>
        <p className="text-gray-700 text-sm leading-relaxed">
          <code className="mx-1 px-1.5 py-0.5 bg-gray-200 rounded text-gray-800">npm run generate -- {code}</code>
          を実行してデータを生成してください。
        </p>
        <Link href="/" className="text-emerald-700 hover:text-emerald-500 text-sm">← 都道府県一覧へ</Link>
      </div>
    );
  }

  const groups = buildGroups(manifest);
  const prefEn = pref?.nameEn ?? code;

  return (
    <>
      <div className="max-w-xl mx-auto px-4 py-12 flex flex-col gap-10">
        <header className="flex flex-col gap-2">
          <Link href="/" className="text-emerald-700 hover:text-emerald-500 text-sm">← 都道府県一覧</Link>
          <h1 className="text-3xl font-bold tracking-tight">{manifest.prefName} 3D 市区町村パズル</h1>
          <p className="text-gray-700 leading-relaxed">
            {manifest.prefName}の市区町村（{manifest.municipalities.length} 地区）の地形を 3D プリントできるパズルです。
          </p>
        </header>

        {groups.map((group, gi) => {
          const isOpen = openGroups.has(group.label);
          const isZipping = zippingKey === group.label;
          return (
            <section key={group.label} className="flex flex-col">
              <div className="flex items-center justify-between border-b border-gray-200 pb-2">
                <button
                  onClick={() => toggleGroup(group.label)}
                  className="flex items-center gap-2 group flex-1 min-w-0"
                >
                  <h2 className="text-sm font-semibold text-gray-600 uppercase tracking-widest group-hover:text-gray-900 transition-colors">
                    {group.label}（{group.municipalities.length}）
                  </h2>
                  <span className={`text-gray-400 text-xs transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`}>▼</span>
                </button>
                <button
                  onClick={() => buildAndDownloadZip(group.municipalities, `${prefEn}-puzzle-${gi + 1}.zip`, group.label)}
                  disabled={isZipping}
                  className="text-xs text-emerald-700 hover:text-emerald-500 disabled:opacity-50 transition-colors flex-shrink-0 ml-4"
                >
                  {isZipping ? 'ZIP 作成中...' : 'ZIP ダウンロード'}
                </button>
              </div>
              {isOpen && (
                <ul className="flex flex-col divide-y divide-gray-200">
                  {group.municipalities.map((m) => (
                    <li key={m.code} className="flex items-center justify-between py-4 gap-4">
                      <div className="flex items-center gap-3 min-w-0">
                        <input
                          type="checkbox"
                          checked={!excluded.has(m.code)}
                          onChange={() => toggleExclude(m.code)}
                          className="w-4 h-4 flex-shrink-0 accent-emerald-500 cursor-pointer"
                        />
                        <span className="w-1 h-8 rounded-full flex-shrink-0" style={{ background: m.color }} />
                        <div className={excluded.has(m.code) ? 'opacity-40' : ''}>
                          <span className="font-semibold">{m.name}</span>
                          <span className="ml-2 text-gray-500 text-sm">{m.code}</span>
                        </div>
                      </div>
                      <div className="flex items-center gap-4 flex-shrink-0">
                        <button
                          onClick={() => setPreview({ file: `${m.code}.stl`, name: m.name, color: m.color })}
                          className="text-sm text-gray-600 hover:text-gray-900 transition-colors"
                        >
                          プレビュー
                        </button>
                        <a
                          href={`${BASE_PATH}/data/${code}/stl/${m.code}.stl`}
                          download={`${m.code}_${m.name}.stl`}
                          className="bg-blue-600 hover:bg-blue-500 transition-colors px-3 py-1.5 rounded text-sm font-medium"
                        >
                          ダウンロード
                        </a>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          );
        })}

        <button
          onClick={() => buildAndDownloadZip(groups.flatMap(g => g.municipalities), `${prefEn}-puzzle-all.zip`, 'all')}
          disabled={zippingKey === 'all'}
          className="w-full py-3 bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-50 transition-colors rounded-lg font-semibold"
        >
          {zippingKey === 'all' ? 'ZIP 作成中...' : '全市区町村まとめてダウンロード（ZIP）'}
        </button>

        {frames.length > 0 && (
          <section className="flex flex-col gap-3">
            <h2 className="text-sm font-semibold text-gray-600 uppercase tracking-widest border-b border-gray-200 pb-2">
              枠（フレーム）
            </h2>
            <p className="text-xs text-gray-600">
              ピースをはめ込むトレイ型の枠です。
              {frames.length > 1 && `${frames.length} つのセクションをタブでつなげて一体の枠として使用できます。`}
            </p>
            <div className="flex flex-col gap-2">
              {frames.map((f) => (
                <div key={f.file} className="flex items-center justify-between py-2 border-b border-gray-200 last:border-0">
                  <div>
                    <span className="font-medium text-sm">{f.label}</span>
                    <span className="ml-2 text-gray-500 text-xs">{f.widthMm} × {f.heightMm} mm</span>
                  </div>
                  <div className="flex items-center gap-4 flex-shrink-0">
                    <button
                      onClick={() => setPreview({ file: f.file, name: f.label, color: '#888888' })}
                      className="text-sm text-gray-600 hover:text-gray-900 transition-colors"
                    >
                      プレビュー
                    </button>
                    <a
                      href={`${BASE_PATH}/data/${code}/stl/${f.file}`}
                      download={f.file}
                      className="bg-blue-600 hover:bg-blue-500 transition-colors px-3 py-1.5 rounded text-sm font-medium"
                    >
                      ダウンロード
                    </a>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        <footer className="text-xs text-gray-500 border-t border-gray-200 pt-5 flex flex-col gap-1">
          <span>地形: <a href="https://maps.gsi.go.jp/development/ichiran.html" className="underline hover:text-gray-900 transition-colors">国土地理院 基盤地図情報数値標高モデル</a></span>
          <span>行政界: <a href="https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-v3_1.html" className="underline hover:text-gray-900 transition-colors">国土交通省 国土数値情報 N03</a></span>
        </footer>
      </div>

      {preview && (
        <div
          className="fixed inset-0 z-50 flex flex-col bg-gray-50"
          onClick={(e) => { if (e.target === e.currentTarget) setPreview(null); }}
        >
          <div className="flex items-center justify-between px-4 py-3 border-b border-gray-200 flex-shrink-0">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setPreview(null)}
                className="text-gray-500 hover:text-gray-900 transition-colors text-sm flex items-center gap-1"
                aria-label="トップへ戻る"
              >
                ← 戻る
              </button>
              <span className="w-1 h-5 rounded-full flex-shrink-0" style={{ background: preview.color }} />
              <span className="font-semibold">{preview.name}</span>
              <span className="text-gray-500 text-xs hidden sm:inline">ドラッグで回転 / スクロールでズーム</span>
            </div>
            <button
              onClick={() => setPreview(null)}
              className="text-gray-500 hover:text-gray-900 transition-colors text-xl leading-none px-2"
              aria-label="閉じる"
            >
              ✕
            </button>
          </div>
          <div className="flex-1 min-h-0">
            <StlViewer
              url={`${BASE_PATH}/data/${code}/stl/${preview.file}`}
              color={preview.color}
            />
          </div>
        </div>
      )}
    </>
  );
}
