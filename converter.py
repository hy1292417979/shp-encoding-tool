"""Lossless attribute encoding conversion for ordinary Shapefile DBF tables."""
from pathlib import Path
import shutil
import struct
import tempfile


class ConversionError(ValueError):
    pass


_KNOWN_ENCODINGS = {
    'UTF-8': 'utf-8', 'UTF8': 'utf-8', '65001': 'utf-8',
    'GBK': 'gbk', 'CP936': 'gbk', '936': 'gbk',
}


def _dbf_layout(raw):
    """Return DBF text-field slices without changing any bytes."""
    if len(raw) < 33 or raw[0] != 3:
        raise ConversionError('暂不支持此 DBF 版本或含备注字段的数据。')
    count = struct.unpack_from('<I', raw, 4)[0]
    header, width = struct.unpack_from('<HH', raw, 8)
    if header < 33 or (header - 33) % 32 or header > len(raw) or raw[header-1] != 13:
        raise ConversionError('DBF 字段定义不符合普通 Shapefile 格式。')
    end = header + count * width
    if end > len(raw) or raw[end:] not in (b'', b'\x1a'):
        raise ConversionError('DBF 记录长度不正确或存在不支持的尾部数据。')
    fields = []
    offset = 1
    for pos in range(32, header-1, 32):
        descriptor = raw[pos:pos+32]
        try:
            name = descriptor[:11].split(b'\0')[0].decode('ascii')
        except UnicodeDecodeError as exc:
            raise ConversionError('存在非 ASCII 字段名，为避免修改字段结构，请先在 GIS 软件中处理。') from exc
        kind, size = chr(descriptor[11]), descriptor[16]
        if kind not in 'CNFLD' or size == 0:
            raise ConversionError(f'字段 {name} 的类型或长度暂不支持。')
        fields.append((name, kind, offset, size))
        offset += size
    if offset != width:
        raise ConversionError('DBF 记录宽度与字段定义不一致。')
    return count, header, width, end, fields


def _validate_dbf_encoding(raw, encoding):
    """Strictly decode all character fields; numeric fields stay byte based."""
    count, header, width, _, fields = _dbf_layout(raw)
    for index in range(count):
        start = header + index * width
        if raw[start] not in (32, 42):
            raise ConversionError(f'第 {index+1} 条记录标记不正确。')
        for name, kind, offset, size in fields:
            if kind == 'C':
                try:
                    raw[start+offset:start+offset+size].rstrip(b' ').decode(encoding, errors='strict')
                except UnicodeDecodeError as exc:
                    raise ConversionError(f'第 {index+1} 条记录、字段 {name} 不是有效的 {encoding} 文本。') from exc


def detect_shapefile_encoding(path):
    """Detect a SHP's source encoding.

    Returns ``(encoding, label, reason)``. A missing/unknown declaration is
    resolved from strict DBF decoding only when exactly one candidate works.
    ASCII-only data is intentionally reported as ambiguous so conversion never
    silently chooses the wrong direction.
    """
    shp = Path(path).resolve()
    if not shp.is_file() or shp.suffix.lower() != '.shp':
        raise ConversionError('请选择 .shp 文件，并把配套文件放在同一个文件夹。')
    siblings = {p.name.lower(): p for p in shp.parent.iterdir() if p.is_file()}
    stem = shp.stem
    dbf = siblings.get((stem + '.dbf').lower())
    shx = siblings.get((stem + '.shx').lower())
    if not dbf or not shx:
        raise ConversionError('缺少同名 .dbf 或 .shx 文件。')
    raw = dbf.read_bytes()
    cpg = siblings.get((stem + '.cpg').lower())
    declaration = None
    if cpg:
        try:
            declaration = cpg.read_text(encoding='utf-8-sig').strip().upper()
        except UnicodeDecodeError as exc:
            raise ConversionError('.cpg 文件不是有效的文本编码声明。') from exc
        if declaration not in _KNOWN_ENCODINGS:
            raise ConversionError(f'.cpg 编码声明为 {declaration!r}，不是已支持的 GBK/UTF-8。')
        encoding = _KNOWN_ENCODINGS[declaration]
        _validate_dbf_encoding(raw, encoding)
        return encoding, ('UTF-8' if encoding == 'utf-8' else 'GBK'), f'.cpg 声明为 {declaration}'
    candidates = []
    for encoding in ('gbk', 'utf-8'):
        try:
            _validate_dbf_encoding(raw, encoding)
        except ConversionError:
            continue
        candidates.append(encoding)
    if len(candidates) == 1:
        encoding = candidates[0]
        if encoding == 'gbk' and len(raw) > 29 and raw[29] not in (0, 77, 122):
            return encoding, 'GBK', 'DBF 字节标记和字段内容支持 GBK'
        return encoding, ('UTF-8' if encoding == 'utf-8' else 'GBK'), 'DBF 字段严格解码唯一匹配'
    if len(candidates) == 2 and len(raw) > 29 and raw[29] in (77, 122):
        return 'gbk', 'GBK', 'DBF 字节标记为 GBK'
    if len(candidates) == 2:
        raise ConversionError('文件只有 ASCII 字符，GBK 和 UTF-8 都能解码，无法唯一识别；请选择手动转换方向。')
    raise ConversionError('DBF 字段既不能严格按 GBK 解码，也不能按 UTF-8 解码；请确认原始编码。')


