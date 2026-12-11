"""Tests for OpenAI-compatible (Command Code Provider API) support without real network."""
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import explanation_settings
import ollama_explainer
from ollama_explainer import (
    DEFAULT_COMMANDCODE_BASE_URL,
    DEFAULT_COMMANDCODE_MODEL,
    DEFAULT_OLLAMA_BASE_URL,
    OllamaError,
    OllamaExplainer,
    OllamaSettings,
    load_ai_settings,
    settings_for_selection,
)


COMMENT = '草食たちも肉食組も数を保ったね。食べ物と消費の釣り合いが関係したのかも。来年も両方の群れを見守ろう！'


def _mock_response(payload):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    cm = unittest.mock.MagicMock()
    cm.__enter__.return_value.read.return_value = body
    return cm


class CommandCodeSettingsTests(unittest.TestCase):
    def test_openai_settings_validation_and_key_resolution(self):
        cfg = OllamaSettings(provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL, model=DEFAULT_COMMANDCODE_MODEL)
        self.assertEqual(cfg.provider, 'openai')
        with self.assertRaises(ValueError):
            OllamaSettings(provider='openai', base_url='http://api.example.com/v1')
        with self.assertRaises(ValueError):
            OllamaSettings(provider='invalid')
        with patch.dict(os.environ, {'COMMAND_CODE_API_KEY': 'env-key', 'OPENAI_API_KEY': 'oai-key'}, clear=False):
            self.assertEqual(cfg.resolved_api_key(), 'env-key')
            explicit = OllamaSettings(provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL, api_key='cfg-key')
            self.assertEqual(explicit.resolved_api_key(), 'cfg-key')

    def test_settings_for_selection_switches_cloud_and_local(self):
        cloud = OllamaSettings(provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL,
                               model='deepseek/deepseek-v4.1-flash', api_key='k')
        local = settings_for_selection(cloud, 'qwen3:4b', 'ollama')
        self.assertEqual((local.provider, local.model, local.base_url),
                         ('ollama', 'qwen3:4b', DEFAULT_OLLAMA_BASE_URL))
        switched = settings_for_selection(OllamaSettings(model='ecosystem-leaf:latest'),
                                          'Qwen/Qwen3.8-27B', 'openai')
        self.assertEqual((switched.provider, switched.model, switched.base_url),
                         ('openai', 'Qwen/Qwen3.8-27B', DEFAULT_COMMANDCODE_BASE_URL))
        # no selection keeps the loaded settings
        same = OllamaSettings()
        self.assertIs(settings_for_selection(same), same)

    def test_load_ai_settings_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / 'commandcode_config.json'
            with patch.object(ollama_explainer, 'COMMANDCODE_CONFIG_PATH', cfg_path):
                with patch.dict(os.environ, {'COMMAND_CODE_API_KEY': ''}, clear=False):
                    self.assertEqual(load_ai_settings().provider, 'ollama')
                with patch.dict(os.environ, {'COMMAND_CODE_API_KEY': 'cc-secret', 'COMMAND_CODE_MODEL': 'commandcode/glm-5.3-flash'}, clear=False):
                    env_cfg = load_ai_settings()
                    self.assertEqual(env_cfg.provider, 'openai')
                    self.assertEqual(env_cfg.model, 'commandcode/glm-5.3-flash')
                    self.assertEqual(env_cfg.resolved_api_key(), 'cc-secret')
                cfg_path.write_text(json.dumps({
                    'provider': 'openai',
                    'base_url': DEFAULT_COMMANDCODE_BASE_URL,
                    'model': 'commandcode/qwen3.8-max',
                    'api_key': 'file-key',
                }), encoding='utf-8')
                file_cfg = load_ai_settings()
                self.assertEqual(file_cfg.model, 'commandcode/qwen3.8-max')
                self.assertEqual(file_cfg.resolved_api_key(), 'file-key')


