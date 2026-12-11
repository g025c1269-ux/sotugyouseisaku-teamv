"""Explanation selector in unused settings margins; local checks run off-thread."""
import json
from queue import Empty, Queue
from threading import Thread

import pygame


INSTALL_NOTICE = 'AI解説を利用するには、OllamaのインストールとローカルAIモデル『qwen3:4b』のダウンロードが必要です。'
GUIDE = (INSTALL_NOTICE, 'Ollama公式サイト：', 'https://ollama.com/download',
         'モデルの導入コマンド：', 'ollama pull qwen3:4b',
         '初回ダウンロードにはインターネット接続が必要です。',
         'AI生成時はPCのメモリ・CPUなどを使用するため、動作が重くなる場合があります。',
         'モデル導入後は基本的にローカルでAI解説を実行できます。')
CLOUD_GUIDE = (
    'AI解説は外部API（Command Code等）を利用するように設定されています。',
    'APIキーは環境変数 COMMAND_CODE_API_KEY または data/commandcode_config.json で設定できます。',
    '利用にはインターネット接続が必要です。',
)

# AI解説で選べるモデル（表示名, モデルID, provider）。provider='openai'はCommand Code、'ollama'はローカル。
AI_MODEL_OPTIONS = (
    ('Qwen 3.8 27B', 'Qwen/Qwen3.8-27B', 'openai'),
    ('DeepSeek V4.1 Flash\n(latest)', 'deepseek/deepseek-v4.1-flash', 'openai'),
    ('ローカルLLM\n(qwen3:4b)', 'qwen3:4b', 'ollama'),
)
DEFAULT_AI_MODEL = 'deepseek/deepseek-v4.1-flash'
DEFAULT_AI_PROVIDER = 'openai'


def _check_openai_api(cfg):
    from ollama_explainer import _NoRedirect, MAX_RESPONSE_BYTES
    from urllib.parse import urlsplit
    from urllib.request import Request, build_opener
    from urllib.error import URLError, HTTPError
    import socket
    api_key = cfg.resolved_api_key()
    if urlsplit(cfg.base_url).scheme == 'https' and not api_key:
        return False, 'APIキー(COMMAND_CODE_API_KEY)が設定されていません。'
    headers = {'User-Agent': 'EcosystemGame/1.0'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    req = Request(cfg.base_url.rstrip('/') + '/models', headers=headers, method='GET')
    opener = build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=5) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            return False, 'AIサーバーの応答を確認できませんでした。'
        data = json.loads(raw).get('data')
        if not isinstance(data, list):
            return False, 'AIサーバーのモデル一覧を確認できませんでした。'
        model_ids = [m.get('id') for m in data if isinstance(m, dict) and m.get('id')]
        if cfg.model in model_ids:
            return True, f'AI解説を利用できます（{cfg.model}）。'
        if model_ids:
            print('利用可能なモデル一覧:', ', '.join(model_ids))
            sample = ', '.join(model_ids[:2])
            return False, f'モデル {cfg.model} が利用できません。例: {sample}'
        return False, f'モデル {cfg.model} が利用できません。'
    except (socket.timeout, TimeoutError):
        return False, 'AIサーバーの確認が時間切れになりました。'
    except HTTPError as exc:
        if exc.code in (401, 403):
            return False, 'APIキーが無効です。設定を確認してください。'
        return False, 'AIサーバーの応答を確認できませんでした。'
    except URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            return False, 'AIサーバーの確認が時間切れになりました。'
        return False, 'AIサーバーに接続できません。'
    except Exception:
        return False, 'AIの接続設定・応答を確認できませんでした。'


def check_ollama(model=None, provider=None):
    # Import/load AI settings only after the player explicitly selects AI.
    from ollama_explainer import load_ai_settings, settings_for_selection, _NoRedirect, MAX_RESPONSE_BYTES
    from urllib.request import ProxyHandler, build_opener
    from urllib.error import URLError, HTTPError
    import socket
    try:
        cfg = settings_for_selection(load_ai_settings(), model, provider)
    except Exception:
        return False, 'AIの接続設定・応答を確認できませんでした。'
    if cfg.provider == 'openai':
        return _check_openai_api(cfg)
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        with opener.open(cfg.base_url.rstrip('/') + '/api/tags', timeout=3) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            return False, 'Ollamaの応答を確認できませんでした。'
        models = json.loads(raw)['models']
        if any(cfg.model in (m.get('name'), m.get('model')) for m in models):
            return True, 'AI解説を利用できます。'
        return False, f'{cfg.model}がインストールされていません。'
    except (socket.timeout, TimeoutError):
        return False, 'Ollamaの確認が時間切れになりました。'
    except HTTPError:
        return False, 'Ollamaの応答を確認できませんでした。'
    except URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            return False, 'Ollamaの確認が時間切れになりました。'
        return False, 'Ollamaが起動していません。'
    except Exception:
        return False, 'AIの接続設定・応答を確認できませんでした。'


