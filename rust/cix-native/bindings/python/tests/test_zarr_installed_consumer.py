"""CIX-250: installed Zarr 3.1.3 format 2/3 consumers, no native build.

Run with an installed cix_native package and explicit CIX_NATIVE_LIBRARY.
Fixtures are deterministic, bounded arrays, not benchmark inputs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

np = pytest.importorskip("numpy")
numcodecs = pytest.importorskip("numcodecs")
zarr = pytest.importorskip("zarr")

from cix_native import NativeError
from cix_native.integrations.numcodecs import CODEC_ID, CIXNativeCodec, register_numcodecs
from cix_native.integrations.zarr_v2 import register_zarr_v2
from cix_native.integrations.zarr_v3 import (
    CODEC_NAME, CIXNativeBytesBytesCodec, register_zarr_v3,
)


@pytest.fixture
def library() -> Path:
    value = os.environ.get("CIX_NATIVE_LIBRARY")
    if not value:
        pytest.skip("requires qualified installed CIX_NATIVE_LIBRARY")
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        pytest.skip("CIX_NATIVE_LIBRARY must name an installed absolute library")
    assert zarr.__version__ == '3.1.3'
    assert numcodecs.__version__ == '0.16.3'
    register_numcodecs(path)
    return path


def test_installed_registration_and_serialized_config(library):
    codec = CIXNativeCodec(library, profile='fast', output_limit=1 << 20,
                           memory_limit=8 << 20)
    config = json.loads(json.dumps(codec.get_config()))
    assert config == {'id': CODEC_ID, 'profile': 'fast', 'workers': 1,
                      'output_limit': 1 << 20, 'memory_limit': 8 << 20}
    restored = numcodecs.get_codec(config)
    source = np.arange(1024, dtype='<i4')
    assert restored.decode(restored.encode(source)) == source.tobytes()
    for bad in (b'', b'not a CIX archive'):
        with pytest.raises(NativeError):
            restored.decode(bad)


@pytest.mark.parametrize('format', [2, 3])
def test_disk_consumer_reopen_random_chunks_and_safe_failures(tmp_path, library, format):
    source = (np.arange(35 * 29, dtype=np.int32).reshape(35, 29) * 17 - 311).astype('<i4')
    options = dict(profile='fast', workers=1, output_limit=1 << 20, memory_limit=8 << 20)
    path = tmp_path / f'format-{format}'
    zarr.config.set({'async.concurrency': 1, 'threading.max_workers': 1})
    store = zarr.storage.LocalStore(path)
    if format == 2:
        register_zarr_v2(library)
        array = zarr.create(store=store, shape=source.shape, chunks=(7, 6),
                            dtype=source.dtype, zarr_format=2,
                                  compressor=CIXNativeCodec(library, **options))
    else:
        register_zarr_v3(library)
        array = zarr.create_array(store=store, shape=source.shape, chunks=(7, 6),
                                  dtype=source.dtype, zarr_format=3,
                                  serializer=zarr.codecs.BytesCodec(),
                                  compressors=[CIXNativeBytesBytesCodec(library, **options)])
    array[:] = source
    del array
    store.close()
    metadata_path = path / ('.zarray' if format == 2 else 'zarr.json')
    original = metadata_path.read_text()
    metadata = json.loads(original)
    config = metadata['compressor'] if format == 2 else metadata['codecs'][-1]
    assert (config['id'] if format == 2 else config['name']) == (CODEC_ID if format == 2 else CODEC_NAME)
    assert 'library_path' not in original and str(library) not in original
    persisted_options = config if format == 2 else config['configuration']
    assert {key: persisted_options[key] for key in options} == options

    store = zarr.storage.LocalStore(path, read_only=True)
    array = zarr.open_array(store=store, mode='r', zarr_format=format)
    rng = np.random.default_rng(250)
    for index in rng.permutation(25):
        row, col = divmod(int(index), 5)
        selection = (slice(row * 7, (row + 1) * 7), slice(col * 6, min((col + 1) * 6, 29)))
        np.testing.assert_array_equal(array[selection], source[selection])
    np.testing.assert_array_equal(array[:], source)
    del array
    store.close()

    # Fresh process with no adapter registration cannot silently decode CIX.
    result = subprocess.run([sys.executable, '-c',
        "import sys,zarr; zarr.open_array(sys.argv[1],mode='r',zarr_format=int(sys.argv[2]))[:]",
        str(path), str(format)], capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert ('UnknownCodecError' if format == 2 else 'KeyError') in result.stderr
    assert (CODEC_ID if format == 2 else CODEC_NAME) in result.stderr

    # Metadata cannot select an arbitrary local library, even after registration.
    values = config if format == 2 else config['configuration']
    values['library_path'] = '/untrusted/cix.so'
    metadata_path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match='serialized CIX codec keys'):
        zarr.open_array(path, mode='r', zarr_format=format)
    metadata_path.write_text(original)

    chunk = path / ('0.0' if format == 2 else 'c/0/0')
    encoded = chunk.read_bytes()
    assert encoded
    for broken in (encoded[:max(1, len(encoded) // 2)], b'not a CIX archive'):
        chunk.write_bytes(broken)
        store = zarr.storage.LocalStore(path, read_only=True)
        try:
            array = zarr.open_array(store=store, mode='r', zarr_format=format)
            with pytest.raises(NativeError):
                array[:7, :6]
        finally:
            store.close()
    chunk.write_bytes(encoded)
