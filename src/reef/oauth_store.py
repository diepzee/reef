"""Durable, encrypted storage for the OAuth proxy's state.

FastMCP's ``OAuthProxy`` persists DCR client registrations, JTI mappings,
and upstream token sets through an ``AsyncKeyValue`` store. Its *default*
store is encrypted, but lives in a platformdirs data directory -- ephemeral
on Railway, where ``main`` auto-deploys on every push, so every merge would
wipe every connector registration. Supplying our own store fixes the
location but silently loses the encryption: FastMCP only wraps the store it
builds itself. This module therefore wraps the store itself, rooted at the
volume-backed directory and keyed from ``REEF_JWT_SIGNING_KEY`` --
deliberately decoupled from the WorkOS client secret, so rotating that
secret cannot orphan the store.

Two formats exist on disk, told apart by the version number each entry
carries next to its ciphertext:

- **Version 2, what is written now:** AES-256-GCM. The 256-bit key is
  derived from the signing key with HKDF-SHA256 under this module's own
  salt and info, so it is independent of the version 1 key. Each write
  draws a fresh 96-bit nonce, stored in front of the ciphertext. The
  version, the collection and the key are bound as associated data, so an
  entry copied to another key or collection does not decrypt.
- **Version 1, what FastMCP's default writes:** Fernet, which is
  AES-128-CBC with HMAC-SHA256 under two 128-bit keys. Reef wrote this
  until RUG-110, and still reads it, so no connector has to register or
  sign in again.

A version 1 entry is rewritten as version 2 the first time ``get`` reads
it, with the time it had left to live. Registrations are written once and
never again, so waiting for the next write would leave them on 128-bit
keys for good. The rewrite, every write and every delete take one lock,
and the rewrite reads the entry again under it: a newer value or a delete
that lands in between is never undone. The lock holds within one process.
That is enough because the store has one: the app is the only service
that mounts the volume, and a Railway service with a volume runs one
replica. A failed rewrite is logged without the key or the value, and
the read still answers.

An entry that cannot be decrypted reads as a miss, never as an error, as
FastMCP's default has it: a wrong or rotated signing key, a damaged
ciphertext, an entry moved to another key, or a version newer than this
code knows. Rotating the signing key therefore turns every stored entry
into a miss, which surfaces as every connector re-registering. A build
from before RUG-110 reads a version 2 entry as a miss too, so rolling back
to one costs every entry written or rewritten since.
"""

import asyncio
import base64
import json
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, SupportsFloat, override

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastmcp.server.auth.jwt_issuer import derive_jwt_key
from key_value.aio.protocols import AsyncKeyValue
from key_value.aio.stores.filetree import (
    FileTreeStore,
    FileTreeV1CollectionSanitizationStrategy,
    FileTreeV1KeySanitizationStrategy,
)
from key_value.aio.wrappers.base import BaseWrapper

log = logging.getLogger(__name__)

#: The two fields of an entry on disk, as py-key-value's encryption wrapper
#: names them, so version 1 entries are found where it left them.
_DATA = "__encrypted_data__"
_VERSION = "__encryption_version__"

_FERNET = 1
_AES_256_GCM = 2

_NONCE_BYTES = 12


def derive_aes_key(signing_key: str) -> bytes:
    """Derive the AES-256 key that version 2 entries are encrypted under.

    The salt and info are this module's own, so the key shares nothing
    with the Fernet key FastMCP's helper derives from the same secret.

    :param signing_key: the high-entropy secret, ``REEF_JWT_SIGNING_KEY``
    :returns: 32 bytes
    """
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"reef-oauth-store",
        info=b"aes-256-gcm-v2",
    ).derive(signing_key.encode())