def convert_dbf(raw, source, target):
    if (source, target) not in (('gbk', 'utf-8'), ('utf-8', 'gbk')):
        raise ConversionError('只支持 GBK 与 UTF-8 互转。')
    if len(raw) < 33:
        raise ConversionError('DBF 文件不完整。')
    if raw[0] != 3:
        raise ConversionError('暂不支持此 DBF 版本或含备注字段的数据，请使用 GIS 软件导出普通 Shapefile。')
    count = struct.unpack_from('<I', raw, 4)[0]
    header, width = struct.unpack_from('<HH', raw, 8)
    if header < 33 or (header - 33) % 32 or header > len(raw) or raw[header-1] != 13:
        raise ConversionError('DBF 字段定义不符合普通 Shapefile 格式。')
    end = header + count * width
    if end > len(raw) or raw[end:] not in (b'', b'\x1a'):
        raise ConversionError('DBF 记录长度不正确或存在不支持的尾部数据。')
    fields = []
    offset = 1
    for pos in range(32, header-1, 32):
        descriptor = raw[pos:pos+32]
        try:
            name = descriptor[:11].split(b'\0')[0].decode('ascii')
        except UnicodeDecodeError:
            raise ConversionError('存在非 ASCII 字段名，为避免修改字段结构，请先在 GIS 软件中处理。')
        kind, size = chr(descriptor[11]), descriptor[16]
        if kind not in 'CNFLD' or size == 0:
            raise ConversionError(f'字段 {name} 的类型或长度暂不支持。')
        fields.append([pos, name, kind, offset, size, size])
        offset += size
    if offset != width:
        raise ConversionError('DBF 记录宽度与字段定义不一致。')
    records = []
    texts = []
    for index in range(count):
        start = header + index * width
        if raw[start] not in (32, 42):
            raise ConversionError(f'第 {index+1} 条记录标记不正确。')
        values = []
        expected = []
        for field in fields:
            _, name, kind, offset, size, _ = field
            value = raw[start+offset:start+offset+size]
            if kind == 'C':
                try:
                    text = value.rstrip(b' ').decode(source, errors='strict')
                    value = text.encode(target, errors='strict')
                except UnicodeError as exc:
                    raise ConversionError(f'第 {index+1} 条记录、字段 {name} 无法转换。请检查源编码；UTF-8 中部分字符无法用 GBK 表示。') from exc
                if len(value) > 254:
                    raise ConversionError(f'第 {index+1} 条记录、字段 {name} 转换后为 {len(value)} 字节，超过 Shapefile 的 254 字节限制。未截断数据。')
                field[5] = max(field[5], len(value))
                expected.append(text)
            else:
                expected.append(value)
            values.append(value)
        records.append((raw[start:start+1], values))
        texts.append(expected)
    new_width = 1 + sum(f[5] for f in fields)
    if new_width > 65535:
        raise ConversionError('转换后的记录过长。')
    result = bytearray(raw[:header])
    struct.pack_into('<H', result, 10, new_width)
    result[29] = 0  # .cpg is authoritative; do not retain a conflicting legacy LDID.
    for pos, _, _, _, _, new_size in fields:
        result[pos+16] = new_size
    for marker, values in records:
        result.extend(marker)
        for value, field in zip(values, fields):
            result.extend(value.ljust(field[5], b' '))
    result.extend(raw[end:])
    # Independently decode the output and check every attribute, including deleted rows.
    for index, expected in enumerate(texts):
        offset = header + index * new_width + 1
        for field, original_value in zip(fields, expected):
            size = field[5]
            value = bytes(result[offset:offset+size])
            actual = value.rstrip(b' ').decode(target) if field[2] == 'C' else value
            if actual != original_value:
                raise ConversionError('转换后校验失败，未输出文件。')
            offset += size
    return bytes(result), count, sum(f[4] != f[5] for f in fields)


