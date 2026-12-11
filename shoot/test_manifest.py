from unittest import TestCase

from .manifest import MAX_BYTES, MAX_FRAMES, ManifestError, parse_manifest


class ManifestContractTests(TestCase):
    def test_csv_and_json_share_the_same_adapter_contract(self):
        expected = [{'id': 'cam_9', 'time_ms': 123}, {'id': 'cam-10', 'time_ms': None}]
        self.assertEqual(parse_manifest(b'id,time_ms\r\ncam_9,123\r\ncam-10,\r\n', 'csv'), expected)
        self.assertEqual(parse_manifest(b'[{"id":"cam_9","time_ms":123},{"id":"cam-10","time_ms":null}]', 'json'), expected)
        self.assertEqual(parse_manifest(b'id,time_ms\n', 'csv'), [])
        self.assertEqual(parse_manifest(b'[]', 'json'), [])

    def test_optional_lowercase_photo_sha256_is_opaque_metadata(self):
        expected = [{'id': 'frame-1', 'time_ms': 10, 'sha256': 'a' * 64},
                    {'id': 'frame-2', 'time_ms': None}]
        self.assertEqual(parse_manifest(b'[{"id":"frame-1","time_ms":10,"sha256":"'
                                         + b'a' * 64 + b'"},{"id":"frame-2"}]', 'json'), expected)
        for content in (b'[{"id":"frame-1","sha256":"A' + b'A' * 63 + b'"}]',
                        b'[{"id":"frame-1","sha256":"abc"}]',
                        b'[{"id":"frame-1","sha256":64}]'):
            with self.subTest(content=content[:60]), self.assertRaises(ManifestError):
                parse_manifest(content, 'json')

    def test_size_field_and_row_limits(self):
        for content, fmt in [
            (b'x' * (MAX_BYTES + 1), 'csv'), (b'id,time_ms\n' + b''.join(f'x{i},1\n'.encode() for i in range(MAX_FRAMES + 1)), 'csv'),
            (b'[[[[\xff', 'json'), (b'{"id":"x","time_ms":1}', 'json'),
            (b'id,time_ms\nx,1.0\n', 'csv'), (b'id,time_ms\nx,9999999999999999999\n', 'csv'),
            (b'[{"id":"x","time_ms":"1"}]', 'json'), (b'[{"id":"x","time_ms":-1}]', 'json'),
            (b'id,time_ms\nx\n', 'csv'), (b'[]', 'exe'),
            (b'[{"id":"x","time_ms":1,"sha256":"not-lowercase"}]', 'json'),
        ]:
            with self.subTest(content=content[:50], fmt=fmt), self.assertRaises(ManifestError):
                parse_manifest(content, fmt)
