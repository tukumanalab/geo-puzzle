import { PREFECTURES } from '../../../lib/prefectures';
import PrefClient from './PrefClient';

export function generateStaticParams() {
  return PREFECTURES.map(p => ({ code: p.code }));
}

export default function PrefPage({ params }: { params: { code: string } }) {
  return <PrefClient code={params.code} />;
}
