### playlist.py - 曲の検索・プレイリストの作成・再生 ###
#
# Spotify の仕様変更（2026年2月、開発モードのアプリが対象）に合わせている。
#   - 検索は1回あたり最大10曲（取得開始位置は最大1000）
#   - プレイリスト作成は POST /me/playlists、曲の追加は /playlists/{id}/items
#   - 曲の「明るさ」などの情報はもう取得できないため、ジャンル検索で近い曲を集める

import random
import time
from datetime import datetime

import requests

import auth
import moods

API_BASE = 'https://api.spotify.com/v1'
SEARCH_LIMIT = 10          # Spotify の検索1回あたりの上限
MAX_PER_ARTIST = 2         # 同じアーティストばかりにならないようにする
YEAR_RANGES = ['1990-1999', '2000-2009', '2010-2019', '2020-2026']


class SpotifyError(Exception):
    """Spotify とのやり取りで起きたエラー（画面に出すメッセージを持つ）"""


def _headers():
    token = auth.get_valid_token()
    if not token:
        raise SpotifyError('ログインの有効期限が切れました。もう一度ログインしてください。')
    return {'Authorization': f'Bearer {token}'}


def _check(response, action, ok_codes=(200, 201)):
    if response.status_code in ok_codes:
        return
    if response.status_code == 401:
        raise SpotifyError('ログインの有効期限が切れました。もう一度ログインしてください。')
    if response.status_code == 429:
        raise SpotifyError('Spotify への問い合わせが多すぎます。少し時間をおいてから試してください。')
    if response.status_code == 403 and 'premium' in response.text.lower():
        raise SpotifyError('アプリの持ち主の Spotify Premium が確認できませんでした。契約直後は反映まで数時間かかることがあります。')
    if response.status_code >= 500:
        raise SpotifyError('Spotify 側が一時的に応答していません。少し時間をおいてから試してください。')
    print(f"エラー: {action}に失敗しました ({response.status_code}) {response.text}")
    raise SpotifyError(f'{action}に失敗しました（Spotify からの応答コード: {response.status_code}）')


# ---------- 曲を集める ----------

def _search(query, offset=0):
    params = {'q': query, 'type': 'track', 'limit': SEARCH_LIMIT,
              'offset': offset, 'market': 'from_token'}
    response = requests.get(f'{API_BASE}/search', headers=_headers(), params=params, timeout=10)
    if response.status_code >= 500:
        # Spotify 側の一時的な不調は、少し待って1回だけやり直す
        time.sleep(1)
        response = requests.get(f'{API_BASE}/search', headers=_headers(), params=params, timeout=10)
    _check(response, '曲の検索')
    return [t for t in response.json().get('tracks', {}).get('items', []) if t and t.get('uri')]


def _search_varied(query):
    """毎回違う曲になるよう、取得開始位置をランダムにずらして検索する。
    結果が無ければ、先頭から検索し直す。"""
    tracks = _search(query, offset=random.choice([0, 10, 20, 30, 50, 80]))
    return tracks or _search(query, offset=0)


def _top_artist_names(limit=10):
    """よく聴くアーティストの名前（取得できなければ空のリスト）"""
    response = requests.get(f'{API_BASE}/me/top/artists', headers=_headers(),
                            params={'limit': limit, 'time_range': 'medium_term'}, timeout=10)
    if response.status_code != 200:
        print(f"よく聴くアーティストを取得できませんでした ({response.status_code})")
        return []
    return [a['name'] for a in response.json().get('items', []) if a.get('name')]


def build_queries(genres, keywords=''):
    """検索に使う条件の一覧を作る。ジャンル × 年代 で幅を持たせる"""
    keywords = (keywords or '').strip()
    queries = []
    for genre in genres:
        year = random.choice(YEAR_RANGES)
        base = f'genre:"{genre}" year:{year}'
        queries.append(f'{keywords} {base}'.strip())
        queries.append(f'{keywords} genre:"{genre}"'.strip())
    if keywords:
        queries.append(keywords)
    return queries


