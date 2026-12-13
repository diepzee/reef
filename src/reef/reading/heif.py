"""Decode a HEIC photo's primary image with libheif, in the child.

HEIC is what an iPhone's camera writes: a HEIF file whose image is coded
with HEVC. Pillow does not open it. libheif does, with libde265 as its HEVC
decoder; both are the system's libraries (Debian's ``libheif1`` and
``libheif-plugin-libde265``), called here through :mod:`ctypes`. No encoder
is installed.

Only the primary image is read: a burst or a live photo is its main picture.
libheif turns the image upright itself, from the file's rotation and mirror
properties, which is where a phone records how it was held. The EXIF
orientation repeats that and is not applied again.

The image's size is read from its header, and the caller checks it before a
pixel is decoded. libheif is told the same limit, so a file whose coded
picture is larger than its header says is refused too. libheif counts the
coded picture, which HEVC rounds up to whole blocks, so a photo within a few
rows of the limit is refused there. A libheif that cannot be told (older
than 1.19) decodes nothing: the photo is ``Unreadable``. Decoding runs on
this thread alone: the child's user may have only a few processes and
threads.

Every function here runs in the child process (:mod:`reef.reading.child`),
never in the worker: the bytes are untrusted, and HEIF decoders have a
history of memory faults. The library is loaded inside the functions.
"""

import contextlib
import ctypes
import ctypes.util
from collections.abc import Iterator
from typing import TYPE_CHECKING

from reef.reading import Unreadable

if TYPE_CHECKING:
    from PIL import Image

_COLORSPACE_RGB = 1
_CHROMA_INTERLEAVED_RGB = 10
_CHANNEL_INTERLEAVED = 10
"""libheif's names for 8-bit red, green and blue, pixel after pixel. It
converts any image to that, whatever its own colours and bit depth."""

_BITS = 8
"""The bits in each of those three values."""


class _Error(ctypes.Structure):
    """What libheif returns from a call that can fail. ``code`` 0 is success."""

    _fields_ = (
        ("code", ctypes.c_int),
        ("subcode", ctypes.c_int),
        ("message", ctypes.c_char_p),
    )


class _Limits(ctypes.Structure):
    """The start of libheif's security limits, from version 1.19."""

    _fields_ = (
        ("version", ctypes.c_uint8),
        ("max_image_size_pixels", ctypes.c_uint64),
    )


def _library() -> ctypes.CDLL:
    """Load libheif and declare the functions used here.

    :returns: the library
    :raises Unreadable: when it is not installed, or lacks a function, such
        as the security limits of libheif 1.19
    """
    try:
        library = ctypes.CDLL("libheif.so.1")
    except OSError:
        # Not Linux: a Mac names the file differently.
        found = ctypes.util.find_library("heif")
        if found is None:
            raise Unreadable from None
        library = ctypes.CDLL(found)
    pointer, integer = ctypes.c_void_p, ctypes.c_int
    out = ctypes.POINTER(pointer)
    signatures = {
        "heif_context_alloc": (pointer, []),
        "heif_context_free": (None, [pointer]),
        "heif_context_set_max_decoding_threads": (None, [pointer, integer]),
        "heif_context_get_security_limits": (ctypes.POINTER(_Limits), [pointer]),
        "heif_context_read_from_memory_without_copy": (
            _Error,
            [pointer, ctypes.c_char_p, ctypes.c_size_t, pointer],
        ),
        "heif_context_get_primary_image_handle": (_Error, [pointer, out]),
        "heif_image_handle_release": (None, [pointer]),
        "heif_image_handle_get_width": (integer, [pointer]),
        "heif_image_handle_get_height": (integer, [pointer]),
        "heif_decode_image": (_Error, [pointer, out, integer, integer, pointer]),
        "heif_image_release": (None, [pointer]),
        "heif_image_get_colorspace": (integer, [pointer]),
        "heif_image_get_chroma_format": (integer, [pointer]),
        "heif_image_get_bits_per_pixel_range": (integer, [pointer, integer]),
        "heif_image_get_width": (integer, [pointer, integer]),
        "heif_image_get_height": (integer, [pointer, integer]),
        "heif_image_get_plane_readonly": (
            pointer,
            [pointer, integer, ctypes.POINTER(integer)],
        ),
    }
    for name, (result, arguments) in signatures.items():
        function = getattr(library, name, None)
        if function is None:
            raise Unreadable
        function.restype = result
        function.argtypes = arguments
    return library


