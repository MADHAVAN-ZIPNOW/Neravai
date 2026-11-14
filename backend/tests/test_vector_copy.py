import struct

import numpy as np

from app.db.vector_copy import COPY_HEADER, COPY_TRAILER, encode_rows, encode_vector


def test_vector_is_dimension_zero_then_big_endian_floats():
    data = encode_vector([1.0, -2.5, 0.25])
    assert struct.unpack(">hh", data[:4]) == (3, 0)
    assert struct.unpack(">3f", data[4:]) == (1.0, -2.5, 0.25)


def test_copy_stream_has_header_rows_and_trailer():
    vectors = [np.array([0.5, 1.5], dtype=np.float32), np.array([2.0, 3.0], dtype=np.float32)]
    stream = encode_rows([(11, vectors[0]), (12, vectors[1])])
    assert stream.startswith(COPY_HEADER) and stream.endswith(COPY_TRAILER)
    position = len(COPY_HEADER)
    for chunk_id in (11, 12):
        fields, id_length, found_id, vector_length = struct.unpack(">hiqi", stream[position:position + 18])
        assert (fields, id_length, found_id, vector_length) == (2, 8, chunk_id, 4 + 2 * 4)
        position += 18 + vector_length
    assert position == len(stream) - len(COPY_TRAILER)


def test_full_size_embedding_row_length():
    stream = encode_rows([(1, np.zeros(768, dtype=np.float32))])
    assert len(stream) == len(COPY_HEADER) + 18 + 4 + 768 * 4 + len(COPY_TRAILER)
