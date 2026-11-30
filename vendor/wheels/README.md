# Reviewed HTTP ECE wheel

`pywebpush==2.5.0` requires `http-ece>=1.1.0`. PyPI publishes 1.2.1 as a source archive only. Do not enable source installation in runtime images or CI. The checked-in pure-Python wheel is a local build from the unmodified upstream release, not an upstream-published wheel.

## Provenance and reproduction

Reviewed 2026-11-30 with CPython 3.13.16 (standard GIL), pip 26.2.2 and setuptools 82.0.1. Download these exact public artifacts into an isolated temporary directory and verify SHA-256 **before** running any build code:

| Artifact | SHA-256 |
| --- | --- |
| [PyPI http_ece-1.2.1.tar.gz](https://files.pythonhosted.org/packages/7c/af/249d1576653b69c20b9ac30e284b63bd94af6a175d72d87813235caf2482/http_ece-1.2.1.tar.gz) | `8c6ab23116bbf6affda894acfd5f2ca0fb8facbcbb72121c11c75c33e7ce8cff` |
| [PyPI setuptools-82.0.1-py3-none-any.whl](https://files.pythonhosted.org/packages/9d/76/f789f7a86709c6b087c5a2f52f911838cad707cc613162401badc665acfe/setuptools-82.0.1-py3-none-any.whl) | `a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb` |
| `http_ece-1.2.1-py2.py3-none-any.whl` | `7c83926f5f6e7600b4eaf7bb7f1f273cecf631e6af0f0f9e8750533e6a35a26d` |

The hashes of the input files match the published PyPI release JSON. Upstream tag `v1.2.1` resolves to `676b0096206abc8b7689ea714c920a3c9a1d32dc`; its [Python implementation](https://github.com/martinthomson/encrypted-content-encoding/blob/676b0096206abc8b7689ea714c920a3c9a1d32dc/python/http_ece/__init__.py), the sdist module, and the installed wheel member are byte-identical (SHA-256 `2ddd0f18e1b0c287fe6bea53be7fbab1d950fe15b7184bb80ffabd98c40433f9`). The [upstream MIT license](https://github.com/martinthomson/encrypted-content-encoding/blob/676b0096206abc8b7689ea714c920a3c9a1d32dc/LICENSE) is retained alongside the wheel as `http-ece-LICENSE.txt`, with only the trailing extra blank line removed (LF SHA-256 `7d71f48c474da1de82fbdaac7fea5a1eaa41e4ac998dd44fd2897812812138d9`).

In a clean temporary directory containing only the verified two inputs, create a builder venv without pip (`python -m venv --without-pip buildenv`). Install the verified setuptools wheel into that venv using the pinned external pip: `python -m pip --python <buildenv-python> install --no-index --no-deps setuptools-82.0.1-py3-none-any.whl`. Here `<buildenv-python>` is `buildenv/Scripts/python.exe` on Windows or `buildenv/bin/python` on Linux. Extract the verified sdist in a fresh directory, set `SOURCE_DATE_EPOCH=1704067200` and `PYTHONHASHSEED=0`, then from `http_ece-1.2.1` run `<buildenv-python> setup.py bdist_wheel`. This legacy sdist has no pyproject build declaration; the isolated, explicitly pinned builder is not a runtime dependency. Two separate Windows build directories produced identical output bytes; the reviewed wheel is universal and contains no compiled code. Verify the resulting wheel digest above and compare its module bytes with the verified archive. Never regenerate the accepted wheel or lock automatically.

API, worker, tests and common CI use the same hash-pinned `requirements.lock`, `--only-binary=:all`, `--require-hashes` and an explicit local `--find-links` path. The input gate also requires exactly this local wheel and digest. No source distribution is installed at runtime, no unverified cache wheel is trusted, and no build dependencies enter the shared runtime closure.
