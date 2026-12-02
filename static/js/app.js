// app.js - Mood Music の画面の動き
//
// ・表情の判定は face-api（ブラウザで動く表情認識ライブラリ）で行い、映像は外に送らない
// ・プレイリストの作成はサーバーの /api/playlist に依頼する

const CONFIG = JSON.parse(document.getElementById('config').textContent);
const MOODS = CONFIG.moods;
// 表情認識ライブラリ（@vladmandic/face-api 1.7.15、MIT ライセンス）はアプリに同梱している
const FACE_API_URL = '/static/vendor/face-api/face-api.esm.js';
const MODEL_URL = '/static/vendor/face-api/model/';

// face-api の感情名 → このアプリの感情名
const EXPRESSION_TO_MOOD = {
    happy: 'happy', sad: 'sad', angry: 'angry', disgusted: 'disgust',
    fearful: 'fear', surprised: 'surprise', neutral: 'neutral',
};
const SMOOTHING = 0.25;   // 判定のぶれを抑える度合い（小さいほどゆっくり変化）
const DETECT_INTERVAL = 150;

const $ = (id) => document.getElementById(id);

const state = {
    tab: 'face',
    direction: 'match',
    scores: null,        // 表情の判定結果（なめらかにしたもの）
    faceMood: null,      // 今いちばん強い感情
    keywordMood: null,   // キーワードモードで選んだ気分
    genres: new Set(),
    lastPlaylistId: null,
    busy: false,
};

// ---------- 見た目 ----------

function setMoodColor(mood) {
    const color = MOODS[mood]?.color ?? '#1DB954';
    document.documentElement.style.setProperty('--mood', color);
}

function setHint(text) {
    $('create-hint').textContent = text;
}

function updateCreateButton() {
    let ready = false;
    if (state.tab === 'face') {
        ready = Boolean(state.faceMood);
        setHint(ready ? `「${MOODS[state.faceMood].label}」でプレイリストを作ります。` : 'カメラを起動して、顔を映してください。');
    } else {
        ready = state.genres.size > 0 || $('keywords').value.trim() !== '' || Boolean(state.keywordMood);
        setHint(ready ? '' : 'キーワード・ジャンル・気分のどれかを選んでください。');
    }
    $('create').disabled = !ready || state.busy;
}

// ---------- タブ・選択肢 ----------

document.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
        state.tab = tab.dataset.tab;
        document.querySelectorAll('.tab').forEach((t) => {
            const active = t === tab;
            t.classList.toggle('is-active', active);
            t.setAttribute('aria-selected', String(active));
        });
        document.querySelectorAll('.tab-panel').forEach((panel) => {
            panel.hidden = panel.dataset.panel !== state.tab;
        });
        setMoodColor(state.tab === 'face' ? state.faceMood : state.keywordMood);
        updateCreateButton();
    });
});

document.querySelectorAll('.segmented button').forEach((button) => {
    button.addEventListener('click', () => {
        state.direction = button.dataset.direction;
        document.querySelectorAll('.segmented button').forEach((b) => {
            const active = b === button;
            b.classList.toggle('is-active', active);
            b.setAttribute('aria-checked', String(active));
        });
    });
});

function makeChip(label, onToggle) {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'chip';
    chip.textContent = label;
    chip.addEventListener('click', () => onToggle(chip));
    return chip;
}

for (const [value, label] of Object.entries(CONFIG.genres)) {
    $('genre-chips').append(makeChip(label, (chip) => {
        if (state.genres.has(value)) {
            state.genres.delete(value);
        } else if (state.genres.size < 5) {
            state.genres.add(value);
        }
        chip.classList.toggle('is-active', state.genres.has(value));
        updateCreateButton();
    }));
}

for (const [value, mood] of Object.entries(MOODS)) {
    const chip = makeChip(mood.label, () => {
        state.keywordMood = state.keywordMood === value ? null : value;
        document.querySelectorAll('#mood-chips .chip').forEach((c) => c.classList.remove('is-active'));
        if (state.keywordMood) chip.classList.add('is-active');
        setMoodColor(state.keywordMood);
        updateCreateButton();
    });
    chip.style.setProperty('--chip-color', mood.color);
    $('mood-chips').append(chip);
}

$('keywords').addEventListener('input', updateCreateButton);

// ---------- カメラと表情の判定 ----------

function renderBars() {
    const list = $('bars');
    if (!list.children.length) {
        for (const [key, mood] of Object.entries(MOODS)) {
            const li = document.createElement('li');
            li.dataset.mood = key;
            li.style.setProperty('--bar-color', mood.color);
            li.innerHTML = '<span class="bar-name"></span><span class="bar"><span></span></span><span class="bar-value">0%</span>';
            li.querySelector('.bar-name').textContent = mood.label;
            list.append(li);
        }
    }
    for (const li of list.children) {
        const value = Math.round((state.scores?.[li.dataset.mood] ?? 0) * 100);
        li.querySelector('.bar > span').style.width = `${value}%`;
        li.querySelector('.bar-value').textContent = `${value}%`;
        li.classList.toggle('is-top', li.dataset.mood === state.faceMood);
    }
}