def _ok(error: _Error) -> None:
    """Refuse the file when libheif reports a failure. Its message is dropped.

    :param error: what a call returned
    :raises Unreadable: for any failure
    """
    if error.code != 0:
        raise Unreadable


@contextlib.contextmanager
def _primary(
    data: bytes, max_pixels: int
) -> Iterator[tuple[ctypes.CDLL, ctypes.c_void_p]]:
    """Open a file and give its primary image, nothing decoded.

    :param data: the file's bytes
    :param max_pixels: the most pixels libheif may decode for one image
    :returns: the library, and the image's handle
    :raises Unreadable: when libheif is missing or cannot open the file
    """
    library = _library()
    context = library.heif_context_alloc()
    if not context:
        raise Unreadable
    handle = ctypes.c_void_p()
    try:
        library.heif_context_set_max_decoding_threads(context, 0)
        limits = library.heif_context_get_security_limits(context)
        if not limits:
            raise Unreadable
        limits.contents.max_image_size_pixels = max_pixels
        _ok(
            library.heif_context_read_from_memory_without_copy(
                context, data, len(data), None
            )
        )
        _ok(
            library.heif_context_get_primary_image_handle(context, ctypes.byref(handle))
        )
        yield library, handle
    finally:
        if handle:
            library.heif_image_handle_release(handle)
        library.heif_context_free(context)


def size(data: bytes, max_pixels: int) -> tuple[int, int]:
    """Tell the size of a file's primary image, upright, from its header.

    :param data: the file's bytes
    :param max_pixels: the most pixels libheif may decode for one image
    :returns: its width and height, in pixels
    :raises Unreadable: when libheif is missing or cannot open the file
    """
    with _primary(data, max_pixels) as (library, handle):
        return (
            library.heif_image_handle_get_width(handle),
            library.heif_image_handle_get_height(handle),
        )


def primary_image(data: bytes, max_pixels: int) -> "Image.Image":
    """Decode a file's primary image, upright, in greyscale.

    The caller has checked :func:`size` first.

    :param data: the file's bytes
    :param max_pixels: the most pixels libheif may decode for one image
    :returns: the image
    :raises Unreadable: when libheif is missing or cannot decode the image
    """
    from PIL import Image

    with _primary(data, max_pixels) as (library, handle):
        decoded = ctypes.c_void_p()
        _ok(
            library.heif_decode_image(
                handle,
                ctypes.byref(decoded),
                _COLORSPACE_RGB,
                _CHROMA_INTERLEAVED_RGB,
                None,
            )
        )
        try:
            # The rows below are read as what was asked for, so it must be so.
            asked = (_COLORSPACE_RGB, _CHROMA_INTERLEAVED_RGB, _BITS)
            given = (
                library.heif_image_get_colorspace(decoded),
                library.heif_image_get_chroma_format(decoded),
                library.heif_image_get_bits_per_pixel_range(
                    decoded, _CHANNEL_INTERLEAVED
                ),
            )
            if given != asked:
                raise Unreadable
            width = library.heif_image_get_width(decoded, _CHANNEL_INTERLEAVED)
            height = library.heif_image_get_height(decoded, _CHANNEL_INTERLEAVED)
            stride = ctypes.c_int()
            plane = library.heif_image_get_plane_readonly(
                decoded, _CHANNEL_INTERLEAVED, ctypes.byref(stride)
            )
            if not plane or width <= 0 or height <= 0 or stride.value < 3 * width:
                raise Unreadable
            rows = (ctypes.c_ubyte * (stride.value * height)).from_address(plane)
            colour = Image.frombuffer(
                "RGB", (width, height), rows, "raw", "RGB", stride.value, 1
            )
            # Converting copies the pixels: libheif's own are freed below.
            return colour.convert("L")
        finally:
            library.heif_image_release(decoded)
