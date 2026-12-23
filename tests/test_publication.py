import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
CHECKER = PROJECT / "build" / "check_public.py"
WORKFLOW = PROJECT / ".github" / "workflows" / "ci.yml"
NOTICES = "THIRD-PARTY-NOTICES.md"
PUBLIC_EMAIL = "12345+fixture@users.noreply.github.com"
GITHUB_EMAIL = "noreply@github.com"
PERSONAL_EMAIL = "fixture@example.invalid"
SOURCE = "https://example.invalid/catalog/item"
VENDOR = "site/vendor/library.js"


def isolated_environment(home):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
    }
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / "config"),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Publication Fixture",
        GIT_AUTHOR_EMAIL=PUBLIC_EMAIL,
        GIT_COMMITTER_NAME="Publication Fixture",
        GIT_COMMITTER_EMAIL=PUBLIC_EMAIL,
        GIT_AUTHOR_DATE="2025-01-01T00:00:00+0000",
        GIT_COMMITTER_DATE="2025-01-01T00:00:00+0000",
        LC_ALL="C",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


@unittest.skipUnless(shutil.which("git"), "Git is required")
class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CHECKER.is_file(), "Missing build/check_public.py")
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.repo = self.home / "repository"
        self.repo.mkdir()
        self.env = isolated_environment(self.home)
        self.git("init", "--quiet")
        self.git("symbolic-ref", "HEAD", "refs/heads/public")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", "# Publication fixture\n")
        self.commit("Initial public revision")

    def git(self, *args, env=None, data=None):
        return subprocess.run(
            ["git", "--no-replace-objects", *args],
            cwd=self.repo,
            env=self.env if env is None else env,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=30,
        ).stdout

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def commit(self, message="Update public files", **identity):
        self.git("add", "-A")
        self.git(
            "commit", "--quiet", "--allow-empty", "-m", message,
            env={**self.env, **identity},
        )
        return self.git("rev-parse", "HEAD").decode().strip()

    def audit(self, cwd=None):
        result = subprocess.run(
            [sys.executable, "-I", str(CHECKER)],
            cwd=self.repo if cwd is None else cwd,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        self.assertNotIn("Traceback (most recent call last)", result.stdout)
        return result

    def assertAccepted(self, cwd=None):
        result = self.audit(cwd)
        self.assertEqual(result.returncode, 0, result.stdout)

    def assertRejected(self, reason=None, cwd=None):
        result = self.audit(cwd)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Publication audit failed", result.stdout)
        if reason is not None:
            self.assertRegex(result.stdout, reason)
        return result.stdout

    def test_clean_head(self):
        self.assertAccepted()

    def test_uncommitted_files_and_index_are_ignored(self):
        self.write("private/draft.txt", "Unpublished notes\n")
        self.git("add", "private/draft.txt")
        self.write("README.md", "[Uncommitted](missing.md)\n")
        self.assertAccepted()

    def test_private_branch_is_ignored(self):
        self.git("switch", "--quiet", "-c", "private-work")
        self.write("private/draft.txt", "Unpublished notes\n")
        self.commit("Private work", GIT_AUTHOR_EMAIL=PERSONAL_EMAIL)
        self.git("switch", "--quiet", "public")
        self.assertAccepted()

    def test_unrelated_tag_and_remote_tracking_ref_are_ignored(self):
        self.git("switch", "--quiet", "-c", "scratch")
        self.write("internal/notes.md", "Unpublished notes\n")
        revision = self.commit()
        self.git("tag", "unpublished", revision)
        self.git("update-ref", "refs/remotes/origin/scratch", revision)
        self.git("switch", "--quiet", "public")
        self.git("branch", "-D", "scratch")
        self.assertAccepted()

    def test_detached_head_excludes_other_branch_tips(self):
        public = self.git("rev-parse", "HEAD").decode().strip()
        self.write("private/draft.txt", "Unpublished notes\n")
        self.commit()
        self.git("switch", "--quiet", "--detach", public)
        self.assertAccepted()

    def test_deleted_forbidden_path_remains_in_history(self):
        path = self.write("docs/private/draft.md", "Draft\n")
        self.commit()
        path.unlink()
        self.commit()
        self.assertRejected(r"(?i)path|forbidden|unexpected")

    def test_second_parent_history_is_checked(self):
        self.git("switch", "--quiet", "-c", "topic")
        path = self.write("docs/internal/notes.md", "Draft\n")
        self.commit()
        path.unlink()
        self.commit()
        self.git("switch", "--quiet", "public")
        self.commit("Independent public change")
        self.git("merge", "--quiet", "--no-ff", "-m", "Merge topic", "topic")
        self.git("branch", "-D", "topic")
        self.assertRejected(r"(?i)path|forbidden|unexpected")

    def test_replacement_ref_cannot_hide_bad_ancestor(self):
        clean = self.git("rev-parse", "HEAD").decode().strip()
        path = self.write("docs/private/notes.md", "Draft\n")
        bad = self.commit()
        path.unlink()
        self.commit()
        self.git("replace", bad, clean)
        self.assertRejected(r"(?i)path|forbidden|unexpected")

    def test_shallow_history_is_rejected(self):
        self.commit("Second public revision")
        shallow = self.home / "shallow"
        self.git(
            "-c", "protocol.file.allow=always", "clone", "--quiet",
            "--depth=1", "--single-branch", "--no-tags",
            self.repo.as_uri(), str(shallow),
        )
        self.assertRejected(r"(?i)shallow|full history", cwd=shallow)

    def test_github_generated_commit_identity(self):
        self.commit(
            "GitHub-generated revision",
            GIT_AUTHOR_NAME="GitHub",
            GIT_AUTHOR_EMAIL=GITHUB_EMAIL,
            GIT_COMMITTER_NAME="GitHub",
            GIT_COMMITTER_EMAIL=GITHUB_EMAIL,
        )
        self.assertAccepted()

    def test_github_users_noreply_variants(self):
        self.commit(
            "Public revision",
            GIT_AUTHOR_EMAIL="fixture@users.noreply.github.com",
            GIT_COMMITTER_EMAIL=PUBLIC_EMAIL,
        )
        self.assertAccepted()

    def test_github_noreply_in_trailer(self):
        self.commit("Public revision\n\nCo-authored-by: GitHub <"
                    + GITHUB_EMAIL + ">")
        self.assertAccepted()

    def test_personal_author_is_rejected_even_after_clean_commit(self):
        self.commit("Older revision", GIT_AUTHOR_EMAIL=PERSONAL_EMAIL)
        self.commit("Clean revision")
        self.assertRejected(r"(?i)identity|author|noreply")

    def test_personal_committer_is_rejected(self):
        self.commit(GIT_COMMITTER_EMAIL=PERSONAL_EMAIL)
        self.assertRejected(r"(?i)identity|committer|noreply")

    def test_noreply_lookalike_domain_is_rejected(self):
        self.commit(GIT_AUTHOR_EMAIL=PUBLIC_EMAIL + ".invalid")
        self.assertRejected(r"(?i)identity|author|noreply")

    def test_personal_address_in_trailer_is_rejected(self):
        self.commit("Update\n\nCo-authored-by: Fixture <"
                    + PERSONAL_EMAIL + ">")
        self.assertRejected(r"(?i)address|email|noreply")

    def test_bare_personal_address_in_message_is_rejected(self):
        self.commit("Please contact " + PERSONAL_EMAIL + " for details")
        self.assertRejected(r"(?i)address|email|noreply|sensitive")

    def test_hyphenated_notice_file_is_allowed_and_linkable(self):
        self.write(NOTICES, "# Third-party notices\n")
        self.write("README.md", "[Notices](" + NOTICES + ")\n")
        self.commit()
        self.assertAccepted()

    def test_hyphenated_notices_cover_sources_and_vendor_files(self):
        self.write("data/sources.json", json.dumps([{"url": SOURCE}]))
        self.write(VENDOR, "export const version = 1;\n")
        self.write(NOTICES, "# Notices\n\n" + SOURCE + "\n\n`" + VENDOR + "`\n")
        self.commit()
        self.assertAccepted()

    def test_missing_source_notice_is_rejected(self):
        self.write("data/sources.json", json.dumps({"items": [[SOURCE]]}))
        self.commit()
        output = self.assertRejected(r"(?i)source|notice")
        self.assertIn(NOTICES, output)

    def test_missing_vendor_notice_is_rejected(self):
        self.write(VENDOR, "export const version = 1;\n")
        self.commit()
        output = self.assertRejected(r"(?i)vendor|notice")
        self.assertIn(NOTICES, output)

    def test_longer_url_does_not_cover_source(self):
        self.write("data/sources.json", json.dumps([SOURCE]))
        self.write(NOTICES, SOURCE + "-different\n")
        self.commit()
        self.assertRejected(r"(?i)source.*(?:missing|notice)|missing.*source")

    def test_longer_filename_does_not_cover_vendor_file(self):
        self.write(VENDOR, "export const version = 1;\n")
        self.write(NOTICES, "`" + VENDOR + ".map`\n")
        self.commit()
        self.assertRejected(r"(?i)vendor.*(?:missing|notice)|missing.*vendor")

    def test_generated_js_resolves_to_sibling_es_module(self):
        self.write("site/app.mjs", "export const ready = true;\n")
        self.write("site/index.html", '<script src="./app.js"></script>\n')
        self.commit()
        self.assertAccepted()

    def test_generated_js_markdown_link_with_query_and_fragment(self):
        self.write("site/modules/app.mjs", "export const ready = true;\n")
        self.write("docs/guide.md", "[App](../site/modules/app.js?v=2#ready)\n")
        self.commit()
        self.assertAccepted()

    def test_root_relative_generated_js_link(self):
        self.write("site/app.mjs", "export const ready = true;\n")
        self.write("docs/guide.md", "[App](/site/app.js)\n")
        self.commit()
        self.assertAccepted()

    def test_literal_js_link_still_resolves(self):
        self.write("site/app.js", "export const ready = true;\n")
        self.write("site/index.html", '<script src="app.js"></script>\n')
        self.commit()
        self.assertAccepted()

    def test_missing_generated_js_source_is_rejected(self):
        self.write("site/other.mjs", "export const ready = true;\n")
        self.write("site/index.html", '<script src="app.js"></script>\n')
        self.commit()
        self.assertRejected(r"(?i)broken|missing.*link")

    def test_same_basename_in_another_directory_is_insufficient(self):
        self.write("site/other/app.mjs", "export const ready = true;\n")
        self.write("site/index.html", '<script src="app.js"></script>\n')
        self.commit()
        self.assertRejected(r"(?i)broken|missing.*link")

    def test_future_target_does_not_repair_historical_link(self):
        self.write("README.md", "[Guide](docs/guide.md)\n")
        self.commit()
        self.write("docs/guide.md", "# Guide\n")
        self.commit()
        self.assertRejected(r"(?i)broken|missing.*link")

    def test_external_links_fragments_and_code_examples_are_ignored(self):
        self.write(
            "README.md",
            "[External](https://example.invalid/page)\n"
            "[Section](#section)\n"
            "`[Example](missing.md)`\n"
            "```md\n[Example](missing.md)\n```\n",
        )
        self.commit()
        self.assertAccepted()

    def test_unpinned_woff2_is_rejected_even_if_utf8(self):
        self.write("site/fonts/unlisted.woff2", b"wOF2unlisted")
        self.commit()
        self.assertRejected()

    def test_unpinned_binary_woff2_is_rejected(self):
        self.write("site/fonts/unlisted.woff2", b"wOF2\x00\xff\x01\x02")
        self.commit()
        self.assertRejected()

    def reference_font(self):
        def project_git(*args):
            return subprocess.run(
                ["git", "--no-replace-objects", *args],
                cwd=PROJECT,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
            )

        listing = project_git("ls-tree", "-r", "-z", "--full-tree", "HEAD")
        if listing.returncode:
            self.skipTest("Project HEAD unavailable for the pinned font fixture")
        for entry in listing.stdout.split(b"\0"):
            if not entry:
                continue
            metadata, raw_name = entry.split(b"\t", 1)
            mode, kind, oid = metadata.split()
            if kind != b"blob" or mode not in (b"100644", b"100755"):
                continue
            if not raw_name.lower().endswith(b".woff2"):
                continue
            result = project_git("cat-file", "blob", oid.decode("ascii"))
            self.assertEqual(result.returncode, 0, result.stderr)
            if result.stdout.startswith(b"wOF2"):
                return raw_name.decode("utf-8"), result.stdout
        self.skipTest("No tracked WOFF2 reference asset in project HEAD")

    def test_pinned_font_and_modified_bytes(self):
        name, content = self.reference_font()
        self.write(name, content)
        self.write(NOTICES, "# Font notices\n\n`" + name + "`\n")
        self.commit("Add reference font")
        self.assertAccepted()
        modified = content[:-1] + bytes([content[-1] ^ 1])
        self.write(name, modified)
        self.commit("Change one font byte")
        self.assertRejected()

    def test_exact_example_png_is_accepted(self):
        content = (PROJECT / "docs/example.png").read_bytes()
        self.write("docs/example.png", content)
        self.commit()
        self.assertAccepted()

    def test_changed_example_png_is_rejected(self):
        content = (PROJECT / "docs/example.png").read_bytes()
        self.write("docs/example.png", content + b"\x00")
        self.commit()
        self.assertRejected()

    def test_renamed_example_png_is_rejected(self):
        content = (PROJECT / "docs/example.png").read_bytes()
        self.write("docs/renamed.png", content)
        self.commit()
        self.assertRejected()

    def test_binary_text_file_is_rejected(self):
        self.write("docs/guide.md", b"ordinary text\x00more text")
        self.commit()
        self.assertRejected(r"(?i)binary|control")

    def test_symlink_mode_is_rejected_without_following_link(self):
        oid = self.git("hash-object", "-w", "--stdin", data=b"README.md").strip()
        self.git(
            "update-index", "--add", "--cacheinfo",
            "120000," + oid.decode("ascii") + ",docs/link.md",
        )
        self.git("commit", "--quiet", "-m", "Add symbolic link")
        self.assertRejected(r"(?i)mode|symlink|unexpected")

    def test_removed_sensitive_blob_is_still_rejected(self):
        path = self.write("docs/guide.md", "gh" + "p_" + "A" * 36 + "\n")
        self.commit()
        path.unlink()
        self.commit()
        self.assertRejected(r"(?i)sensitive|secret|token")

    def test_ip_address_in_commit_message_is_rejected(self):
        self.commit("Example address " + ".".join(("192", "0", "2", "1")))
        self.assertRejected(r"(?i)IP address|sensitive")


class WorkflowTests(unittest.TestCase):
    def workflow(self):
        self.assertTrue(WORKFLOW.is_file(), "Missing CI workflow")
        return WORKFLOW.read_text(encoding="utf-8")

    def test_gitleaks_explicitly_scans_head_only(self):
        workflow = self.workflow()
        commands = workflow.replace("\\\n", " ")
        scan = re.search(r"(?m)^.*gitleaks[\"']?\s+git\b.*$", commands)
        self.assertIsNotNone(scan, "Missing Gitleaks Git history scan")
        command = scan.group(0)
        self.assertNotRegex(command, r"--(?:all|branches|remotes|tags)\b")
        self.assertRegex(
            command,
            r"""--log-opts(?:=|\s+)(?:"HEAD"|'HEAD'|HEAD)(?=\s|$)""",
        )

    def test_ci_fetches_complete_history_without_persisting_credentials(self):
        workflow = self.workflow()
        self.assertRegex(workflow, r"(?m)^\s*fetch-depth:\s*0\s*$")
        self.assertRegex(workflow, r"(?m)^\s*persist-credentials:\s*false\s*$")

    def test_ci_invokes_python_publication_tests(self):
        self.assertRegex(
            self.workflow(),
            r"(?m)\bpython(?:3(?:\.\d+)?)?\s+"
            r"(?:-m\s+unittest\b|tests/test_publication\.py\b)",
            "CI must run the Python publication regression tests",
        )


if __name__ == "__main__":
    unittest.main()
