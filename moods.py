### moods.py - 気分ごとの設定（色・ジャンル・検索キーワード） ###
#
# Spotify には「この曲は明るい・暗い」を返す機能がもう無いため、
# 気分ごとに「合いそうなジャンル」を決めて、ジャンル検索で曲を集める。
#
#   match : 今の気分に寄り添う曲
#   lift  : 気分を切り替えたいときの曲（前向きな方向へ）

MOODS = {
    'happy': {
        'label': '喜び', 'color': '#FFB703',
        'match': ['j-pop', 'dance', 'funk', 'disco', 'pop'],
        'lift':  ['j-pop', 'dance', 'funk', 'disco', 'pop'],
    },
    'sad': {
        'label': '悲しみ', 'color': '#4361EE',
        'match': ['acoustic', 'piano', 'singer-songwriter', 'soul'],
        'lift':  ['soul', 'gospel', 'j-pop', 'indie pop'],
    },
    'angry': {
        'label': '怒り', 'color': '#E63946',
        'match': ['rock', 'metal', 'punk', 'hard rock'],
        'lift':  ['ambient', 'jazz', 'bossa nova', 'acoustic'],
    },
    'disgust': {
        'label': '嫌悪', 'color': '#6A994E',
        'match': ['alternative', 'grunge', 'hip hop'],
        'lift':  ['city pop', 'funk', 'indie pop'],
    },
    'fear': {
        'label': '恐れ', 'color': '#7B2CBF',
        'match': ['soundtrack', 'ambient', 'classical'],
        'lift':  ['piano', 'acoustic', 'lo-fi', 'chill'],
    },
    'surprise': {
        'label': '驚き', 'color': '#F72585',
        'match': ['edm', 'electronic', 'k-pop', 'house'],
        'lift':  ['edm', 'electronic', 'k-pop', 'house'],
    },
    'neutral': {
        'label': '平常', 'color': '#2A9D8F',
        'match': ['lo-fi', 'chill', 'jazz', 'city pop'],
        'lift':  ['indie pop', 'funk', 'j-pop', 'city pop'],
    },
}

# キーワード・ジャンルで選ぶモードの選択肢（Spotify のジャンル名 : 画面に出す名前）
GENRES = {
    'j-pop': 'J-POP', 'j-rock': '邦ロック', 'anime': 'アニメ', 'city pop': 'シティポップ',
    'k-pop': 'K-POP', 'pop': 'ポップ', 'rock': 'ロック', 'hip hop': 'ヒップホップ',
    'r-n-b': 'R&B', 'soul': 'ソウル', 'jazz': 'ジャズ', 'classical': 'クラシック',
    'piano': 'ピアノ', 'acoustic': 'アコースティック', 'lo-fi': 'ローファイ', 'chill': 'チル',
    'edm': 'EDM', 'house': 'ハウス', 'metal': 'メタル', 'ambient': 'アンビエント',
}

DEFAULT_MOOD = 'neutral'


def public_config():
    """画面（JavaScript）に渡す設定"""
    return {
        'moods': {key: {'label': m['label'], 'color': m['color']} for key, m in MOODS.items()},
        'genres': GENRES,
    }


def genres_for(mood, direction='match'):
    config = MOODS.get(mood, MOODS[DEFAULT_MOOD])
    return config['lift'] if direction == 'lift' else config['match']