def convert_shapefile(path, source, target):
    shp = Path(path).resolve()
    if not shp.is_file() or shp.suffix.lower() != '.shp':
        raise ConversionError('请选择 .shp 文件，并把配套文件放在同一个文件夹。')
    siblings = {p.name.lower(): p for p in shp.parent.iterdir() if p.is_file()}
    stem = shp.stem
    def sidecar(ext):
        return siblings.get((stem + ext).lower())
    dbf, shx = sidecar('.dbf'), sidecar('.shx')
    if not dbf or not shx:
        raise ConversionError('缺少同名 .dbf 或 .shx 文件。')
    cpg = sidecar('.cpg')
    if cpg:
        try:
            declaration = cpg.read_text(encoding='utf-8-sig').strip().upper()
        except UnicodeDecodeError as exc:
            raise ConversionError('.cpg 文件不是有效的文本编码声明。') from exc
        known = _KNOWN_ENCODINGS
        if declaration not in known:
            raise ConversionError(f'.cpg 编码声明为 {declaration!r}，不是已支持的 GBK/UTF-8。')
        if known[declaration] != source:
            raise ConversionError(f'.cpg 声明为 {declaration}，与所选源编码不同，请切换转换方向。')
    raw = dbf.read_bytes()
    if not cpg and len(raw) > 29 and raw[29] in (77, 122) and source != 'gbk':
        raise ConversionError('DBF 标记为 GBK，请选择“GBK → UTF-8”。')
    converted, count, expanded = convert_dbf(raw, source, target)
    # SHX entry count must agree with DBF, without interpreting or changing geometry.
    shx_size = shx.stat().st_size
    if shx_size < 100 or (shx_size-100) % 8 or (shx_size-100)//8 != count:
        raise ConversionError('图形索引与属性记录数量不一致，停止转换。')
    suffix = '_UTF8_65001' if target == 'utf-8' else '_GBK_936'
    output = shp.parent / (stem + suffix)
    index = 2
    while output.exists():
        output = shp.parent / (stem + suffix + '_' + str(index))
        index += 1
    # Only copy known geometry/coordinate/metadata sidecars, never stale attribute indexes.
    with tempfile.TemporaryDirectory(prefix='.shp_encoding_', dir=shp.parent) as temp:
        stage = Path(temp) / 'output'
        stage.mkdir()
        for ext in ('.shp', '.shx', '.prj', '.sbn', '.sbx', '.qix', '.shp.xml', '.xml'):
            original = sidecar(ext)
            if original:
                dest = stage / original.name
                shutil.copy2(original, dest)
                if dest.read_bytes() != original.read_bytes():
                    raise ConversionError('配套文件复制校验失败。')
        (stage / dbf.name).write_bytes(converted)
        (stage / (stem + '.cpg')).write_bytes(b'UTF-8' if target == 'utf-8' else b'936')
        if (stage / dbf.name).read_bytes() != converted or dbf.read_bytes() != raw:
            raise ConversionError('文件校验失败或原文件在转换期间被修改。')
        stage.rename(output)
    return output, count, expanded
