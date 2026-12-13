"""The OAuth proxy's state store: encrypted at rest, durable across restarts."""

import base64
import logging
from pathlib import Path

from cryptography.fernet import Fernet
from fastmcp.server.auth.jwt_issuer import derive_jwt_key
from key_value.aio.protocols import AsyncKeyValue
from key_value.aio.stores.filetree import (
    FileTreeStore,
    FileTreeV1CollectionSanitizationStrategy,
    FileTreeV1KeySanitizationStrategy,
)
from key_value.aio.wrappers.encryption import FernetEncryptionWrapper

from reef.oauth_store import build_oauth_store, derive_aes_key

KEY = "ab" * 32  # 64-char hex, same shape as REEF_SESSION_SECRET

DATA = "__encrypted_data__"
VERSION = "__encryption_version__"


def build_store_before_rug_110(directory: str, signing_key: str) -> AsyncKeyValue:
    """Build the store as Reef built it before RUG-110: Fernet only.

    A copy of the old ``build_oauth_store``, kept here to write entries the
    way production wrote them, and to read as a rolled-back build would.

    :param directory: filesystem root for the store
    :param signing_key: the secret the Fernet key is derived from
    :returns: the Fernet-encrypted store
    """
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    encryption_key = derive_jwt_key(
        high_entropy_material=signing_key,
        salt="fastmcp-storage-encryption-key",
    )
    file_store = FileTreeStore(
        data_directory=path,
        key_sanitization_strategy=FileTreeV1KeySanitizationStrategy(path),
        collection_sanitization_strategy=FileTreeV1CollectionSanitizationStrategy(path),
    )
    return FernetEncryptionWrapper(
        key_value=file_store,
        fernet=Fernet(key=encryption_key),
        raise_on_decryption_error=False,
    )


async def test_values_are_encrypted_at_rest(tmp_path):
    """A secret written through the store never appears in the file bytes.

    This is the trap the whole module exists to avoid: FastMCP only wraps
    its own default store in encryption. If this test can find the
    plaintext on disk, refresh tokens would be readable there too.
    """
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    secret = "workos-refresh-token-hunter2"
    await store.put("token-1", {"refresh_token": secret}, collection="tokens")

    files = [p for p in (tmp_path / "oauth").rglob("*") if p.is_file()]
    assert files, "the store wrote nothing to the given directory"
    blob = b"".join(p.read_bytes() for p in files)
    assert secret.encode() not in blob

    assert await store.get("token-1", collection="tokens") == {"refresh_token": secret}


async def test_survives_a_process_restart(tmp_path):
    """A second store over the same dir and key reads the first one's writes.

    This is the durability property the Railway volume buys: deploys must
    not orphan client registrations, so the key derivation has to be
    deterministic from the signing key alone.
    """
    first = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await first.put("client-1", {"client_id": "abc"}, collection="clients")

    second = build_oauth_store(str(tmp_path / "oauth"), KEY)
    assert await second.get("client-1", collection="clients") == {"client_id": "abc"}


async def test_wrong_key_reads_nothing_rather_than_crashing(tmp_path):
    """A rotated key turns old entries into cache misses, not 500s.

    This mirrors FastMCP's default: key rotation means everyone
    re-registers, which the design accepts.
    """
    first = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await first.put("client-1", {"client_id": "abc"}, collection="clients")

    rotated = build_oauth_store(str(tmp_path / "oauth"), "cd" * 32)
    assert await rotated.get("client-1", collection="clients") is None


def test_the_aes_key_is_256_bits_and_not_the_fernet_key():
    """Version 2 has its own 256-bit key, apart from the Fernet key.

    Fernet splits its 32 bytes into two 128-bit keys. The new key must be
    neither of those, nor the 32 bytes together.
    """
    aes_key = derive_aes_key(KEY)
    fernet_key = base64.urlsafe_b64decode(
        derive_jwt_key(high_entropy_material=KEY, salt="fastmcp-storage-encryption-key")
    )
    assert len(aes_key) == 32
    assert aes_key != fernet_key
    assert aes_key[:16] not in fernet_key
    assert aes_key[16:] not in fernet_key
    assert derive_aes_key(KEY) == aes_key
    assert derive_aes_key("cd" * 32) != aes_key


