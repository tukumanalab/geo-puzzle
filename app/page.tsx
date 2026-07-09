'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { PREFECTURES } from '../lib/prefectures';
import { BASE_PATH } from '../lib/constants';

export default function HomePage() {
  const [generated, setGenerated] = useState<Set<string> | null>(null);

  useEffect(() => {
    fetch(`${BASE_PATH}/data/index.json`)
      .then(r => (r.ok ? r.json() : []))
      .then((list: { code: string }[]) => setGenerated(new Set(list.map(e => e.code))))
      .catch(() => setGenerated(new Set()));
  }, []);

  return (
    <div className="max-w-2xl mx-auto px-4 py-12 flex flex-col gap-10">
      <header className="flex flex-col gap-2">
        <h1 className="text-3xl font-bold tracking-tight">都道府県 3D 市区町村パズル</h1>
        <p className="text-gray-700 leading-relaxed">
          各都道府県の市区町村の地形を 3D プリントできるパズルです。<br />
          国土地理院の標高データから生成した STL ファイルを配布しています。
        </p>
      </header>

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-semibold text-gray-600 uppercase tracking-widest border-b border-gray-200 pb-2">
          都道府県を選択
        </h2>
        {generated === null ? (
          <p className="text-gray-500 text-sm">読み込み中...</p>
        ) : (
          <>
            <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
              {PREFECTURES.map((p) => {
                const has = generated.has(p.code);
                return (
                  <Link
                    key={p.code}
                    href={`/pref/${p.code}/`}
                    title={has ? undefined : 'データ未生成（生成手順を表示）'}
                    className={
                      has
                        ? 'rounded-lg px-3 py-2.5 text-sm font-medium bg-emerald-100 hover:bg-emerald-200 border border-emerald-300 text-emerald-900 transition-colors text-center'
                        : 'rounded-lg px-3 py-2.5 text-sm bg-white hover:bg-gray-100 border border-gray-200 text-gray-400 hover:text-gray-600 transition-colors text-center'
                    }
                  >
                    {p.name}
                  </Link>
                );
              })}
            </div>
            <p className="text-xs text-gray-500">
              緑色の都道府県がダウンロード可能です。薄い表示の都道府県はデータ未生成で、クリックすると生成手順が表示されます。
            </p>
            {generated.size === 0 && (
              <p className="text-xs text-gray-500 leading-relaxed mt-2">
                まだデータが生成されていません。
                <code className="mx-1 px-1.5 py-0.5 bg-gray-200 rounded text-gray-800">npm run generate -- 13</code>
                のように都道府県コードを指定して生成してください。
              </p>
            )}
          </>
        )}
      </section>

      <footer className="text-xs text-gray-500 border-t border-gray-200 pt-5 flex flex-col gap-1">
        <span>地形: <a href="https://maps.gsi.go.jp/development/ichiran.html" className="underline hover:text-gray-900 transition-colors">国土地理院 基盤地図情報数値標高モデル</a></span>
        <span>行政界: <a href="https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-v3_1.html" className="underline hover:text-gray-900 transition-colors">国土交通省 国土数値情報 N03</a></span>
      </footer>
    </div>
  );
}
