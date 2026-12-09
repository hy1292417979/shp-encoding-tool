import struct
import tempfile
import unittest
from pathlib import Path
from converter import ConversionError, convert_dbf, convert_shapefile, detect_shapefile_encoding


def fixture(value, size=8, encoding='gbk', kind=b'C'):
    header = bytearray(65)
    header[0] = 3
    struct.pack_into('<IHH', header, 4, 1, 65, size+1)
    header[32:36] = b'name'
    header[43] = kind[0]
    header[48] = size
    header[64] = 13
    return bytes(header) + b' ' + value.encode(encoding).ljust(size, b' ') + b'\x1a'


class Tests(unittest.TestCase):
    def make_shapefile(self, root, stem, text, encoding, cpg=None):
        (root / (stem + '.shp')).write_bytes(b'\0' * 100)
        (root / (stem + '.shx')).write_bytes(b'\0' * 108)
        (root / (stem + '.dbf')).write_bytes(fixture(text, 32, encoding))
        if cpg is not None:
            (root / (stem + '.cpg')).write_text(cpg, encoding='ascii')

    def test_expand_and_roundtrip(self):
        raw = fixture('中文', 4)
        out, count, expanded = convert_dbf(raw, 'gbk', 'utf-8')
        self.assertEqual((count, expanded, out[48]), (1, 1, 6))
        back, _, _ = convert_dbf(out, 'utf-8', 'gbk')
        self.assertEqual(back[66:-1].rstrip().decode('gbk'), '中文')

    def test_unrepresentable(self):
        with self.assertRaises(ConversionError):
            convert_dbf(fixture('😀', encoding='utf-8'), 'utf-8', 'gbk')

    def test_overflow(self):
        with self.assertRaises(ConversionError):
            convert_dbf(fixture('中'*100, 200), 'gbk', 'utf-8')

    def test_invalid_source(self):
        with self.assertRaises(ConversionError):
            convert_dbf(fixture('中文'), 'utf-8', 'gbk')

    def test_numeric_untouched(self):
        raw = fixture('123.40', kind=b'N')
        self.assertEqual(convert_dbf(raw, 'gbk', 'utf-8')[0], raw)

    def test_truncation_rejected(self):
        with self.assertRaises(ConversionError):
            convert_dbf(fixture('中文')[:-3], 'gbk', 'utf-8')

    def test_auto_detects_gbk_and_utf8(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_shapefile(root, 'gbk_data', '中文', 'gbk')
            self.make_shapefile(root, 'utf8_data', '中文', 'utf-8')
            self.assertEqual(detect_shapefile_encoding(root / 'gbk_data.shp')[:2], ('gbk', 'GBK'))
            self.assertEqual(detect_shapefile_encoding(root / 'utf8_data.shp')[:2], ('utf-8', 'UTF-8'))

    def test_cpg_declaration_is_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_shapefile(root, 'declared', '中文', 'gbk', '936')
            self.assertEqual(detect_shapefile_encoding(root / 'declared.shp')[:2], ('gbk', 'GBK'))
            (root / 'declared.cpg').write_text('UTF-8', encoding='ascii')
            with self.assertRaises(ConversionError):
                detect_shapefile_encoding(root / 'declared.shp')

    def test_auto_rejects_ascii_ambiguity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_shapefile(root, 'ascii_data', 'plain', 'ascii')
            with self.assertRaisesRegex(ConversionError, 'ASCII'):
                detect_shapefile_encoding(root / 'ascii_data.shp')

    def test_shapefile_conversion_preserves_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_shapefile(root, 'sample', '中文', 'gbk')
            original_shp = (root / 'sample.shp').read_bytes()
            output, count, expanded = convert_shapefile(root / 'sample.shp', 'gbk', 'utf-8')
            self.assertEqual((count, expanded), (1, 0))
            self.assertEqual((output / 'sample.shp').read_bytes(), original_shp)
            self.assertEqual((output / 'sample.cpg').read_bytes(), b'UTF-8')
            self.assertFalse(list(output.glob('*.zip')))


if __name__ == '__main__':
    unittest.main()