class _EncryptedStore(BaseWrapper):
    """Encrypt what the OAuth proxy stores, and read both formats.

    See the module docstring for the formats, the rewrite of old entries
    and what a failed decryption means.
    """

    def __init__(self, key_value: AsyncKeyValue, *, aes_key: bytes, fernet: Fernet):
        """Wrap a store.

        :param key_value: the store that holds the encrypted entries
        :param aes_key: the 256-bit key version 2 entries are written under
        :param fernet: the key version 1 entries were written under
        """
        self.key_value = key_value
        self._aes = AESGCM(aes_key)
        self._fernet = fernet
        self._writing = asyncio.Lock()
        super().__init__()

    @staticmethod
    def _bound_to(key: str, collection: str | None) -> bytes:
        """Name the place an entry belongs, as associated data.

        :param key: the entry's key
        :param collection: the entry's collection
        :returns: bytes that differ for every version, collection and key
        """
        return json.dumps([_AES_256_GCM, collection or "", key]).encode()

    def _encrypt(
        self, value: Mapping[str, Any], key: str, collection: str | None
    ) -> dict[str, Any]:
        """Encrypt a value as a version 2 entry for one key.

        :param value: what the caller stores
        :param key: the key it is stored under
        :param collection: the collection it is stored in
        :returns: the entry to hand to the wrapped store
        """
        plain = json.dumps(dict(value), separators=(",", ":")).encode()
        nonce = os.urandom(_NONCE_BYTES)
        sealed = nonce + self._aes.encrypt(
            nonce, plain, self._bound_to(key, collection)
        )
        return {
            _DATA: base64.b64encode(sealed).decode("ascii"),
            _VERSION: _AES_256_GCM,
        }

    def _decrypt(
        self, entry: dict[str, Any] | None, key: str, collection: str | None
    ) -> dict[str, Any] | None:
        """Decrypt an entry of either version.

        An entry without ciphertext is returned as it is, as py-key-value's
        wrapper does.

        :param entry: what the wrapped store holds, or None
        :param key: the key it was read from
        :param collection: the collection it was read from
        :returns: the stored value, or None when there is none or it cannot
            be decrypted
        """
        if entry is None or _DATA not in entry:
            return entry
        try:
            sealed = base64.b64decode(entry[_DATA], validate=True)
            version = entry[_VERSION]
            if version == _AES_256_GCM:
                plain = self._aes.decrypt(
                    sealed[:_NONCE_BYTES],
                    sealed[_NONCE_BYTES:],
                    self._bound_to(key, collection),
                )
            elif version == _FERNET:
                plain = self._fernet.decrypt(sealed)
            else:
                return None
            return json.loads(plain)
        except Exception:  # noqa: BLE001
            # Any failure is a miss. Nothing is logged: the exception may
            # quote the entry.
            return None

    async def _rewrite(self, key: str, collection: str | None) -> None:
        """Rewrite a version 1 entry as version 2, keeping its time to live.

        The entry is read again under the write lock, so a value written
        or deleted since the caller read it is left alone.

        :param key: the entry's key
        :param collection: the entry's collection
        """
        try:
            async with self._writing:
                entry, ttl = await self.key_value.ttl(key=key, collection=collection)
                if entry is None or entry.get(_VERSION) != _FERNET:
                    return
                value = self._decrypt(entry, key, collection)
                if value is None:
                    return
                await self.key_value.put(
                    key=key,
                    value=self._encrypt(value, key, collection),
                    collection=collection,
                    ttl=ttl,
                )
        except Exception as error:  # noqa: BLE001
            log.warning(
                "an OAuth store entry in %r stays in the old format: %s",
                collection,
                type(error).__name__,
            )

    @override
    async def get(
        self, key: str, *, collection: str | None = None
    ) -> dict[str, Any] | None:
        """Read one value, and rewrite its entry when that is version 1.

        :param key: the entry's key
        :param collection: the collection to look in
        :returns: the value, or None when there is none or it cannot be decrypted
        """
        entry = await self.key_value.get(key=key, collection=collection)
        value = self._decrypt(entry, key, collection)
        if value is not None and entry is not None and entry.get(_VERSION) == _FERNET:
            await self._rewrite(key, collection)
        return value

    @override
    async def get_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> list[dict[str, Any] | None]:
        """Read several values. Nothing is rewritten.

        :param keys: the entries' keys
        :param collection: the collection to look in
        :returns: a value or None for each key, in order
        """
        entries = await self.key_value.get_many(keys=keys, collection=collection)
        return [
            self._decrypt(entry, key, collection)
            for key, entry in zip(keys, entries, strict=True)
        ]

    @override
    async def ttl(
        self, key: str, *, collection: str | None = None
    ) -> tuple[dict[str, Any] | None, float | None]:
        """Read one value and the seconds it has left. Nothing is rewritten.

        :param key: the entry's key
        :param collection: the collection to look in
        :returns: the value and its time to live, or None for either
        """
        entry, ttl = await self.key_value.ttl(key=key, collection=collection)
        return self._decrypt(entry, key, collection), ttl

    @override
    async def ttl_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> list[tuple[dict[str, Any] | None, float | None]]:
        """Read several values and the seconds each has left.

        :param keys: the entries' keys
        :param collection: the collection to look in
        :returns: a value and a time to live for each key, in order
        """
        found = await self.key_value.ttl_many(keys=keys, collection=collection)
        return [
            (self._decrypt(entry, key, collection), ttl)
            for key, (entry, ttl) in zip(keys, found, strict=True)
        ]

    @override
    async def put(
        self,
        key: str,
        value: Mapping[str, Any],
        *,
        collection: str | None = None,
        ttl: SupportsFloat | None = None,
    ) -> None:
        """Encrypt and store one value as a version 2 entry.

        :param key: the entry's key
        :param value: what to store
        :param collection: the collection to look in
        :param ttl: seconds to keep it, or None to keep it until deleted
        """
        entry = self._encrypt(value, key, collection)
        async with self._writing:
            await self.key_value.put(
                key=key, value=entry, collection=collection, ttl=ttl
            )

    @override
    async def put_many(
        self,
        keys: Sequence[str],
        values: Sequence[Mapping[str, Any]],
        *,
        collection: str | None = None,
        ttl: SupportsFloat | None = None,
    ) -> None:
        """Encrypt and store several values as version 2 entries.

        :param keys: the entries' keys
        :param values: what to store, one for each key
        :param collection: the collection to look in
        :param ttl: seconds to keep it, or None to keep it until deleted
        """
        entries = [
            self._encrypt(value, key, collection)
            for key, value in zip(keys, values, strict=True)
        ]
        async with self._writing:
            await self.key_value.put_many(
                keys=keys, values=entries, collection=collection, ttl=ttl
            )

    @override
    async def delete(self, key: str, *, collection: str | None = None) -> bool:
        """Delete one entry.

        :param key: the entry's key
        :param collection: the collection to look in
        :returns: whether there was an entry to delete
        """
        async with self._writing:
            return await self.key_value.delete(key=key, collection=collection)

    @override
    async def delete_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> int:
        """Delete several entries.

        :param keys: the entries' keys
        :param collection: the collection to look in
        :returns: how many entries were deleted
        """
        async with self._writing:
            return await self.key_value.delete_many(keys=keys, collection=collection)


def build_oauth_store(directory: str, signing_key: str) -> AsyncKeyValue:
    """Build the encrypted file store the OAuth proxy persists into.

    The file store is the one FastMCP's default uses, with the location
    and key made explicit so both can be controlled by configuration and
    asserted by tests. The Fernet key is derived as FastMCP derives it --
    same helper, same salt -- because it is the key the entries written
    before RUG-110 are under.

    :param directory: filesystem root for the store; created if absent
        (production points this at the Railway volume mount)
    :param signing_key: the high-entropy secret the encryption key is
        derived from; rotating it turns every stored entry into a miss,
        which surfaces as every connector re-registering
    :returns: the store to pass as ``WorkOSProvider(client_storage=...)``
    """
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    fernet_key = derive_jwt_key(
        high_entropy_material=signing_key,
        salt="fastmcp-storage-encryption-key",
    )
    file_store = FileTreeStore(
        data_directory=path,
        key_sanitization_strategy=FileTreeV1KeySanitizationStrategy(path),
        collection_sanitization_strategy=FileTreeV1CollectionSanitizationStrategy(path),
    )
    return _EncryptedStore(
        file_store,
        aes_key=derive_aes_key(signing_key),
        fernet=Fernet(key=fernet_key),
    )