def collect_tracks(genres, keywords='', count=20, include_top=False):
    """条件に合う曲を count 曲集める"""
    queries = build_queries(genres, keywords)
    random.shuffle(queries)

    candidates = []
    if include_top:
        # よく聴くアーティストの曲を、全体の3割くらい混ぜる
        names = _top_artist_names()
        random.shuffle(names)
        for name in names[:3]:
            genre_filter = f' genre:"{random.choice(genres)}"' if genres else ''
            found = _search(f'artist:"{name}"{genre_filter}') or _search(f'artist:"{name}"')
            candidates += found[:max(1, count // 10)]

    for query in queries:
        if len(candidates) >= count * 3:
            break
        candidates += _search_varied(query)

    # ジャンル名で何も見つからない場合は、ジャンル名をキーワードとして検索する
    if not candidates:
        for genre in genres:
            candidates += _search(genre)

    return _pick(candidates, count)


def _pick(candidates, count):
    """重複を除き、同じアーティストが続きすぎないように選ぶ"""
    seen, per_artist, picked = set(), {}, []
    pool = candidates[:]
    random.shuffle(pool)
    for track in pool:
        artist = (track.get('artists') or [{}])[0].get('name', '')
        if track['uri'] in seen or per_artist.get(artist, 0) >= MAX_PER_ARTIST:
            continue
        seen.add(track['uri'])
        per_artist[artist] = per_artist.get(artist, 0) + 1
        picked.append(track)
        if len(picked) >= count:
            break
    # 足りなければ、同じアーティストの制限をゆるめて補う
    for track in pool:
        if len(picked) >= count:
            break
        if track['uri'] not in seen:
            seen.add(track['uri'])
            picked.append(track)
    return picked


def summarize_track(track):
    images = track.get('album', {}).get('images') or []
    return {
        'name': track.get('name'),
        'artists': ', '.join(a.get('name', '') for a in track.get('artists', [])),
        'image': images[-1]['url'] if images else None,
        'url': track.get('external_urls', {}).get('spotify'),
    }


# ---------- プレイリストを作る ----------

def create_playlist(name, description, tracks, cover_base64=None):
    """非公開のプレイリストを作り、曲と表紙を設定する"""
    headers = _headers()

    response = requests.post(
        f'{API_BASE}/me/playlists',
        headers=headers,
        json={'name': name, 'description': description, 'public': False},
        timeout=10,
    )
    _check(response, 'プレイリストの作成')
    created = response.json()
    playlist_id = created['id']

    add_response = requests.post(
        f'{API_BASE}/playlists/{playlist_id}/items',
        headers=headers,
        json={'uris': [t['uri'] for t in tracks]},
        timeout=10,
    )
    _check(add_response, '曲の追加')

    cover_ok = False
    if cover_base64:
        # 表紙が設定できなくても、プレイリスト自体はできているのでエラーにはしない
        cover_response = requests.put(
            f'{API_BASE}/playlists/{playlist_id}/images',
            headers={**headers, 'Content-Type': 'image/jpeg'},
            data=cover_base64,
            timeout=15,
        )
        cover_ok = cover_response.status_code in (200, 202)
        if not cover_ok:
            print(f"表紙の設定に失敗しました ({cover_response.status_code}) {cover_response.text}")

    return {
        'id': playlist_id,
        'name': name,
        'url': created.get('external_urls', {}).get('spotify'),
        'cover_ok': cover_ok,
    }


def make_playlist_name(title):
    now = datetime.now()
    return f'Mood Music｜{title}｜{now.month}/{now.day} {now:%H:%M}'


def get_recent_playlists(limit=6):
    """このアプリで作ったプレイリスト（名前が「Mood Music｜」で始まるもの）"""
    response = requests.get(f'{API_BASE}/me/playlists', headers=_headers(),
                            params={'limit': 50}, timeout=10)
    _check(response, 'プレイリスト一覧の取得')
    result = []
    for item in response.json().get('items', []):
        if item and item.get('name', '').startswith('Mood Music｜'):
            images = item.get('images') or []
            result.append({
                'id': item['id'],
                'name': item['name'],
                'url': item.get('external_urls', {}).get('spotify'),
                'image': images[0]['url'] if images else None,
            })
        if len(result) >= limit:
            break
    return result


# ---------- 再生 ----------

def play_playlist(playlist_id):
    """開いている Spotify アプリ（端末）でプレイリストを再生する"""
    headers = _headers()

    devices_response = requests.get(f'{API_BASE}/me/player/devices', headers=headers, timeout=10)
    _check(devices_response, '再生できる端末の取得')
    devices = devices_response.json().get('devices', [])
    if not devices:
        raise SpotifyError('再生できる端末が見つかりませんでした。Spotify アプリを開いてから、もう一度お試しください。')

    device = next((d for d in devices if d.get('is_active')), devices[0])
    play_response = requests.put(
        f'{API_BASE}/me/player/play',
        headers=headers,
        params={'device_id': device['id']},
        json={'context_uri': f'spotify:playlist:{playlist_id}'},
        timeout=10,
    )
    _check(play_response, 'プレイリストの再生', ok_codes=(200, 202, 204))
    return device.get('name', '端末')