async def test_a_new_write_is_version_2_with_a_fresh_nonce(tmp_path):
    """A write is AES-256-GCM: version 2, and never the same bytes twice."""
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    value = {"refresh_token": "workos-refresh-token-hunter2"}

    await store.put("token-1", value, collection="tokens")
    first = await store.key_value.get("token-1", collection="tokens")
    await store.put("token-1", value, collection="tokens")
    second = await store.key_value.get("token-1", collection="tokens")

    assert first[VERSION] == second[VERSION] == 2
    # Nonce (12) + ciphertext (as long as the JSON) + tag (16).
    sealed = base64.b64decode(first[DATA])
    assert (
        len(sealed) == 12 + len('{"refresh_token":"workos-refresh-token-hunter2"}') + 16
    )
    assert first[DATA] != second[DATA]
    assert sealed[:12] != base64.b64decode(second[DATA])[:12]
    assert await store.get("token-1", collection="tokens") == value


async def test_an_entry_written_before_rug_110_is_still_read(tmp_path):
    """No connector registers again: the Fernet entries stay readable."""
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("client-1", {"client_id": "abc"}, collection="clients")
    await old.put("client-2", {"client_id": "def"}, collection="clients")

    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    assert await store.get_many(["client-1", "client-2"], collection="clients") == [
        {"client_id": "abc"},
        {"client_id": "def"},
    ]
    value, ttl = await store.ttl("client-1", collection="clients")
    assert (value, ttl) == ({"client_id": "abc"}, None)
    assert await store.get("client-1", collection="clients") == {"client_id": "abc"}


async def test_an_old_entry_is_rewritten_when_it_is_read(tmp_path):
    """Reading a Fernet entry leaves it as version 2, with its time to live."""
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("client-1", {"client_id": "abc"}, collection="clients")
    await old.put("token-1", {"refresh_token": "r"}, collection="tokens", ttl=3600)

    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    assert (await store.key_value.get("client-1", collection="clients"))[VERSION] == 1
    assert await store.get("client-1", collection="clients") == {"client_id": "abc"}
    assert await store.get("token-1", collection="tokens") == {"refresh_token": "r"}

    assert (await store.key_value.get("client-1", collection="clients"))[VERSION] == 2
    assert (await store.key_value.get("token-1", collection="tokens"))[VERSION] == 2
    again = build_oauth_store(str(tmp_path / "oauth"), KEY)
    assert await again.get("client-1", collection="clients") == {"client_id": "abc"}
    assert await again.ttl("client-1", collection="clients") == (
        {"client_id": "abc"},
        None,
    )
    value, ttl = await again.ttl("token-1", collection="tokens")
    assert value == {"refresh_token": "r"}
    assert 3500 < ttl <= 3600


async def test_a_rewrite_never_undoes_a_newer_write_or_a_delete(tmp_path):
    """The rewrite looks again under the lock before it writes.

    A token refresh or a used authorization code can land between the read
    and the rewrite. The rewrite must then leave the entry alone.
    """
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("token-1", {"refresh_token": "old"}, collection="tokens")
    await old.put("code-1", {"code": "c"}, collection="codes")
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)

    await store.put("token-1", {"refresh_token": "new"}, collection="tokens")
    await store.delete("code-1", collection="codes")
    await store._rewrite("token-1", "tokens")
    await store._rewrite("code-1", "codes")

    assert await store.get("token-1", collection="tokens") == {"refresh_token": "new"}
    assert await store.get("code-1", collection="codes") is None