class ExplanationSettings:
    def __init__(self, font_factory, checker=None):
        self.mode = 'rule'
        self.font = font_factory(14)
        self.small = font_factory(12)
        self.heading = font_factory(18)
        self.radios = {'rule': pygame.Rect(14, 151, 160, 62), 'ai': pygame.Rect(14, 226, 160, 68)}
        self.model = DEFAULT_AI_MODEL
        self.provider = DEFAULT_AI_PROVIDER
        self.model_options = AI_MODEL_OPTIONS
        self.model_rects = {mid: pygame.Rect(18, 316 + i * 40, 152, 36)
                            for i, (_, mid, _) in enumerate(self.model_options)}
        self.retry_rect = pygame.Rect(18, 438, 150, 28)
        self.checker = checker or (lambda: check_ollama(self.model, self.provider))
        self.results = Queue(maxsize=1)
        self.busy = False
        self.ready = False
        self.message = ''
        self.layouts = []

    def select(self, mode):
        if mode != self.mode:
            self.mode = mode
            if mode == 'ai':
                self.check()

    def set_model(self, model, provider=None):
        provider = provider or self.provider
        if model == self.model and provider == self.provider:
            return
        self.model = model
        self.provider = provider
        if self.mode == 'ai':
            self.ready = False
            self.check()

    def check(self):
        if self.mode != 'ai' or self.busy:
            return
        self.busy, self.ready = True, False
        self.message = 'Ollamaを確認中...'
        checker, results = self.checker, self.results
        def worker():
            try:
                result = checker()
            except Exception:
                result = (False, 'Ollamaの確認に失敗しました。')
            results.put(result)
        Thread(target=worker, daemon=True, name='ollama-availability').start()

    def poll(self):
        try:
            self.ready, self.message = self.results.get_nowait()
        except Empty:
            return
        self.busy = False

    def can_start(self):
        self.poll()
        return self.mode == 'rule' or (self.ready and not self.busy)

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for mode, rect in self.radios.items():
                if rect.collidepoint(event.pos):
                    self.select(mode)
                    return True
            if self.mode == 'ai':
                for label, model, provider in self.model_options:
                    if self.model_rects[model].collidepoint(event.pos):
                        self.set_model(model, provider)
                        return True
                if self.retry_rect.collidepoint(event.pos):
                    self.check()
                    return True
        return False

    @staticmethod
    def _wrap(text, font, width):
        lines, line = [], ''
        for ch in text:
            if ch == '\n':
                lines.append(line)
                line = ''
                continue
            if line and font.size(line + ch)[0] > width:
                lines.append(line)
                line = ch
            else:
                line += ch
        if line:
            lines.append(line)
        return lines

    def _paragraph(self, screen, text, font, x, y, width, color):
        lines = self._wrap(text, font, width)
        height = font.get_linesize() + 3
        self.layouts.append((text, pygame.Rect(x, y, width, len(lines) * height)))
        for line in lines:
            screen.blit(font.render(line, True, color), (x, y))
            y += height
        return y

    def draw(self, screen, focus=None):
        self.poll()
        self.layouts = []
        pygame.draw.rect(screen, (12, 29, 23), (10, 104, 168, 450), border_radius=8)
        screen.blit(self.heading.render('解説方式', True, (234, 244, 226)), (20, 112))
        for mode, label in (('rule', '通常解説（AIなし）'), ('ai', 'AI解説\n（LLM）')):
            rect = self.radios[mode]
            pygame.draw.rect(screen, (16, 36, 27), rect, border_radius=8)
            pygame.draw.rect(screen, (152, 197, 123) if self.mode == mode else (44, 76, 52), rect, 2, border_radius=8)
            if focus == ('explanation', mode):
                pygame.draw.rect(screen, (234, 244, 226), rect, 1, border_radius=8)
            center = (rect.x + 13, rect.y + 17)
            pygame.draw.circle(screen, (152, 197, 123), center, 6, 1)
            if self.mode == mode:
                pygame.draw.circle(screen, (152, 197, 123), center, 3)
            self._paragraph(screen, label, self.font, rect.x + 26, rect.y + 9, rect.width - 30, (234, 244, 226))
        if self.mode == 'rule':
            self._paragraph(screen, 'Ollama不要。ネット接続なしで使えます。', self.font, 18, 316, 150, (153, 177, 155))
            return
        screen.blit(self.small.render('使うモデル', True, (163, 204, 131)), (18, 300))
        for label, model, _ in self.model_options:
            rect = self.model_rects[model]
            pygame.draw.rect(screen, (16, 36, 27), rect, border_radius=6)
            pygame.draw.rect(screen, (152, 197, 123) if self.model == model else (44, 76, 52), rect, 2, border_radius=6)
            if focus == ('model', model):
                pygame.draw.rect(screen, (234, 244, 226), rect, 1, border_radius=6)
            center = (rect.x + 11, rect.y + 13)
            pygame.draw.circle(screen, (152, 197, 123), center, 5, 1)
            if self.model == model:
                pygame.draw.circle(screen, (152, 197, 123), center, 2)
            self._paragraph(screen, label, self.small, rect.x + 24, rect.y + 5, rect.width - 28, (234, 244, 226))
        pygame.draw.rect(screen, (22, 49, 33), self.retry_rect, border_radius=6)
        screen.blit(self.font.render('確認中...' if self.busy else '接続を再確認', True, (234, 244, 226)), (28, 445))
        y = self._paragraph(screen, self.message, self.font, 18, 472, 150, (163, 204, 131) if self.ready else (240, 180, 120))
        if not self.ready:
            self._paragraph(screen, '通常解説を選ぶと、そのまま開始できます。', self.font, 18, y + 10, 150, (153, 177, 155))
        y = 106
        pygame.draw.rect(screen, (12, 29, 23), (821, 100, 173, 410), border_radius=8)
        guide_lines = GUIDE if self.provider == 'ollama' else CLOUD_GUIDE
        for text in guide_lines:
            y = self._paragraph(screen, text, self.small, 829, y, 157, (183, 202, 178)) + 5
