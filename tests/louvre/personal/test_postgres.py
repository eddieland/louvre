import hashlib
import io
import os
import tarfile
import urllib.request
import zipfile
from email.message import Message
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import pytest

from louvre.personal import postgres
from louvre.personal.home import Home, PersonalError
from louvre.personal.postgres import Build


def test_each_machine_louvre_runs_on_has_a_build() -> None:
    with mock.patch.object(postgres.platform, "libc_ver", autospec=True, return_value=("glibc", "2.39")):
        assert postgres.build_for("linux", "x86_64").platform == "linux-amd64"
        assert postgres.build_for("linux", "aarch64").platform == "linux-arm64v8"
        assert postgres.build_for("darwin", "arm64").platform == "darwin-arm64v8"
        assert postgres.build_for("darwin", "x86_64").platform == "darwin-amd64"


def test_a_machine_with_no_build_is_told_to_bring_a_postgres() -> None:
    with pytest.raises(PersonalError, match="--database-url"):
        postgres.build_for("win32", "AMD64")
    with (
        mock.patch.object(postgres.platform, "libc_ver", autospec=True, return_value=("", "")),
        pytest.raises(PersonalError, match="--database-url"),
    ):
        postgres.build_for("linux", "x86_64")


def test_a_build_is_at_its_platforms_path_in_the_repository() -> None:
    assert Build("linux-amd64", "").url == (
        "https://repo1.maven.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-linux-amd64/"
        f"{postgres.VERSION}/embedded-postgres-binaries-linux-amd64-{postgres.VERSION}.jar"
    )


def test_a_build_is_downloaded_once_and_unpacked_whole(personal_home: Home, tmp_path: Path) -> None:
    build = _published(tmp_path)
    seen: list[tuple[int, int | None]] = []

    with mock.patch.object(postgres, "REPOSITORY", (tmp_path / "repository").as_uri()):
        first = postgres.ensure(personal_home, build, lambda done, total: seen.append((done, total)))
        again = postgres.ensure(personal_home, build)

    programs = postgres.server(personal_home).programs
    assert (first, again) == (True, False)
    assert (programs / "postgres").read_text(encoding="utf-8") == "#!/bin/sh\n"
    assert os.access(programs / "postgres", os.X_OK)
    assert seen[-1][0] == seen[-1][1]
    assert [path.name for path in personal_home.postgres.iterdir()] == [postgres.VERSION]


def test_a_download_that_is_not_the_pinned_build_installs_nothing(personal_home: Home, tmp_path: Path) -> None:
    build = Build(_published(tmp_path).platform, "0" * 64)

    with (
        mock.patch.object(postgres, "REPOSITORY", (tmp_path / "repository").as_uri()),
        pytest.raises(PersonalError, match="not the build louvre pins"),
    ):
        postgres.ensure(personal_home, build)

    assert list(personal_home.postgres.iterdir()) == []


def test_a_download_that_fails_once_is_tried_again(personal_home: Home, tmp_path: Path) -> None:
    build = _published(tmp_path)
    opened = urllib.request.urlopen  # noqa: S310  (a file of this test)
    tries: list[str] = []

    def flaky(url: str, timeout: float) -> object:
        tries.append(url)
        if len(tries) == 1:
            raise HTTPError(url, 404, "Not Found", Message(), None)
        return opened(url, timeout=timeout)

    with (
        mock.patch.object(postgres, "REPOSITORY", (tmp_path / "repository").as_uri()),
        mock.patch.object(postgres, "RETRY_AFTER", 0),
        mock.patch.object(urllib.request, "urlopen", autospec=True, side_effect=flaky),
    ):
        assert postgres.ensure(personal_home, build)

    assert len(tries) == 2


def test_a_download_cut_short_is_not_taken_for_another_build(personal_home: Home, tmp_path: Path) -> None:
    build = _published(tmp_path)
    opened = urllib.request.urlopen  # noqa: S310  (a file of this test)

    def cut(url: str, timeout: float) -> object:
        response = opened(url, timeout=timeout)
        response.headers.replace_header("Content-Length", "1000000")
        return response

    with (
        mock.patch.object(postgres, "REPOSITORY", (tmp_path / "repository").as_uri()),
        mock.patch.object(postgres, "RETRY_AFTER", 0),
        mock.patch.object(urllib.request, "urlopen", autospec=True, side_effect=cut),
        pytest.raises(PersonalError, match=r"of 1000000 bytes\. Run this again"),
    ):
        postgres.ensure(personal_home, build)


def test_a_download_that_fails_twice_says_to_run_it_again_then_what_to_do_instead(
    personal_home: Home,
    tmp_path: Path,
) -> None:
    with (
        mock.patch.object(postgres, "REPOSITORY", (tmp_path / "nowhere").as_uri()),
        mock.patch.object(postgres, "RETRY_AFTER", 0),
        pytest.raises(PersonalError, match=r"Run this again.*--database-url"),
    ):
        postgres.ensure(personal_home, Build("linux-amd64", ""))


def test_the_server_is_reached_through_its_socket(personal_home: Home) -> None:
    server = postgres.server(personal_home)

    assert server.url == f"host={personal_home.run} dbname=postgres user=louvre"
    assert not server.initialized
    assert not server.running()


def test_postgres_is_not_made_as_root_or_on_a_path_too_long_for_a_socket(personal_home: Home) -> None:
    with (
        mock.patch.object(postgres.os, "geteuid", autospec=True, return_value=0),
        pytest.raises(PersonalError, match="does not run as root"),
    ):
        postgres.server(personal_home).initialize()
    deep = postgres.server(Home(personal_home.root / ("deep" * 30)))
    with (
        mock.patch.object(postgres.os, "geteuid", autospec=True, return_value=1000),
        pytest.raises(PersonalError, match="LOUVRE_HOME"),
    ):
        deep.initialize()


def _published(tmp_path: Path) -> Build:
    """Publish a build with one program in it, as the repository would, and return it with its hash."""
    platform = "linux-amd64"
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:xz") as archive:
        program = tarfile.TarInfo("bin/postgres")
        text = b"#!/bin/sh\n"
        program.size, program.mode = len(text), 0o755
        archive.addfile(program, io.BytesIO(text))
    name = f"embedded-postgres-binaries-{platform}"
    jar = tmp_path / "repository" / name / postgres.VERSION / f"{name}-{postgres.VERSION}.jar"
    jar.parent.mkdir(parents=True)
    with zipfile.ZipFile(jar, "w") as outer:
        outer.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        outer.writestr("postgres-linux-x86_64.txz", packed.getvalue())
    return Build(platform, hashlib.sha256(jar.read_bytes()).hexdigest())
