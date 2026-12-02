### user.py - ユーザー情報関連の処理 ###

import requests

import auth

API_BASE = 'https://api.spotify.com/v1'


def get_display_name():
    """ログイン中のユーザーの表示名を返す（取得できなければ None）"""
    token = auth.get_valid_token()
    if not token:
        return None

    response = requests.get(f'{API_BASE}/me', headers={'Authorization': f'Bearer {token}'}, timeout=10)
    if response.status_code != 200:
        print(f"エラー: ユーザー情報の取得に失敗しました ({response.status_code})")
        return None

    user_info = response.json()
    return user_info.get('display_name') or user_info.get('id')
