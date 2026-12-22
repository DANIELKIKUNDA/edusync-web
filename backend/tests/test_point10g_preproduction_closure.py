from pathlib import Path

_ADAPTERS = ('postgres_access_admin', 'postgres_access_policies', 'postgres_iam_sessions', 'postgres_account_links', 'postgres_platform_mfa')

def _adapters() -> str:
    """The SQL moved to adapters (architecture of 20/12/2026): the checks look there too."""
    return "".join((Path(__file__).resolve().parents[1] / "src/edusync/adapters" / f"{n}.py").read_text(encoding="utf-8")
                   for n in _ADAPTERS)

ROOT=Path(__file__).resolve().parents[2]

def test_account_password_endpoint_invalidates_old_tokens():
    s=(ROOT/'backend/src/edusync/modules/iam/api/router.py').read_text()
    assert '@router.post("/password")' in s
    assert 'version=version+1' in (s + _adapters())
    assert 'verify_password(body.current_password' in s
    assert 'hash_password(body.new_password)' in s

def test_frontend_has_no_raw_technical_error_rendering_contract():
    src=ROOT/'frontend/src'
    text='\n'.join(p.read_text() for p in src.glob('*.tsx'))
    assert 'setError(String(e))' not in text
    assert 'setError(e instanceof Error?e.message:String(e))' not in text
    assert 'window.alert(' not in text

def test_release_versions_are_normalized():
    assert f'"version": "{(ROOT/"VERSION").read_text().strip()}"' in (ROOT/'frontend/package.json').read_text()
    from edusync.version import APP_VERSION; assert APP_VERSION==(ROOT/'VERSION').read_text().strip()  # SemVer, test_release_version.py
    assert 'version=APP_VERSION' in (ROOT/'backend/src/edusync/bootstrap/app.py').read_text()