async def test_a_failed_rewrite_still_answers_and_logs_no_secret(
    tmp_path, monkeypatch, caplog
):
    """A full disk costs the upgrade, not the read, and leaks nothing."""
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    secret = "workos-refresh-token-hunter2"
    await old.put("token-key-1", {"refresh_token": secret}, collection="tokens")
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)

    async def full_disk(*args, **kwargs):
        raise OSError(f"no space left on device: {secret}")

    monkeypatch.setattr(store.key_value, "put", full_disk)
    with caplog.at_level(logging.WARNING, logger="reef.oauth_store"):
        value = await store.get("token-key-1", collection="tokens")

    assert value == {"refresh_token": secret}
    assert (await store.key_value.get("token-key-1", collection="tokens"))[VERSION] == 1
    assert "stays in the old format" in caplog.text
    assert secret not in caplog.text
    assert "token-key-1" not in caplog.text


async def test_tampered_ciphertext_reads_nothing(tmp_path):
    """One changed byte is a miss, in the new format and in the old."""
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("old-1", {"client_id": "abc"}, collection="clients")
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await store.put("new-1", {"client_id": "abc"}, collection="clients")

    for key in ("old-1", "new-1"):
        entry = await store.key_value.get(key, collection="clients")
        sealed = bytearray(base64.b64decode(entry[DATA]))
        sealed[-1] ^= 1
        entry[DATA] = base64.b64encode(bytes(sealed)).decode()
        await store.key_value.put(key, entry, collection="clients")
        assert await store.get(key, collection="clients") is None

    entry = await store.key_value.get("new-1", collection="clients")
    for broken in (
        {**entry, DATA: "not base64!"},
        {**entry, DATA: "AAAA"},
        {DATA: "AAAA"},
    ):
        await store.key_value.put("new-1", broken, collection="clients")
        assert await store.get("new-1", collection="clients") is None


async def test_an_old_entry_under_a_rotated_key_reads_nothing(tmp_path):
    """A rotated key misses the Fernet entries too, and rewrites none."""
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("client-1", {"client_id": "abc"}, collection="clients")

    rotated = build_oauth_store(str(tmp_path / "oauth"), "cd" * 32)
    assert await rotated.get("client-1", collection="clients") is None
    assert (await rotated.key_value.get("client-1", collection="clients"))[VERSION] == 1


async def test_an_entry_moved_to_another_key_reads_nothing(tmp_path):
    """The key and collection are bound in: a ciphertext cannot be moved.

    Without this, someone who can write the volume but has no key could
    put one person's upstream tokens under another person's token id.
    """
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await store.put("token-1", {"refresh_token": "r"}, collection="tokens")
    entry = await store.key_value.get("token-1", collection="tokens")

    await store.key_value.put("token-2", entry, collection="tokens")
    await store.key_value.put("token-1", entry, collection="other")

    assert await store.get("token-2", collection="tokens") is None
    assert await store.get("token-1", collection="other") is None
    assert await store.get("token-1", collection="tokens") == {"refresh_token": "r"}


async def test_a_version_this_code_does_not_know_reads_nothing(tmp_path):
    """A later format is a miss, not an error and not a guess."""
    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await store.put("client-1", {"client_id": "abc"}, collection="clients")
    entry = await store.key_value.get("client-1", collection="clients")
    await store.key_value.put("client-1", {**entry, VERSION: 3}, collection="clients")

    assert await store.get("client-1", collection="clients") is None


async def test_a_build_from_before_rug_110_misses_a_new_entry(tmp_path):
    """What a rollback costs: the old code cannot read version 2.

    It reads such an entry as a miss, without an error. So after a
    rollback every entry written or rewritten since needs its connector to
    register or sign in again. This test keeps that stated cost true.
    """
    old = build_store_before_rug_110(str(tmp_path / "oauth"), KEY)
    await old.put("client-1", {"client_id": "abc"}, collection="clients")
    await old.put("client-2", {"client_id": "def"}, collection="clients")

    store = build_oauth_store(str(tmp_path / "oauth"), KEY)
    await store.put("client-3", {"client_id": "ghi"}, collection="clients")
    await store.get("client-1", collection="clients")

    assert await old.get("client-1", collection="clients") is None
    assert await old.get("client-3", collection="clients") is None
    assert await old.get("client-2", collection="clients") == {"client_id": "def"}
