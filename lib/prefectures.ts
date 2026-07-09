export interface PrefectureInfo {
  code: string;   // '01'〜'47'
  name: string;   // 漢字名
  nameEn: string; // ローマ字（ファイル名用）
}

export const PREFECTURES: PrefectureInfo[] = [
  { code: '01', name: '北海道',   nameEn: 'hokkaido' },
  { code: '02', name: '青森県',   nameEn: 'aomori' },
  { code: '03', name: '岩手県',   nameEn: 'iwate' },
  { code: '04', name: '宮城県',   nameEn: 'miyagi' },
  { code: '05', name: '秋田県',   nameEn: 'akita' },
  { code: '06', name: '山形県',   nameEn: 'yamagata' },
  { code: '07', name: '福島県',   nameEn: 'fukushima' },
  { code: '08', name: '茨城県',   nameEn: 'ibaraki' },
  { code: '09', name: '栃木県',   nameEn: 'tochigi' },
  { code: '10', name: '群馬県',   nameEn: 'gunma' },
  { code: '11', name: '埼玉県',   nameEn: 'saitama' },
  { code: '12', name: '千葉県',   nameEn: 'chiba' },
  { code: '13', name: '東京都',   nameEn: 'tokyo' },
  { code: '14', name: '神奈川県', nameEn: 'kanagawa' },
  { code: '15', name: '新潟県',   nameEn: 'niigata' },
  { code: '16', name: '富山県',   nameEn: 'toyama' },
  { code: '17', name: '石川県',   nameEn: 'ishikawa' },
  { code: '18', name: '福井県',   nameEn: 'fukui' },
  { code: '19', name: '山梨県',   nameEn: 'yamanashi' },
  { code: '20', name: '長野県',   nameEn: 'nagano' },
  { code: '21', name: '岐阜県',   nameEn: 'gifu' },
  { code: '22', name: '静岡県',   nameEn: 'shizuoka' },
  { code: '23', name: '愛知県',   nameEn: 'aichi' },
  { code: '24', name: '三重県',   nameEn: 'mie' },
  { code: '25', name: '滋賀県',   nameEn: 'shiga' },
  { code: '26', name: '京都府',   nameEn: 'kyoto' },
  { code: '27', name: '大阪府',   nameEn: 'osaka' },
  { code: '28', name: '兵庫県',   nameEn: 'hyogo' },
  { code: '29', name: '奈良県',   nameEn: 'nara' },
  { code: '30', name: '和歌山県', nameEn: 'wakayama' },
  { code: '31', name: '鳥取県',   nameEn: 'tottori' },
  { code: '32', name: '島根県',   nameEn: 'shimane' },
  { code: '33', name: '岡山県',   nameEn: 'okayama' },
  { code: '34', name: '広島県',   nameEn: 'hiroshima' },
  { code: '35', name: '山口県',   nameEn: 'yamaguchi' },
  { code: '36', name: '徳島県',   nameEn: 'tokushima' },
  { code: '37', name: '香川県',   nameEn: 'kagawa' },
  { code: '38', name: '愛媛県',   nameEn: 'ehime' },
  { code: '39', name: '高知県',   nameEn: 'kochi' },
  { code: '40', name: '福岡県',   nameEn: 'fukuoka' },
  { code: '41', name: '佐賀県',   nameEn: 'saga' },
  { code: '42', name: '長崎県',   nameEn: 'nagasaki' },
  { code: '43', name: '熊本県',   nameEn: 'kumamoto' },
  { code: '44', name: '大分県',   nameEn: 'oita' },
  { code: '45', name: '宮崎県',   nameEn: 'miyazaki' },
  { code: '46', name: '鹿児島県', nameEn: 'kagoshima' },
  { code: '47', name: '沖縄県',   nameEn: 'okinawa' },
];

export function prefByCode(code: string): PrefectureInfo | undefined {
  return PREFECTURES.find(p => p.code === code);
}