function showCameraStatus(text) {
    const status = $('camera-status');
    status.hidden = !text;
    status.textContent = text ?? '';
}

async function startCamera() {
    const button = $('camera-start');
    button.disabled = true;
    button.textContent = '準備中…';

    try {
        const faceapi = await import(FACE_API_URL);
        await faceapi.tf.setBackend('webgl').catch(() => faceapi.tf.setBackend('cpu'));
        await faceapi.tf.ready();
        await Promise.all([
            faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
            faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL),
        ]);

        const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: 'user' }, audio: false });
        const video = $('video');
        video.srcObject = stream;
        await video.play();
        $('camera-placeholder').hidden = true;
        renderBars();
        detectLoop(faceapi, video);
    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = 'もう一度試す';
        const denied = error?.name === 'NotAllowedError';
        showCameraStatus(denied
            ? 'カメラの使用が許可されませんでした。ブラウザのアドレスバー横のカメラアイコンから許可してください。'
            : 'カメラか表情認識の準備に失敗しました。インターネット接続を確認して、もう一度お試しください。');
    }
}

function detectLoop(faceapi, video) {
    const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 });

    const tick = async () => {
        const result = await faceapi.detectSingleFace(video, options).withFaceExpressions();
        if (result) {
            showCameraStatus(null);
            const next = {};
            for (const [expression, value] of Object.entries(result.expressions)) {
                const mood = EXPRESSION_TO_MOOD[expression];
                if (!mood) continue;
                const previous = state.scores?.[mood] ?? value;
                next[mood] = previous + (value - previous) * SMOOTHING;
            }
            state.scores = next;
            const top = Object.entries(next).sort((a, b) => b[1] - a[1])[0][0];
            if (top !== state.faceMood) {
                state.faceMood = top;
                $('mood-now').textContent = MOODS[top].label;
                if (state.tab === 'face') setMoodColor(top);
            }
            renderBars();
            updateCreateButton();
        } else {
            showCameraStatus('顔が見つかりません。カメラに顔を向けてください。');
        }
        setTimeout(tick, DETECT_INTERVAL);
    };
    tick();
}

$('camera-start').addEventListener('click', startCamera);

// ---------- 表紙画像を作る ----------

function shade(hex, amount) {
    const n = parseInt(hex.slice(1), 16);
    const clamp = (v) => Math.max(0, Math.min(255, v));
    const r = clamp((n >> 16) + amount), g = clamp(((n >> 8) & 255) + amount), b = clamp((n & 255) + amount);
    return `rgb(${r}, ${g}, ${b})`;
}

function drawCover(color, title, subtitle) {
    const size = 640;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');

    const gradient = ctx.createLinearGradient(0, 0, size, size);
    gradient.addColorStop(0, shade(color, 60));
    gradient.addColorStop(1, shade(color, -90));
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);

    // 波の模様
    ctx.globalAlpha = 0.18;
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = 3;
    for (let i = 0; i < 9; i++) {
        ctx.beginPath();
        for (let x = 0; x <= size; x += 8) {
            const y = 360 + i * 26 + Math.sin(x / 70 + i * 0.7) * (18 + i * 3);
            x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
        }
        ctx.stroke();
    }
    ctx.globalAlpha = 1;

    ctx.fillStyle = '#fff';
    ctx.font = '700 28px "Zen Kaku Gothic New", sans-serif';
    ctx.fillText('MOOD MUSIC', 48, 80);
    let fontSize = 96;
    ctx.font = `900 ${fontSize}px "Zen Kaku Gothic New", sans-serif`;
    while (ctx.measureText(title).width > size - 96 && fontSize > 36) {
        fontSize -= 4;
        ctx.font = `900 ${fontSize}px "Zen Kaku Gothic New", sans-serif`;
    }
    ctx.fillText(title, 48, 250);
    ctx.font = '500 28px "Zen Kaku Gothic New", sans-serif';
    ctx.fillText(subtitle, 48, 300);

    return canvas.toDataURL('image/jpeg', 0.85);
}

// ---------- プレイリストを作る ----------

function showResultState(name) {
    for (const id of ['result-empty', 'result-loading', 'result-body']) {
        $(id).hidden = id !== name;
    }
    $('result-error').hidden = true;
}

function showError(message) {
    $('result-error').textContent = message;
    $('result-error').hidden = false;
}

