"""Contratto del trasporto: provider standard e replay opaco preservato."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('proxy', Path(__file__).resolve().parents[1] / 'proxy/logging_proxy.py')
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)

class Transport(unittest.TestCase):
    def test_openai_standard_and_reasoning_round_trip(self):
        details = [{'type': 'reasoning.encrypted', 'data': 'opaque-dry-test', 'format': 'openai-responses-v1', 'id': 'rs_dry', 'index': 0}]
        body = proxy._pin_transport({'model': 'openai/gpt-6.3-astra', 'reasoning_effort': 'high', 'messages': [{'role': 'assistant', 'reasoning_details': details}]})
        self.assertEqual(body['provider']['order'], ['openai'])
        self.assertEqual(body['provider']['ignore'], ['openai/fast'])
        self.assertFalse(body['provider']['allow_fallbacks'])
        self.assertEqual(body['reasoning'], {'effort': 'high'})
        self.assertNotIn('reasoning_effort', body)
        self.assertNotIn('temperature', body)
        self.assertEqual(body['messages'][0]['reasoning_details'], details)

if __name__ == '__main__':
    unittest.main()
