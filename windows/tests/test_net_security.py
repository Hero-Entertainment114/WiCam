from __future__ import annotations

import builtins
import ssl

import pytest

import net


def test_server_context_creates_reusable_tls12_identity(tmp_path) -> None:
    context, first_code = net.server_context(tmp_path)
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert len(first_code.replace("-", "")) == 16
    assert (tmp_path / "cert.pem").is_file()
    assert (tmp_path / "key.pem").is_file()

    second_context, second_code = net.server_context(tmp_path)
    assert second_context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert second_code == first_code


def test_missing_cryptography_has_actionable_install_message(monkeypatch, tmp_path) -> None:
    real_import = builtins.__import__

    def without_cryptography(name, *args, **kwargs):
        if name == "cryptography" or name.startswith("cryptography."):
            raise ModuleNotFoundError("No module named 'cryptography'", name="cryptography")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cryptography)
    with pytest.raises(RuntimeError, match="windows/install.bat") as error:
        net.server_context(tmp_path)
    assert "cryptography>=42" in str(error.value)
    assert str(__import__("sys").executable) in str(error.value)
