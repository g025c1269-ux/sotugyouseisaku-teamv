"""Bounded Ollama /api/chat and OpenAI-compatible /chat/completions client."""
from dataclasses import dataclass, replace
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import app_paths
from annual_ai_context import build_annual_ai_context, is_rule_recital


CONFIG_PATH = app_paths.resource_path('data', 'ollama_config.json')
COMMANDCODE_CONFIG_PATH = app_paths.resource_path('data', 'commandcode_config.json')
DEFAULT_COMMANDCODE_BASE_URL = 'https://api.commandcode.ai/provider/v1'
DEFAULT_COMMANDCODE_MODEL = 'deepseek/deepseek-v4.1-flash'
DEFAULT_OLLAMA_BASE_URL = 'http://localhost:11434'
MAX_RESPONSE_BYTES = 65536
ANNUAL_PROMPT = '''あなたは生態系ゲームの研究員「リーフ」。明るい相棒の口調で、今年の重要な変化を1〜2個選んで考察します。
「何が起きた？」→「なぜ起きた可能性がある？」→「この先どうなる可能性がある？」の3つのまとまりに分けて答えてください。
各まとまりの間は空行（\n\n）で区切り、必要に応じて見出し（例：【今年の変化】【原因の仮説】【今後の見通し】）や改行（\n）を使って読みやすく整理してください。
観測値を先に使い、参考ルールは今回の変化に当てはめます。原因は「〜かも」と仮説にし、繁殖・遺伝・集団構成など別の説明も考えます。未来は条件付きです。
草食と肉食・食物・環境のつながりを考えてください。不明な数値や出来事は作らず、材料がない点だけ不明と伝えます。partial=trueは観察した期間だけの話です。
200〜350文字を目安に、{"comment":"本文"}だけを返します。仕様の列挙、命令文の復唱、「因果は未検証」だけの結びは不要です。'''
ANNUAL_DATA_MARKER = '\n\n年間観測データ(JSON):\n'

# 推論型モデルは出力上限を思考トークンで使い切ることがある (Qwen 3.8 27B は
# 既定だと 4096 で finish_reason=length になり本文が空)。年間総括では推論量を
# 下げて、短い要約タスクで確実に本文まで到達させる。
OPENAI_REASONING_EFFORT = {
    'Qwen/Qwen3.8-27B': 'low',
}


class OllamaError(Exception):
    """Safe Japanese message suitable for the UI."""
    def __init__(self, message, raw_response=None, kind="generation_error"):
        super().__init__(message)
        self.raw_response = raw_response
        self.kind = kind


