### playlist.py - プレイリスト関連の処理 ###
#
# Spotify の仕様変更（2026年2月、開発モードのアプリが対象）に合わせている。
#   - プレイリスト作成：POST /me/playlists
#   - 曲の取得・追加：/playlists/{id}/items（旧 /tracks）
#   - 曲を取得できるのは「自分が作成した」か「共同編集している」プレイリストだけ

import random

import requests
from flask import session

API_BASE = 'https://api.spotify.com/v1'

# 感情ごとに、曲を選ぶ元にするプレイリストの ID。
# 自分のアカウントで作成した（または共同編集している）プレイリストを指定すること。
# ID は Spotify でプレイリストの「共有 → リンクをコピー」で得た URL の
# https://open.spotify.com/playlist/ の後ろの部分。
EMOTION_PLAYLIST_IDS = {
    'happy': '2ueDXPsvpcfjMFql9l4twB',
    'sad': '2pcmHogp3RypsBg5yl4zby',
    'angry': '75nNUxdK2IuoK5MSlAyOzh',
    'disgust': '49QqGb3d1mPDPNaHSU3yg8',
    'fear': '5cYQ5EBtbrDHJ5a6VGwhHB',
    'surprise': '11ovVWAWps68cB7PqTQYel',
    'neutral': '40YMoTlASqtbCqDmxMMnn9',
}

TRACKS_PER_PLAYLIST = 10


class SpotifyError(Exception):
    """Spotify とのやり取りで起きたエラー（画面に出すメッセージを持つ）"""


def _headers():
    access_token = session.get('access_token')
    if not access_token:
        raise SpotifyError('ログインの有効期限が切れました。もう一度ログインしてください。')
    return {'Authorization': f'Bearer {access_token}'}


def _check(response, action, ok_codes=(200, 201)):
    if response.status_code in ok_codes:
        return
    if response.status_code == 401:
        raise SpotifyError('ログインの有効期限が切れました。もう一度ログインしてください。')
    print(f"エラー: {action}に失敗しました ({response.status_code}) {response.text}")
    raise SpotifyError(f'{action}に失敗しました（Spotify からの応答コード: {response.status_code}）')


def get_tracks_for_emotion(emotion, count=TRACKS_PER_PLAYLIST):
    """感情に対応する元プレイリストから、曲をランダムに count 曲選ぶ"""
    playlist_id = EMOTION_PLAYLIST_IDS.get(emotion, EMOTION_PLAYLIST_IDS['neutral'])
    url = f'{API_BASE}/playlists/{playlist_id}/items'
    params = {'limit': 50}
    track_uris = []

    # 1回で最大50曲までしか返ってこないので、次のページがある限り続けて取得する（最大10ページ）
    for _ in range(10):
        response = requests.get(url, headers=_headers(), params=params, timeout=10)
        if response.status_code in (403, 404):
            raise SpotifyError(
                f'「{emotion}」用の元プレイリストから曲を取得できませんでした。'
                '自分が作成したか共同編集しているプレイリストの ID を playlist.py に設定してください。'
            )
        _check(response, '曲の取得')

        data = response.json()
        for entry in data.get('items', []):
            # 新しい仕様では 'item'、古い仕様では 'track' に曲の情報が入っている
            track = entry.get('item') or entry.get('track')
            uri = (track or {}).get('uri', '')
            if uri.startswith('spotify:track:'):
                track_uris.append(uri)

        url = data.get('next')
        params = None  # 次のページの URL には条件が含まれている
        if not url:
            break

    if not track_uris:
        raise SpotifyError(f'「{emotion}」用の元プレイリストに曲が入っていません。')

    return random.sample(track_uris, min(count, len(track_uris)))


def create_playlist(playlist_name, track_uris):
    """非公開のプレイリストを作り、曲を追加する。作成したプレイリストの情報を返す"""
    headers = _headers()

    response = requests.post(
        f'{API_BASE}/me/playlists',
        headers=headers,
        json={
            'name': playlist_name,
            'description': 'Mood Music が表情から読み取った感情をもとに作成したプレイリスト',
            'public': False,
        },
        timeout=10,
    )
    _check(response, 'プレイリストの作成')
    created = response.json()
    playlist_id = created['id']

    if track_uris:
        add_response = requests.post(
            f'{API_BASE}/playlists/{playlist_id}/items',
            headers=headers,
            json={'uris': track_uris},
            timeout=10,
        )
        _check(add_response, '曲の追加')

    # 「再生」ボタンで使うため、最後に作ったプレイリストを覚えておく
    session['playlist_id'] = playlist_id
    return {
        'id': playlist_id,
        'name': playlist_name,
        'url': created.get('external_urls', {}).get('spotify'),
    }


def get_playlists():
    """ログイン中のユーザーのプレイリスト一覧を返す"""
    response = requests.get(
        f'{API_BASE}/me/playlists',
        headers=_headers(),
        params={'limit': 50},
        timeout=10,
    )
    _check(response, 'プレイリスト一覧の取得')
    return response.json().get('items', [])


def play_playlist(playlist_id):
    """開いている Spotify アプリ（端末）でプレイリストを再生する"""
    headers = _headers()

    devices_response = requests.get(f'{API_BASE}/me/player/devices', headers=headers, timeout=10)
    _check(devices_response, '再生できる端末の取得')
    devices = devices_response.json().get('devices', [])
    if not devices:
        raise SpotifyError('再生できる端末が見つかりませんでした。パソコンかスマートフォンで Spotify アプリを開いてから、もう一度お試しください。')

    # 今使っている端末があればそれを、なければ最初の端末を使う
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