class CommandCodeClientTests(unittest.TestCase):
    def setUp(self):
        self.cfg = OllamaSettings(
            provider='openai',
            base_url=DEFAULT_COMMANDCODE_BASE_URL,
            model=DEFAULT_COMMANDCODE_MODEL,
            api_key='test-key',
            num_predict=512,
        )
        self.client = OllamaExplainer(self.cfg)
        self.context = {'target': 'annual', 'year': 1, 'snapshot': {'step': 2}}

    def test_generate_sends_openai_payload_and_parses_response(self):
        content = json.dumps({'change': COMMENT, 'cause': COMMENT,
                              'outlook': '来年も両方の群れの変化を見守っていこうね。'}, ensure_ascii=False)
        envelope = {
            'choices': [{'message': {'role': 'assistant', 'content': f'```json\n{content}\n```'}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 120, 'completion_tokens': 80, 'total_tokens': 200},
        }
        with patch('ollama_explainer.build_opener') as build:
            build.return_value.open.return_value = _mock_response(envelope)
            text = self.client.generate(self.context)
        self.assertIn(COMMENT, text)
        self.assertIn('【今年の変化】', text)
        req = build.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, 'https://api.commandcode.ai/provider/v1/chat/completions')
        self.assertEqual(req.get_header('Authorization'), 'Bearer test-key')
        sent = json.loads(req.data.decode('utf-8'))
        self.assertEqual(sent['model'], DEFAULT_COMMANDCODE_MODEL)
        self.assertEqual(sent['response_format'], {'type': 'json_object'})
        self.assertEqual(self.client.last_diagnostics['ollama']['total_tokens'], 200)

    def test_missing_api_key_and_http_errors(self):
        no_key_client = OllamaExplainer(OllamaSettings(provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL, model=DEFAULT_COMMANDCODE_MODEL))
        with patch.dict(os.environ, {'COMMAND_CODE_API_KEY': '', 'OPENAI_API_KEY': ''}, clear=False):
            with self.assertRaises(OllamaError) as caught:
                no_key_client.generate(self.context)
            self.assertEqual(caught.exception.kind, 'auth_error')

        for code, kind in ((401, 'auth_error'), (404, 'model_not_found'), (429, 'http_error')):
            with patch('ollama_explainer.build_opener') as build:
                build.return_value.open.side_effect = HTTPError(DEFAULT_COMMANDCODE_BASE_URL, code, 'err', {}, BytesIO())
                with self.assertRaises(OllamaError) as caught:
                    self.client.generate(self.context)
                self.assertEqual(caught.exception.kind, kind)

    def test_qwen_uses_lower_reasoning_effort(self):
        qwen = OllamaExplainer(OllamaSettings(
            provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL,
            model='Qwen/Qwen3.8-27B', api_key='k'))
        self.assertEqual(qwen.build_request(self.context)['reasoning_effort'], 'low')
        self.assertNotIn('reasoning_effort', self.client.build_request(self.context))

    def test_truncated_length_finish_reason_raises(self):
        envelope = {
            'choices': [{'message': {'content': '{"comment": "途中"}'}, 'finish_reason': 'length'}],
        }
        with patch('ollama_explainer.build_opener') as build:
            build.return_value.open.return_value = _mock_response(envelope)
            with self.assertRaisesRegex(OllamaError, '途中で終わった'):
                self.client.generate(self.context)


    def test_newlines_are_preserved_in_client_and_wrapped_in_panel(self):
        multiline = '草食は減少したよ。\n肉食とのバランスに注目だね。'
        content = json.dumps({'change': multiline,
                              'cause': '気温が下がったことで消耗が増えたのかもしれないね。',
                              'outlook': '来年も両方の群れの変化を見守っていこうね。'}, ensure_ascii=False)
        envelope = {
            'choices': [{'message': {'content': content}, 'finish_reason': 'stop'}],
        }
        with patch('ollama_explainer.build_opener') as build:
            build.return_value.open.return_value = _mock_response(envelope)
            text = self.client.generate(self.context)
        self.assertIn('【今年の変化】\n\n' + multiline, text)

        import pygame
        from navigator_panel import NavigatorPanel
        pygame.init()
        try:
            panel = NavigatorPanel((640, 0, 400, 640), ai_enabled=True)
            lines = panel._wrap(text, panel.small, 300)
            self.assertIn('', lines)                      # 見出し前後の空行が保たれる
            self.assertTrue(any('【今年の変化】' in l for l in lines))
            self.assertTrue(any('【今後の見通し】' in l for l in lines))
        finally:
            pygame.quit()


class CommandCodeProbeTests(unittest.TestCase):
    def test_check_ollama_with_openai_provider(self):
        cfg = OllamaSettings(provider='openai', base_url=DEFAULT_COMMANDCODE_BASE_URL, model=DEFAULT_COMMANDCODE_MODEL, api_key='k')
        with patch('ollama_explainer.load_ai_settings', return_value=cfg):
            with patch('urllib.request.build_opener') as build:
                build.return_value.open.return_value = _mock_response({'data': [{'id': DEFAULT_COMMANDCODE_MODEL}]})
                ready, msg = explanation_settings.check_ollama()
                self.assertTrue(ready)
                self.assertIn(DEFAULT_COMMANDCODE_MODEL, msg)
                req = build.return_value.open.call_args.args[0]
                self.assertEqual(req.full_url, 'https://api.commandcode.ai/provider/v1/models')
                self.assertEqual(req.get_header('Authorization'), 'Bearer k')

            with patch('urllib.request.build_opener') as build:
                build.return_value.open.return_value = _mock_response({'data': [{'id': 'other-model'}]})
                ready, msg = explanation_settings.check_ollama()
                self.assertFalse(ready)
                self.assertIn('利用できません', msg)


if __name__ == '__main__':
    unittest.main()