async function postJSON(url, body) {
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && data.login) {
        window.location.href = '/';
        throw new Error(data.error);
    }
    if (!response.ok) throw new Error(data.error || 'うまくいきませんでした。もう一度お試しください。');
    return data;
}

function setPlayerTrack(url) {
    // 1曲ずつ埋め込む（非公開プレイリストは埋め込みで表示できないため）
    const id = url?.split('/track/')[1]?.split('?')[0];
    if (id) $('player').src = `https://open.spotify.com/embed/track/${id}?utm_source=generator&theme=0`;
}

function renderResult(data, coverDataUrl, kindLabel) {
    $('result-cover').src = coverDataUrl;
    $('result-kind').textContent = kindLabel;
    $('result-title').textContent = data.playlist.name.replace(/^Mood Music｜/, '');
    $('result-open').href = data.playlist.url;
    $('play-message').textContent = '';

    const list = $('tracks');
    list.replaceChildren();
    data.tracks.forEach((track, index) => {
        const li = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'track';
        if (track.image) {
            const img = document.createElement('img');
            img.src = track.image;
            img.alt = '';
            button.append(img);
        }
        const text = document.createElement('span');
        const name = document.createElement('strong');
        name.textContent = track.name;
        const artist = document.createElement('small');
        artist.textContent = track.artists;
        text.append(name, artist);
        button.append(text);
        button.addEventListener('click', () => {
            setPlayerTrack(track.url);
            list.querySelectorAll('.track').forEach((b) => b.classList.remove('is-playing'));
            button.classList.add('is-playing');
        });
        if (index === 0) button.classList.add('is-playing');
        li.append(button);
        list.append(li);
    });
    setPlayerTrack(data.tracks[0]?.url);
    showResultState('result-body');
}

$('create').addEventListener('click', async () => {
    if (state.busy) return;
    state.busy = true;
    updateCreateButton();
    showResultState('result-loading');

    const today = new Date().toLocaleDateString('ja-JP', { month: 'long', day: 'numeric' });
    const common = {
        direction: state.direction,
        count: Number($('count').value),
        include_top: $('include-top').checked,
    };
    let body, coverTitle, kindLabel, color;

    if (state.tab === 'face') {
        const mood = state.faceMood;
        color = MOODS[mood].color;
        coverTitle = MOODS[mood].label;
        kindLabel = `表情から ・ ${state.direction === 'lift' ? '気分を切り替える' : '気分に寄り添う'}`;
        body = { ...common, mode: 'face', mood };
    } else {
        const keywords = $('keywords').value.trim();
        const genreLabels = [...state.genres].map((g) => CONFIG.genres[g]);
        color = MOODS[state.keywordMood]?.color ?? '#1DB954';
        coverTitle = keywords || genreLabels[0] || MOODS[state.keywordMood]?.label || 'Mix';
        kindLabel = 'キーワード・ジャンルから';
        body = { ...common, mode: 'keyword', keywords, genres: [...state.genres], mood: state.keywordMood };
    }

    const cover = drawCover(color, coverTitle, today);
    body.cover = cover.split(',')[1];

    try {
        const data = await postJSON('/api/playlist', body);
        state.lastPlaylistId = data.playlist.id;
        renderResult(data, cover, kindLabel);
        loadRecent();
    } catch (error) {
        showResultState(state.lastPlaylistId ? 'result-body' : 'result-empty');
        showError(error.message);
    } finally {
        state.busy = false;
        updateCreateButton();
    }
});

$('result-play').addEventListener('click', async () => {
    try {
        const data = await postJSON('/api/play', { playlist_id: state.lastPlaylistId });
        $('play-message').textContent = data.message;
    } catch (error) {
        $('play-message').textContent = error.message;
    }
});

// ---------- 最近作ったプレイリスト ----------

async function loadRecent() {
    try {
        const response = await fetch('/api/recent');
        if (!response.ok) return;
        const { playlists } = await response.json();
        const grid = $('recent');
        grid.replaceChildren();
        if (!playlists.length) {
            const p = document.createElement('p');
            p.className = 'hint';
            p.textContent = 'まだありません。';
            grid.append(p);
            return;
        }
        for (const item of playlists) {
            const a = document.createElement('a');
            a.className = 'recent-item';
            a.href = item.url;
            a.target = '_blank';
            a.rel = 'noopener';
            let img;
            if (item.image) {
                img = document.createElement('img');
                img.alt = '';
                img.src = item.image;
            } else {
                img = document.createElement('span');
                img.className = 'recent-placeholder';
            }
            const name = document.createElement('span');
            name.textContent = item.name.replace(/^Mood Music｜/, '');
            a.append(img, name);
            grid.append(a);
        }
    } catch (error) {
        console.error(error);
    }
}

setMoodColor(null);
updateCreateButton();
loadRecent();