@dataclass(frozen=True)
class OllamaSettings:
    base_url: str = 'http://localhost:11434'
    model: str = 'qwen3:4b'
    timeout_seconds: float = 60
    num_predict: int = 256
    num_ctx: int = 4096
    num_thread: int = 4
    keep_alive: str = '2m'
    provider: str = 'ollama'
    api_key: str = ''

    def __post_init__(self):
        if self.provider not in ('ollama', 'openai'):
            raise ValueError('providerはollamaまたはopenaiを指定してね。')
        if not isinstance(self.api_key, str):
            raise ValueError('api_keyは文字列で指定してね。')
        parsed = urlsplit(self.base_url)
        host = parsed.hostname
        try:
            loopback = host == 'localhost' or ipaddress.ip_address(host or '').is_loopback
        except ValueError:
            loopback = False
        if self.provider == 'ollama':
            if (parsed.scheme not in ('http', 'https') or not loopback or parsed.username
                    or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
                raise ValueError('接続先はlocalhostまたはループバックIPを指定してね。')
        else:
            allowed_scheme = parsed.scheme == 'https' or (parsed.scheme == 'http' and loopback)
            if (not allowed_scheme or not host or parsed.username
                    or parsed.password or parsed.query or parsed.fragment):
                raise ValueError('外部APIの接続先はhttps://で指定してね。')
        # Validate the port now, rather than failing in the game loop.
        parsed.port
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError('モデル名を指定してね。')
        if not 1 <= self.timeout_seconds <= 180:
            raise ValueError('通信タイムアウトは1〜180秒にしてね。')
        for value, lower, upper in ((self.num_predict, 64, 512), (self.num_ctx, 2048, 8192), (self.num_thread, 1, 8)):
            if type(value) is not int or not lower <= value <= upper:
                raise ValueError('AIの生成設定の値域を確認してね。')
        if not isinstance(self.keep_alive, str) or not re.fullmatch(r'[0-9]+[sm]', self.keep_alive):
            raise ValueError('keep_aliveは2mなど秒・分で指定してね。')

    def resolved_api_key(self):
        return (self.api_key.strip()
                or os.environ.get('COMMAND_CODE_API_KEY', '').strip()
                or os.environ.get('OPENAI_API_KEY', '').strip())

    @classmethod
    def load(cls, path=None):
        target = Path(path) if path is not None else CONFIG_PATH
        try:
            return cls(**json.loads(target.read_text(encoding='utf-8')))
        except (OSError, ValueError, TypeError) as exc:
            raise OllamaError('AI設定を読み込めないよ。data/ollama_config.jsonを確認してね。') from exc


def _frozen_user_config_path(filename):
    """frozen (.exe) 実行時にユーザーデータ領域へ配置された設定ファイルがあれば返す。"""
    if not app_paths.is_frozen():
        return None
    user_dir = app_paths.user_data_dir()
    for candidate in (user_dir / 'data' / filename, user_dir / filename):
        if candidate.is_file():
            return candidate
    return None


def load_ai_settings():
    """Load Command Code config or env override if present, else local Ollama config."""
    if COMMANDCODE_CONFIG_PATH.exists():
        return OllamaSettings.load(COMMANDCODE_CONFIG_PATH)
    user_cc = _frozen_user_config_path('commandcode_config.json')
    if user_cc is not None:
        return OllamaSettings.load(user_cc)
    env_key = os.environ.get('COMMAND_CODE_API_KEY', '').strip()
    if env_key:
        base_url = os.environ.get('COMMAND_CODE_BASE_URL', '').strip() or DEFAULT_COMMANDCODE_BASE_URL
        model = os.environ.get('COMMAND_CODE_MODEL', '').strip() or DEFAULT_COMMANDCODE_MODEL
        return OllamaSettings(
            provider='openai',
            base_url=base_url,
            model=model,
            timeout_seconds=90,
            num_predict=512,
            api_key=env_key,
        )
    user_ollama = _frozen_user_config_path('ollama_config.json')
    if user_ollama is not None:
        return OllamaSettings.load(user_ollama)
    return OllamaSettings.load()


def settings_with_model(settings, model):
    """Return settings using the chosen model only for the cloud (openai) provider."""
    if not model or settings.provider != 'openai' or settings.model == model:
        return settings
    return replace(settings, model=model)


def settings_for_selection(settings, model=None, provider=None):
    """Apply the AI-mode selection (cloud model or local Ollama model).

    provider None keeps the loaded provider; 'openai' targets Command Code,
    'ollama' targets the local Ollama server. Missing pieces fall back to the
    defaults so either option works regardless of the saved config.
    """
    if not model:
        return settings
    provider = provider or settings.provider
    if provider == 'ollama':
        base_url = settings.base_url if settings.provider == 'ollama' else DEFAULT_OLLAMA_BASE_URL
        return replace(settings, provider='ollama', model=model, base_url=base_url)
    base_url = settings.base_url if settings.provider == 'openai' else DEFAULT_COMMANDCODE_BASE_URL
    return replace(settings, provider='openai', model=model, base_url=base_url)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaExplainer:
    def __init__(self, settings=None):
        self.settings = settings or load_ai_settings()

    def build_request(self, context):
        cfg = self.settings
        if context.get('target') != 'annual':
            raise OllamaError('AI解説は年間総括のみ対応しています。', kind='unsupported_target')
        minimum, maximum = 40, 2000
        # No explicit system: preserve the model's own SYSTEM/TEMPLATE.
        data = json.dumps(build_annual_ai_context(context), ensure_ascii=False,
                          allow_nan=False, separators=(',', ':'))
        messages = [{'role': 'user', 'content': ANNUAL_PROMPT + ANNUAL_DATA_MARKER + data}]
        if cfg.provider == 'openai':
            payload = {
                'model': cfg.model,
                'stream': False,
                'temperature': 0.4,
                'max_tokens': max(4096, cfg.num_predict * 8),
                'messages': messages,
                'response_format': {'type': 'json_object'},
            }
            effort = OPENAI_REASONING_EFFORT.get(cfg.model)
            if effort:
                payload['reasoning_effort'] = effort
            return payload
        payload = {
            'model': cfg.model, 'think': False, 'stream': False, 'keep_alive': cfg.keep_alive,
            'messages': messages,
            'format': {'type': 'object', 'properties': {'comment': {'type': 'string', 'minLength': minimum, 'maxLength': maximum}},
                       'required': ['comment'], 'additionalProperties': False},
            'options': {'num_predict': min(512, cfg.num_predict * 2), 'num_ctx': cfg.num_ctx,
                        'num_thread': cfg.num_thread, 'temperature': 0.4},
        }
        return payload

    def generate(self, context):
        started = time.monotonic()
        self.last_diagnostics = {
            'year': context.get('year'), 'target': context.get('target'),
            'model': self.settings.model,
            'started_at': datetime.now(timezone.utc).isoformat(),
            'timeout_seconds': self.settings.timeout_seconds,
            'success': False, 'error_kind': None, 'ollama': {}, 'repairs': [],
        }
        try:
            text = self._generate(context)
            self.last_diagnostics['success'] = True
            self.last_diagnostics['characters'] = len(text)
            return text
        except OllamaError as exc:
            self.last_diagnostics['error_kind'] = exc.kind
            raise
        except Exception:
            self.last_diagnostics['error_kind'] = 'internal_error'
            raise
        finally:
            self.last_diagnostics['finished_at'] = datetime.now(timezone.utc).isoformat()
            self.last_diagnostics['elapsed_seconds'] = round(time.monotonic() - started, 6)

    def _build_transport(self):
        cfg = self.settings
        if cfg.provider == 'openai':
            api_key = cfg.resolved_api_key()
            if urlsplit(cfg.base_url).scheme == 'https' and not api_key:
                raise OllamaError('APIキーが設定されていないよ。COMMAND_CODE_API_KEYを確認してね。', kind='auth_error')
            headers = {'Content-Type': 'application/json', 'User-Agent': 'EcosystemGame/1.0'}
            if api_key:
                headers['Authorization'] = f'Bearer {api_key}'
            return cfg.base_url.rstrip('/') + '/chat/completions', headers, build_opener(_NoRedirect())
        # Never send local observations through a system HTTP proxy or redirect.
        return cfg.base_url.rstrip('/') + '/api/chat', {'Content-Type': 'application/json'}, build_opener(ProxyHandler({}), _NoRedirect())

    def _extract_message_content(self, envelope):
        if self.settings.provider == 'openai':
            usage = envelope.get('usage')
            if isinstance(usage, dict):
                for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
                    value = usage.get(key)
                    if type(value) in (int, float) and 0 <= value < 1e20:
                        self.last_diagnostics['ollama'][key] = value
            if envelope.get('error'):
                raise OllamaError('AIが生成できなかったよ。モデルと設定を確認してね。')
            choices = envelope.get('choices')
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise ValueError('Invalid choices')
            choice = choices[0]
            if choice.get('finish_reason') == 'length':
                raise OllamaError('AIの返事が途中で終わったよ。もう一度更新してね。')
            return choice['message']['content']

        for key in ('total_duration', 'load_duration', 'prompt_eval_count', 'prompt_eval_duration',
                    'eval_count', 'eval_duration'):
            value = envelope.get(key)
            if type(value) in (int, float) and value >= 0 and value < 1e20:
                self.last_diagnostics['ollama'][key] = value
        if envelope.get('error'):
            raise OllamaError('Ollamaが生成できなかったよ。モデルと設定を確認してね。')
        if envelope.get('done') is not True:
            raise OllamaError('AIの返事が途中で終わったよ。もう一度更新してね。')
        return envelope['message']['content']

    def _generate(self, context):
        cfg = self.settings
        minimum, maximum = 40, 2000
        payload = self.build_request(context)
        url, headers, opener = self._build_transport()
        request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                          headers=headers, method='POST')
        raw = b''
        max_bytes = 524288 if cfg.provider == 'openai' else MAX_RESPONSE_BYTES
        try:
            with opener.open(request, timeout=cfg.timeout_seconds) as response:
                raw = response.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise OllamaError('AIの返事が長すぎたよ。もう一度更新してね。')
            envelope = json.loads(raw)
            if not isinstance(envelope, dict):
                raise ValueError('Invalid envelope')
            content = self._parse_comment(self._extract_message_content(envelope))
            if not isinstance(content, dict) or set(content) != {'comment'}:
                raise ValueError('Invalid content')
            text = content['comment']
            if not isinstance(text, str):
                raise ValueError('Invalid comment')
            text = text.replace('\r\n', '\n').replace('\r', '\n')
            text = '\n'.join(re.sub(r'[^\S\n]+', ' ', line).strip() for line in text.split('\n'))
            text = re.sub(r'\n{3,}', '\n\n', text).strip()
            if (not minimum <= len(text) <= maximum or not re.search(r'[ぁ-んァ-ン一-龯]', text)
                    or '<' in text or '>' in text or any(ord(c) < 32 and c != '\n' for c in text)):
                raise ValueError('Invalid comment')
            if ('草食' not in text or '肉食' not in text):
                raise ValueError('Both species must be mentioned')
            if self._is_instruction_echo(text):
                raise OllamaError('年間データの考察ではなく指示の説明が返ったため、通常解説に切り替えるね。',
                                  raw.decode('utf-8', errors='replace'), kind='instruction_echo')
            if is_rule_recital(text):
                raise OllamaError('観測結果に触れず仕様説明だけが返ったため、通常解説に切り替えるね。',
                                  raw.decode('utf-8', errors='replace'), kind='rule_recital')
            return text
        except HTTPError as exc:
            err_body = ''
            try:
                err_body = exc.read(MAX_RESPONSE_BYTES).decode('utf-8', errors='replace')
            except Exception:
                pass
            raw_err = f'HTTP {exc.code}: {err_body}'.strip()
            if cfg.provider == 'openai':
                print(f'[AIエラー] {raw_err[:300]}')
            if exc.code in (401, 403):
                raise OllamaError('APIキーが無効または未設定だよ。設定を確認してね。', raw_err, kind='auth_error') from exc
            if exc.code == 404:
                msg = ('モデルが見つからないよ。設定したモデル名を確認してね。'
                       if cfg.provider == 'openai'
                       else 'モデルが見つからないよ。ollama listで設定したモデルを確認してね。')
                raise OllamaError(msg, raw_err, kind='model_not_found') from exc
            if exc.code == 429:
                raise OllamaError('APIの利用制限に達したよ。少し時間をおいてね。', raw_err, kind='http_error') from exc
            msg = ('AIサーバーが応答できないよ。設定や接続を確認してね。'
                   if cfg.provider == 'openai'
                   else 'Ollamaが応答できないよ。起動状態やバージョンを確認してね。')
            raise OllamaError(msg, raw_err, kind='http_error') from exc
        except (socket.timeout, TimeoutError) as exc:
            raise OllamaError('AIの返事が時間切れだよ。通常解説に切り替えるね。', kind='timeout') from exc
        except URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise OllamaError('AIの返事が時間切れだよ。通常解説に切り替えるね。', kind='timeout') from exc
            msg = ('AIサーバーにつながらないよ。ネット接続やURLを確認してね。'
                   if cfg.provider == 'openai'
                   else 'Ollamaにつながらないよ。Ollamaを起動してね。')
            raise OllamaError(msg, kind='connection_error') from exc
        except (ValueError, KeyError, TypeError, UnicodeError, OSError, HTTPException) as exc:
            raise OllamaError('AIの返事を使えなかったよ。ルール解説を表示するね。', raw.decode('utf-8', errors='replace'), kind='response_format') from exc


    def _parse_comment(self, source):
        """Repair only whole JSON fences and commas outside quoted strings."""
        if not isinstance(source, str):
            raise ValueError('Invalid content type')
        source = source.strip()
        fence = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', source, re.S | re.I)
        if fence:
            source = fence.group(1).strip()
            self.last_diagnostics['repairs'].append('json_fence')
        repaired = re.sub(r'"(?:\\.|[^"\\])*"|,\s*(?=[}\]])',
                          lambda m: m.group() if m.group().startswith('"') else '', source)
        if repaired != source:
            self.last_diagnostics['repairs'].append('trailing_comma')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate JSON key')
                result[key] = value
            return result
        return json.loads(repaired, object_pairs_hook=unique)


    @staticmethod
    def _is_instruction_echo(text):
        """Reject explicit output/procedure instructions, not ordinary advice.

        Deliberately narrow: facts, hypotheses, 'ください', or shared trait words
        alone are not evidence of an echo. This is not a factuality verifier.
        """
        patterns = (
            r'(?:Python|パイソン).{0,25}(?:確定|計算).{0,30}(?:使って|用いて|参照して|使用して)ください',
            r'(?:comment|JSON).{0,30}(?:返して|出力して|返します|出力します|キーだけ)',
            r'(?:回答|解説|文章)(?:では|は).{0,20}(?:観測|仮説|展望).{0,30}(?:含め|順に|説明|書いて|まとめ)',
            r'(?:システムプロンプト|systemプロンプト|命令文|指示や書き方).{0,30}(?:説明|従|言い換え|復唱)',
            r'(?:仲間の増減|平均形質の変化).{0,50}(?:つなげて|順に|優先して).{0,12}(?:話して|述べて|説明して|話しています)',
            r'(?:草食|肉食).{0,20}(?:両方|それぞれ).{0,20}(?:触れ|言及|説明).{0,12}(?:ください|します|しています)',
        )
        return any(re.search(pattern, sentence, re.I)
                   for sentence in re.split(r'[。！？\n]', text) for pattern in patterns)
